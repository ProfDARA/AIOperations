"use strict";
// V0.6 is intentionally a separate, beginner-readable frontend module.
// Fetch -> queue -> select group -> inspect evidence -> human decision + audit.
// This module never executes commands or connects to Kubernetes/cloud.
(() => {
  const $ = id => document.getElementById(id);
  let current = null;
  const call = async (url, options = {}) => {
    const response = await fetch(url, options);
    if (!response.ok) {
      const err = await response.json().catch(() => ({}));
      throw new Error(`HTTP ${response.status}: ${JSON.stringify(err.detail || "request failed")}`);
    }
    return response.json();
  };
  const post = (url, body) => call(url, {method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify(body)});
  const replaceList = (container, entries) => {
    container.replaceChildren();
    entries.forEach(line => {const li = document.createElement("li"); li.textContent = line; container.appendChild(li);});
  };
  const status = text => {$("v06Feedback").textContent = text;};
  const actions = ["v06Ack", "v06Snooze", "v06Resolve", "v06ImpactApply", "v06Label"];
  const show = async (id) => {
    const g = await call(`/api/v06/groups/${encodeURIComponent(id)}`);
    document.dispatchEvent(new CustomEvent("aiops:group-selected", {detail: {groupId: id}}));
    const p = g.priority || {};
    $("v06Level").textContent = p.level || "—";
    $("v06Level").className = `severity ${/^P[0-4]$/.test(p.level) ? p.level.toLowerCase() : ""}`;
    const flags = [g.state.toUpperCase(), g.acknowledged ? "ACK" : "UNACKNOWLEDGED",
      g.snoozed_until ? `SNOOZED until ${g.snoozed_until}` : "NOT SNOOZED"];
    $("v06GroupSummary").textContent = `${flags.join(" · ")} · ${p.level} (current ${p.current_auto_level || "—"}, peak ${p.peak_auto_level || "—"}; ${Number(p.score).toFixed(1)} heuristic pts) · ${g.total_firings} firings, ${g.deduplicated_firings} collapsed · observed: ${g.observed_services.join(", ")} · potentially downstream: ${(g.possible_downstream_services || []).join(", ") || "none"}`;
    const r = g.root_candidate || {};
    $("v06Candidate").textContent = r.status === "hypothesis"
      ? `HYPOTHESIS: ${r.service} · corroborated downstream: ${(r.observed_downstream || []).join(", ")} · evidence ${(r.evidence_ids || []).join(", ")} · ${r.reason}`
      : `UNRESOLVED: ${r.reason || "Insufficient evidence"}`;
    replaceList($("v06Signals"), (g.signals || []).map(s =>
      `${s.id} · ${s.service}/${s.kind} · ${s.count} firings · ${s.fingerprint} · ${JSON.stringify(s.metrics)}`));
    replaceList($("v06Runbooks"), (g.runbook_matches || []).map(r =>
      `${r.title} · lexical score ${r.score} · ${r.citation} (retrieval ≠ diagnosis)`));
    replaceList($("v06Audit"), (g.audit || []).slice(-14).reverse().map(a =>
      `${a.at} · ${a.action} · ${JSON.stringify(a.details)}`));
    actions.forEach(id => {$(id).disabled = g.state === "resolved";});
    // Postmortem labels are intentionally allowed after resolution.
    $("v06Label").disabled = false;
    $("v06Snooze").disabled = g.state === "resolved" || p.level === "P0";
  };
  const refresh = async () => {
    try {
      const [queue, stats, feedback] = await Promise.all([call("/api/v06/queue"), call("/api/v06/stats"), call("/api/v06/evaluation")]);
      $("v06LabelStats").textContent = `${feedback.sample_size} labeled · ${feedback.confirmed_root_count} root confirmations · top-1 ${feedback.confirmed_root_top1_accuracy == null ? "N/A" : feedback.confirmed_root_top1_accuracy.toFixed(3)} (self-reported demo only)`;
      $("v06Active").textContent = stats.active_groups;
      $("v06Fires").textContent = stats.raw_firings;
      $("v06Dedup").textContent = stats.deduplicated_firings;
      $("v06Groups").replaceChildren();
      if (queue.length === 0) $("v06Groups").textContent = "No correlation groups yet.";
      queue.forEach(g => {
        const button = document.createElement("button");
        button.className = `incident${current === g.id ? " selected" : ""}`;
        button.textContent = `${g.priority.level} · ${g.observed_services.join(" + ")}`;
        const span = document.createElement("span");
        span.textContent = `${g.state.toUpperCase()} · ${g.total_firings} firings (${g.deduplicated_firings} collapsed) · ${g.root_candidate?.service || "RCA unresolved"}${g.snoozed_until ? " · SNOOZED" : ""}`;
        button.appendChild(span);
        button.addEventListener("click", async () => { current = g.id; await refresh(); });
        $("v06Groups").appendChild(button);
      });
      if (current) await show(current);
    } catch (error) { status(`V0.6 connection error: ${error.message}`); }
  };
  document.querySelectorAll("[data-v06-scenario]").forEach(button => button.addEventListener("click", async () => {
    button.disabled = true;
    try {
      const r = await post(`/api/v06/demo/${button.dataset.v06Scenario}`, {});
      current = r.group_ids[0] || null;
      status(`Synthetic ${r.scenario}: ${r.fire_count} firings → ${r.group_count} groups; ${r.dedup_count} duplicate firings collapsed.`);
      await refresh();
    } catch(e) { status(`Injection failed: ${e.message}`); }
    finally { button.disabled = false; }
  }));
  const reason = () => $("v06Reason").value.trim();
  async function decision(action, data) {
    if (!current) return;
    try {
      await post(`/api/v06/groups/${encodeURIComponent(current)}/${action}`, data);
      status(`Saved ${action} for synthetic group ${current.slice(0, 8)}.`);
      await refresh();
    } catch(error) { status(`Action rejected: ${error.message}`); }
  }
  $("v06Ack").addEventListener("click", () => decision("ack", {reason:reason()}));
  $("v06Snooze").addEventListener("click", () => decision("snooze", {minutes:5,reason:reason()}));
  $("v06Resolve").addEventListener("click", () => decision("resolve", {reason:reason()}));
  $("v06Label").addEventListener("click", () => decision("feedback", {
    outcome:$("v06Outcome").value,
    root_service:$("v06ConfirmedRoot").value || null,
    reason:reason()
  }));
  $("v06ImpactApply").addEventListener("click", async () => {
    if (!current) return;
    const field = $("v06Impact").value;
    try {
      await call(`/api/v06/groups/${encodeURIComponent(current)}/impact`, {
        method:"PATCH",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({affected_users_pct:field === "" ? null : Number(field)})
      });
      status("Impact estimate updated; auto-priority recalculated. No paging was performed.");
      await refresh();
    } catch(error) { status(`Impact update rejected: ${error.message}`); }
  });
  (async () => {
    try {
      const [topo, bench] = await Promise.all([call("/api/v06/topology"), call("/api/v06/benchmark")]);
      $("v06Topology").textContent = topo.relations.map(e => `${e.from} → ${e.to}`).join("\n");
      $("v06F1").textContent = bench.aggregate.v06_dependency_window.f1.toFixed(3);
      $("v06Baseline").textContent = bench.aggregate.naive_trace_only.f1.toFixed(3);
      $("v06Benchmark").textContent = bench.aggregate.v06_dependency_window.f1.toFixed(3);
      $("v06BenchCount").textContent = bench.firings;
    } catch(error) { status(`Benchmark/topology load failed: ${error.message}`); }
  })();
  refresh();
  setInterval(refresh, 5000);
})();
