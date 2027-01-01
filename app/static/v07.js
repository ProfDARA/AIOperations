"use strict";
// V0.7 console: HTML textContent only, never HTML from incident descriptions.
// The only writes are calls to sandbox plan state endpoints; no shell commands.
(() => {
  const el = id => document.getElementById(id);
  let groupId = null;
  let planId = null;

  async function request(url, options = {}) {
    const res = await fetch(url, options);
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      const detail = typeof err.detail === "string" ? err.detail : JSON.stringify(err.detail || {});
      throw new Error(`HTTP ${res.status}: ${detail}`);
    }
    return res.json();
  }
  const post = (url, value) => request(url, {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(value)
  });
  function message(text) { el("v07Status").textContent = text; }
  function listLines(node, lines) {
    node.replaceChildren();
    for (const line of lines) {
      const li = document.createElement("li");
      li.textContent = line;
      node.appendChild(li);
    }
  }

  async function planDetail(id) {
    const plan = await request(`/api/v07/plans/${encodeURIComponent(id)}`);
    planId = id;
    el("v07PlanInfo").textContent = `${plan.status.toUpperCase()} · ${plan.scope} · ${plan.steps.length} steps · revision ${plan.revision} · digest ${plan.evidence_digest.slice(0, 12)}...` +
      (plan.blockers.length ? ` · blocked: ${plan.blockers.join(" ")}` : "");
    listLines(el("v07Steps"), plan.steps.map(step =>
      `${step.id} [${step.kind}] ${step.title} · ${step.rationale} · evidence: ${step.evidence_ids.join(", ")}`));
    listLines(el("v07Citations"), plan.runbook_citations.map(ref => `Offline: ${ref} (not proof)`));
    const selector = el("v07FailStep");
    selector.replaceChildren();
    const none = document.createElement("option"); none.value = ""; none.textContent = "No injection";
    selector.appendChild(none);
    plan.steps.forEach(step => {
      const option = document.createElement("option");
      option.value = step.id;
      option.textContent = `${step.id} — ${step.action}`;
      selector.appendChild(option);
    });
    el("v07Approve").disabled = plan.status !== "draft";
    el("v07Simulate").disabled = plan.status !== "approved";
    const events = plan.simulation?.events || [];
    listLines(el("v07Results"), events.map(row =>
      `${row.step_id}: ${row.outcome} · ${row.action} · ${row.effect}`));
    if (plan.simulation) message(`${plan.status}: ${plan.simulation.notice}`);
    if (plan.status === "stale") message("Plan stale: incident evidence/state/priority changed. Create a new plan.");
  }

  async function refresh() {
    try {
      const stats = await request("/api/v07/stats");
      el("v07Total").textContent = stats.plans;
      el("v07Approved").textContent = stats.by_status.approved;
      el("v07Stale").textContent = stats.by_status.stale;
      el("v07Simulated").textContent = stats.by_status.simulated + stats.by_status.simulation_failed;
      if (!groupId) return;
      const plans = await request(`/api/v07/plans?group_id=${encodeURIComponent(groupId)}`);
      const parent = el("v07Plans"); parent.replaceChildren();
      if (!plans.length) parent.textContent = "No plans for this incident. Create one.";
      plans.forEach(plan => {
        const btn = document.createElement("button");
        btn.className = `incident${planId === plan.id ? " selected" : ""}`;
        btn.textContent = `${plan.status} · ${plan.scope}`;
        const sub = document.createElement("span");
        sub.textContent = `${plan.created_at} · ${plan.id.slice(0, 8)} · revision ${plan.revision}`;
        btn.appendChild(sub);
        btn.addEventListener("click", () => planDetail(plan.id).catch(e => message(e.message)));
        parent.appendChild(btn);
      });
      if (planId && plans.some(p => p.id === planId)) await planDetail(planId);
    } catch (error) { message(`V0.7 refresh error: ${error.message}`); }
  }

  // V0.6 dispatches the selected synthetic incident group ID.
  document.addEventListener("aiops:group-selected", async event => {
    const next = event.detail.groupId;
    if (next === groupId) return;
    groupId = next;
    planId = null;
    el("v07Current").textContent = `Selected sandbox group: ${groupId}`;
    el("v07Create").disabled = false;
    el("v07Approve").disabled = true;
    el("v07Simulate").disabled = true;
    el("v07Postmortem").href = `/api/v07/groups/${encodeURIComponent(groupId)}/postmortem.md`;
    el("v07PlanInfo").textContent = "Create a new plan from current evidence.";
    listLines(el("v07Steps"), []);
    listLines(el("v07Citations"), []);
    listLines(el("v07Results"), []);
    await refresh();
  });

  el("v07Create").addEventListener("click", async () => {
    if (!groupId) return;
    try {
      const p = await post(`/api/v07/groups/${encodeURIComponent(groupId)}/plans`, {});
      planId = p.id;
      message(`Created ${p.scope} plan. ACK incident above, then approve.`);
      await refresh();
    } catch (e) { message(`Cannot prepare: ${e.message}`); }
  });
  el("v07Approve").addEventListener("click", async () => {
    if (!planId) return;
    try {
      const p = await post(`/api/v07/plans/${encodeURIComponent(planId)}/approve`, {
        reason: el("v07Reason").value.trim(), risk_acknowledged: el("v07Risk").checked
      });
      message(`Local demo approval saved for ${p.id.slice(0, 8)}. This is NOT real authorization.`);
      await refresh();
    } catch (e) { message(`Approval rejected: ${e.message}`); await refresh(); }
  });
  el("v07Simulate").addEventListener("click", async () => {
    if (!planId) return;
    try {
      const p = await post(`/api/v07/plans/${encodeURIComponent(planId)}/simulate`, {
        fail_step: el("v07FailStep").value || null
      });
      message(`${p.status}: mock results only. No infrastructure actions performed.`);
      await refresh();
    } catch (e) { message(`Simulation rejected: ${e.message}`); await refresh(); }
  });
  el("v07Postmortem").addEventListener("click", event => {
    if (!groupId) { event.preventDefault(); message("Select an incident first."); }
  });
  refresh();
  setInterval(refresh, 6000);
})();
