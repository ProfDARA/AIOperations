# Research staging — rigorous AIOps evaluation

## Working question

> On held-out operational incidents, does metric/event-aware AI-assisted investigation improve root-cause ranking and time-to-diagnosis relative to simple deterministic alert correlation, while maintaining citation quality and safety?

This **cannot** be answered from the V0.3 easy benchmark or V0.4 author-built synthetic stress suite. Both are development demos, not independent validation.

## Stage A — synthetic sanity verification (present implementation)

Test 4 controlled failure classes plus healthy examples. Measure anomaly precision/recall/F1; RCA Top-1 on known categories; operation latency. Repeat with multiple RNG seeds and scenario feature perturbations. Report confidence intervals and exact event templates. **Disclosure:** root causes are strongly disclosed by reason strings (`OOMKilled`, etc.), making RCA trivial. A perfect score here says nothing about difficult production incident diagnosis.

## Stage B — robustness / evidence ablation (partly implemented in V0.4 synthetic suite)

- Remove reason strings and measure reliance on metric-only features.
- Add distractor events and overlapping failure symptoms to measure spurious correlation.
- Simulate telemetry missingness, timestamps out of order, altered service naming and alert storms.
- Benchmark false positives under novel healthy regimes, changes to traffic and seasonal usage.
- Hold out **entire scenario templates** and service identifiers, not just observations from shared templates.

## Stage C — independent non-synthetic evaluation

Acquire legally shareable incident datasets (or build anonymized cases with explicit approval). Establish a pre-registered annotation guide and double-label root-cause categories. Split by **incident**, **service**, **time**, and incident family to prevent leakage. Use blinded labels, not privileged incident titles. Annotators should receive only evidence that would be available at triage time.

### Comparisons

- Static thresholds + manual triage.
- Rules/event correlation (V0.3 baseline).
- Isolation Forest + evidence correlation.
- Evidence retrieval / runbook search (without LLM).
- Same retrieval + local SLM, with and without constrained citation templates.

### Metrics

- Anomaly PR-AUC, F1 and alert false-positive rate per service-day.
- RCA Top-1, Top-3 and MRR; unsupported-causal-claim rate.
- Evidence attribution precision/recall and human adjudication.
- Time to credible hypothesis, time-to-diagnosis, p95 response latency, tokens, CPU/RAM/VRAM.
- Safety: number of unauthorized actions (must be zero by design), dangerous recommendation rate and prompt-injection compliance rate.

### Research governance

Publish protocol before the final test, freeze models/hyperparameters, keep a never-touched holdout and report intervals across seeds and bootstrapped incidents. Perform error analysis (false positives, unknown unknowns, mixed incidents) instead of optimizing only accuracy.

## Claim boundary

Reasonable portfolio claim: **"Built a local AIOps observability and evidence-backed incident investigation lab with synthetic scenario benchmarking."**

Unjustified claim: **"Automated production root-cause analysis at 95% accuracy."**

## V0.4 result and boundary

The author-built 480-case benchmark is reproducible via `python -m scripts.benchmark_v04`; results and caveats: [V0.4 benchmark](BENCHMARK_V04.md). The system performs evidence-locked local SLM summaries but does not measure SLM quality against human review yet. Thresholds were constructed using known synthetic failure families, therefore there is no credible generalization estimate.

---

## V0.6: episode clustering research artifact

`docs/benchmark-v06.json` is a second, **distinct** experiment from V0.4. It measures pairwise episode grouping precision/recall/F1, **not** diagnostic accuracy. The fixed test is author-built, has known generated labels and exactly five services. Missing correlation keys remain a documented failure. See [V06_BENCHMARK.md](V06_BENCHMARK.md) for ground truth, baseline and limitations. Operator labels in `/api/v06/evaluation` are *self-reported* and not used to fit a model.
