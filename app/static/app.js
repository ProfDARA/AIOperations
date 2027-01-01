"use strict";
// Frontend sengaja vanilla JS agar alurnya mudah diikuti pemula.
// Jalur utama: klik tombol -> POST skenario -> fetch insiden -> render hipotesis.
// ID incident terpilih dipakai untuk membaca detail & meminta ringkasan SLM.
let selectedIncident = null;
const el = (id) => document.getElementById(id);
// Helper API: fetch dan lempar error bila HTTP bukan 2xx.
const json = async (url, options = {}) => {
  const response = await fetch(url, options);
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
};
const pct = (v) => `${Number(v).toFixed(1)}%`;
// Grafik SVG sederhana. Tiga seri dinormalisasi ke rentang 0–100 di layar.
const plot = (data) => {
  const svg = el("chart");
  while (svg.firstChild) svg.removeChild(svg.firstChild);
  const ns = "http://www.w3.org/2000/svg";
  const add = (name, attributes) => {
    const node = document.createElementNS(ns, name);
    Object.entries(attributes).forEach(([k, v]) => node.setAttribute(k, String(v)));
    svg.appendChild(node);
  };
  [30, 75, 120, 165].forEach(y => add("line", {x1: 0, x2: 640, y1: y, y2: y}));
  if (data.length < 2) return;
  const traces = [
    ["#4be1c3", d => d.metrics.cpu_pct],
    ["#f4b86b", d => d.metrics.error_rate * 100],
    ["#91a4ff", d => d.metrics.memory_pct]
  ];
  traces.forEach(([stroke, fn]) => {
    const points = data.map((d, i) => `${(i/(data.length-1)*620+10).toFixed(1)},${(190-fn(d)/100*165).toFixed(1)}`).join(" ");
    add("polyline", {points, fill:"none", stroke, "stroke-width":2.8, "stroke-linejoin":"round"});
  });
};
// Ketika user memilih insiden: tampilkan dugaan, alasan, dan daftar verifikasi.
async function renderIncident(id) {
  const incident = await json(`/api/incidents/${encodeURIComponent(id)}`);
  const assessment = incident.assessment;
  const primary = assessment.primary;
  el("investigationStatus").textContent = assessment.status.toUpperCase();
  el("hypothesis").textContent = primary?.title || "Unknown";
  el("why").textContent = primary?.why || assessment.note;
  el("confidence").textContent = primary ? `Heuristic score: ${Number(primary.score || 0).toFixed(2)} (NOT a probability) · ${(assessment.evidence || []).length} evidence records` : "";
  // Keep all potentially untrusted text as textContent; never inject innerHTML.
  const fillList = (container, lines) => {
    container.replaceChildren();
    lines.forEach(line => {const li = document.createElement("li"); li.textContent = line; container.appendChild(li);});
  };
  fillList(el("hypotheses"), (assessment.hypotheses || []).map((h, i) =>
    `#${i+1} ${h.title} · score ${Number(h.score).toFixed(2)} · ${h.sources.join("+") || "no corroboration"} · [${h.evidence_ids.join(", ")}]`));
  fillList(el("evidence"), (assessment.evidence || []).map(e =>
    `[${e.id}] ${e.source}: ${e.field ? `${e.field}=${e.value}` : (e.reason ? `${e.reason}: ` : "") + (e.message || e.action || "")}`));
  fillList(el("runbookMatches"), (assessment.runbook_matches || []).map(m =>
    `${m.title} · TF-IDF ${Number(m.score).toFixed(3)} · ${m.citation}`));
  fillList(el("runbook"), assessment.runbook || []);
  fillList(el("timeline"), (incident.timeline || []).map(e =>
    `${e.timestamp || "unknown time"} · ${e.source || "deployment"} · ${e.reason || e.action || e.message || "event"}`));
  el("summarize").disabled = false;
}
// Polling tiap 5 detik: sinkronisasi data terbaru tanpa reload halaman.
async function refresh() {
  try {
    const [overview, incidents] = await Promise.all([json("/api/overview"), json("/api/incidents")]);
    const m = overview.latest.metrics;
    el("cpu").textContent = pct(m.cpu_pct);
    el("memory").textContent = pct(m.memory_pct);
    el("errors").textContent = pct(m.error_rate*100);
    el("latency").textContent = `${Math.round(m.latency_ms)} ms`;
    el("anomaly").textContent = overview.latest.detection.is_anomaly ? "ANOMALY" : "NORMAL";
    el("score").textContent = `ML score ${overview.latest.detection.score.toFixed(3)}`;
    el("scenario").textContent = overview.scenario.replaceAll("_", " ").toUpperCase();
    plot(overview.history);
    const list = el("incidents");
    list.replaceChildren();
    if (incidents.length === 0) list.textContent = "No incidents yet. Select a scenario to begin.";
    incidents.forEach(item => {
      const button = document.createElement("button");
      button.className = `incident${selectedIncident === item.id ? " selected" : ""}`;
      button.textContent = item.primary?.title || "Investigating anomaly";
      const span = document.createElement("span"); span.textContent = `${new Date(item.started_at).toLocaleString()} • ${item.id.slice(0,8)}`;
      button.appendChild(span);
      button.addEventListener("click", async () => { selectedIncident=item.id; await renderIncident(item.id); await refresh(); });
      list.appendChild(button);
    });
    if (selectedIncident) await renderIncident(selectedIncident);
  } catch (error) { el("feedback").textContent = `Connection issue: ${error.message}`; }
}
// Tombol ini memodifikasi simulator saja; tidak mengirim perintah infra sungguhan.
document.querySelectorAll("[data-scenario]").forEach(button => button.addEventListener("click", async () => {
  button.disabled = true;
  try {
    const result = await json(`/api/demo/${button.dataset.scenario}`, {method:"POST"});
    selectedIncident = result.incident_id;
    el("summary").textContent = "";
    el("feedback").textContent = result.incident_id ? `Injected synthetic ${result.scenario} event (${result.incident_id.slice(0,8)}).` : "Sandbox returned to healthy baseline.";
    if (!selectedIncident) {
      el("investigationStatus").textContent = "IDLE";
      el("hypothesis").textContent = "Waiting for next incident";
      el("why").textContent = "All changes remain in the simulated environment.";
      ["runbook", "hypotheses", "evidence", "runbookMatches", "timeline"].forEach(id => el(id).replaceChildren());
      el("confidence").textContent = "";
      el("summarize").disabled = true;
    }
    await refresh();
  } catch(e) { el("feedback").textContent = `Failed: ${e.message}`; }
  finally { button.disabled = false; }
}));
// Ringkasan SLM opsional; fallback aman saat model lokal belum dijalankan.
el("summarize").addEventListener("click", async () => {
  if (!selectedIncident) return;
  el("summary").textContent = "Requesting incident summary...";
  try {
    const result = await json(`/api/incidents/${encodeURIComponent(selectedIncident)}/summarize`, {method:"POST"});
    el("summary").textContent = `[${result.mode}] ${result.summary}\nEvidence: ${(result.evidence_ids || []).join(", ") || "none"}\nUncertainty: ${result.uncertainty || "not provided"}\nHuman verification: ${result.verification || "not provided"}`;
  } catch (e) { el("summary").textContent = `Summary unavailable: ${e.message}`; }
});
refresh();
setInterval(refresh, 5000);

// Portfolio benchmark widget reads a frozen JSON artifact, never fits/evaluates
// the model every 5 seconds. Percentages describe only synthetic stress cases.
async function loadBenchmark() {
  try {
    const b = await json("/api/benchmark");
    for (const [id, bar, value] of [
      ["benchLegacy", "barLegacy", b.legacy_top1_overall],
      ["benchNew", "barNew", b.v04_top1_overall],
      ["benchUnknown", "barUnknown", b.unknown_abstention_rate]
    ]) {
      el(id).textContent = `${(Number(value)*100).toFixed(1)}%`;
      el(bar).style.width = `${Math.max(0, Math.min(100, Number(value)*100))}%`;
    }
    el("benchInfo").textContent = `${b.known_cases} known + ${b.unknown_cases} unknown cases · ${b.conditions.length} perturbations · seed ${b.seed} · author-built synthetic, NOT real-world validation.`;
  } catch (err) { el("benchInfo").textContent = `Benchmark artifact unavailable: ${err.message}`; }
}
loadBenchmark();
