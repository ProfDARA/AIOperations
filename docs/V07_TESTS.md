# V0.7 verification and research limits

## Automatic tests

Run:

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
node --check app/static/v07.js
python -m scripts.benchmark_v07 --output docs/benchmark-v07.json
```

`tests/test_v07.py` checks lifecycle state, strict approval inputs, P0 safety, unresolved RCA gating, valid evidence IDs, stale invalidation on new alerts/impact/resolution, SQLite restart, concurrent plan creation, no changes to V0.6 group state, mock failure branching, Markdown report sanitization, bounded Prometheus labels, documented API behavior and frontend integration. Legacy V0.3–V0.6 regression tests are preserved in their original files.

## Synthetic policy invariant battery

`python -m scripts.benchmark_v07` exercises **12 authored cases**:

1. Single-source signals → diagnostic-only plan.
2. Approval without ACK → denied.
3. ACK alone does not change evidence digest.
4. Simulation is pure dry-run mode.
5. Completed plan cannot be simulated again.
6. Corroborated topology hypothesis can create a *proposed review*, not execute it.
7. A new alert makes previous plan stale.
8. Resolution makes previous plan stale.
9. P0 allows only diagnostics.
10. P0 needs extra risk acknowledgment to approve.
11. Injected failure produces `simulation_failed` and stops remaining steps.
12. SQLite plan recovery across restart.

The frozen [`benchmark-v07.json`](benchmark-v07.json) is intended for reproducibility, not performance claims. **12/12 passes on these author-designed scenarios is not 100% RCA accuracy, policy security certification, real MTTR reduction or change success rate.** Independent security review and operationally realistic tests remain required.

## Known gaps / future work

- Nothing connected to real metrics, traces, logs, K8s, cloud deployments or on-call systems.
- No independently labeled causal dataset, inter-rater agreement or blinded validation.
- No authenticated multi-operator approvals or tamper-evident audit log.
- No browser-based accessibility test, no Docker runtime deployment in this build environment.
- No actual rollback reliability testing or recovery verification; the term `rollback` appears only to state *not performed*.

[Source walkthrough](V07_ARCHITECTURE.md) · [Security](V07_SECURITY.md)
