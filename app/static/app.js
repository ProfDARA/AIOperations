"use strict";
// Frontend sengaja vanilla JS agar alurnya mudah diikuti pemula.
// Jalur utama: klik tombol -> POST skenario -> fetch insiden -> render hipotesis.
// ID incident terpilih dipakai untuk membaca detail & meminta ringkasan SLM.
let selectedIncident = null;
let loadedTriageIncident = null; // Avoid overwriting operator inputs on 5-second polling.
const el = (id) => document.getElementById(id);
// Helper API: fetch dan lempar error bila HTTP bukan 2xx.
const json = async (url, options = {}) => {
  const response = await fetch(url, options);
  if (!response.ok) {
    let detail = '';
    try { const body = await response.json(); detail = typeof body.detail === 'string' ? body.detail : ''; }
    catch (_) { /* Browser still gets a useful HTTP status without a JSON body. */ }
    throw new Error(`HTTP ${response.status}${detail ? `: ${detail}` : ''}`);
  }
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
  // V0.5: priority is a separate engine; RCA can be unresolved for urgent incidents.
  const p = incident.priority || {};
  const level = p.level || "—";
  el("priorityLevel").textContent = level;
  el("priorityLevel").className = `severity ${/^P[0-4]$/.test(level) ? level.toLowerCase() : ""}`;
  el("priorityMeta").textContent = `Effective ${level} · auto ${p.auto_level || "—"} · ${Number(p.score || 0).toFixed(1)}/100 heuristic points · response target ${p.response_target_minutes || "—"} min (illustrative only) · ${incident.state || "unknown"} · ${p.override ? "HUMAN OVERRIDE" : "AUTOMATED TRIAGE"}`;
  el("priorityReview").textContent = `${p.needs_review ? "⚠ Human review needed: " : ""}${(p.missing_inputs || []).length ? `Missing ${p.missing_inputs.join(", ")}. ` : ""}${p.diagnosis_unresolved ? "Root cause unresolved; severity is not lowered." : ""}${p.hard_gate ? ` Hard gate: ${p.hard_gate}` : ""}`;
  fillList(el("prioritySignals"), (p.signals || []).map(x => `${x.reason} · +${x.points} points · [${x.source}]`));
  fillList(el("priorityHistory"), (incident.priority_history || []).slice(-8).reverse().map(x =>
    `${x.at} · ${x.actor} · ${x.action}${x.reason ? ` · ${x.reason}` : ""}${x.current ? ` → ${x.current}` : ""}`));
  // Do not reset fields while the operator is editing them during periodic polling.
  if (loadedTriageIncident !== id) {
    const context = incident.triage_context || {};
    el("triageEnvironment").value = context.environment || "sandbox";
    el("triageTier").value = context.service_tier || "tier2";
    el("triageUsers").value = context.affected_users_pct == null ? "" : String(context.affected_users_pct);
    el("triageDuration").value = String(context.duration_minutes || 0);
    el("triageSecurity").checked = Boolean(context.security_impact);
    el("triageIntegrity").checked = Boolean(context.data_integrity_risk);
    el("overrideLevel").value = p.level || "P3";
    loadedTriageIncident = id;
  }
  el("summarize").disabled = false;
}
// Polling tiap 5 detik: sinkronisasi data terbaru tanpa reload halaman.
async function refresh() {
  try {
    const [overview, incidents] = await Promise.all([json("/api/overview"), json("/api/triage/queue")]);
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
      button.textContent = `${item.priority?.level || "—"} · ${item.primary?.title || "Investigating anomaly"}`;
      const span = document.createElement("span"); span.textContent = `${item.state.toUpperCase()} · ${new Date(item.started_at).toLocaleString()} · ${item.id.slice(0,8)}${item.priority?.override ? " · OVERRIDE" : ""}`;
      button.appendChild(span);
      button.addEventListener("click", async () => { selectedIncident=item.id; loadedTriageIncident=null; await renderIncident(item.id); await refresh(); });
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
    loadedTriageIncident = null;
    el("summary").textContent = "";
    el("feedback").textContent = result.incident_id ? `Injected synthetic ${result.scenario} event (${result.incident_id.slice(0,8)}).` : "Sandbox returned to healthy baseline.";
    if (!selectedIncident) {
      el("investigationStatus").textContent = "IDLE";
      el("hypothesis").textContent = "Waiting for next incident";
      el("why").textContent = "All changes remain in the simulated environment.";
      ["runbook", "hypotheses", "evidence", "runbookMatches", "timeline"].forEach(id => el(id).replaceChildren());
      el("confidence").textContent = "";
      el("summarize").disabled = true;
      el("priorityLevel").textContent = "NO INCIDENT";
      el("priorityLevel").className = "severity";
      el("priorityMeta").textContent = "Select an incident from the queue.";
      el("priorityReview").textContent = "";
      el("prioritySignals").replaceChildren();
      el("priorityHistory").replaceChildren();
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

// V0.5 operator interactions — all requests mutate ONLY the in-memory sandbox.
const priorityJson = async (url, payload, method = "POST") => json(url, {
  method, headers: {"Content-Type":"application/json"}, body: JSON.stringify(payload)
});

el("triageForm").addEventListener("submit", async event => {
  event.preventDefault();
  if (!selectedIncident) { el("triageFeedback").textContent = "Select an incident first."; return; }
  const rawUsers = el("triageUsers").value.trim();
  const payload = {
    environment: el("triageEnvironment").value,
    service_tier: el("triageTier").value,
    affected_users_pct: rawUsers === "" ? null : Number(rawUsers),
    duration_minutes: Number(el("triageDuration").value),
    security_impact: el("triageSecurity").checked,
    data_integrity_risk: el("triageIntegrity").checked
  };
  try {
    await priorityJson(`/api/incidents/${encodeURIComponent(selectedIncident)}/triage`, payload, "PATCH");
    el("triageFeedback").textContent = "Simulated business impact updated; priority recalculated.";
    loadedTriageIncident = null;
    await refresh();
  } catch (error) { el("triageFeedback").textContent = `Invalid triage context: ${error.message}`; }
});

el("overrideForm").addEventListener("submit", async event => {
  event.preventDefault();
  if (!selectedIncident) { el("triageFeedback").textContent = "Select an incident first."; return; }
  try {
    await priorityJson(`/api/incidents/${encodeURIComponent(selectedIncident)}/priority/override`, {
      level: el("overrideLevel").value, reason: el("overrideReason").value.trim()
    });
    el("triageFeedback").textContent = "Manual override recorded in audit history.";
    loadedTriageIncident = null;
    await refresh();
  } catch (error) { el("triageFeedback").textContent = `Override rejected: ${error.message}`; }
});

el("overrideClear").addEventListener("click", async () => {
  if (!selectedIncident) { el("triageFeedback").textContent = "Select an incident first."; return; }
  try {
    await priorityJson(`/api/incidents/${encodeURIComponent(selectedIncident)}/priority/clear`, {
      reason: el("overrideReason").value.trim()
    });
    el("triageFeedback").textContent = "Override cleared. Automatic level restored.";
    loadedTriageIncident = null;
    await refresh();
  } catch (error) { el("triageFeedback").textContent = `Clear rejected: ${error.message} (provide a reason)`; }
});
