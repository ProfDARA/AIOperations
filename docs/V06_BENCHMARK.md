# V0.6 Development Evaluation Protocol

**Scope:** *alert episode grouping* in a deliberately fictional service topology. **Not** ML anomaly detection, RCA diagnostic accuracy, true MTTR, real uptime, or production precision.

## Reproduce

```bash
python -m pip install -r requirements-dev.txt
python -m scripts.benchmark_v06 --seed 606 --repeats 12 --output docs/benchmark-v06.json
python -m pytest -q
```

Frozen output: [benchmark-v06.json](benchmark-v06.json). The regression test compares the exact frozen dictionary to re-running `run(seed=606,repeats=12)`.

## Ground truth and baselines

`scripts/benchmark_v06.py` generates events with **true episode labels kept out of the engine input**. Each experiment includes:

- **Dependency cascade:** database → payments → gateway → frontend; same trace key.
- **Alert storm:** repeated gateway timeouts within the duplicate window.
- **Trace collision:** payments and catalog (sibling consumers) share an accidentally reused key but belong to separate episodes.
- **Trace missing:** connected services of a true episode have no shared key; both algorithms can split them.
- **Time expiry:** key is reused after the correlation window; must create another group.

**Naive baseline** groups by raw `correlation_key` (or `(service,kind)` when missing), ignoring the graph and time. **V0.6** requires key + time + topology (120s idle/15m absolute episode cap); repeated firings collapse. The same fixed experiment is fed through both rules. The simulator authors also wrote the grouping rules and topology: risk of design bias is high.

## Metrics, rigor, and limitations

Pairwise event grouping counts all unordered pairs of **alert firings**. For a pair, 'same episode' is a positive class.

- **TP:** same true episode and same predicted group.
- **FP:** different true episodes but same predicted group (dangerous false merge).
- **FN:** same episode but different groups (missed correlation).
- Precision = TP/(TP+FP), recall = TP/(TP+FN), F1 = harmonic mean. Zero denominators yield `null` (not a fake 0) for per-condition reports.

| Metric | Baseline | V0.6 |
|---|---:|---:|
| Precision | 0.8088 | **1.0000** |
| Recall | 0.9821 | 0.9821 |
| F1 | 0.8871 | **0.9910** |
| TP | 660 | 660 |
| FP | 156 | **0** |
| FN | 12 | **12** |

`repeats=12`, **204 alert firings**, **84 deduplicated firings**, seed 606. These numbers are **synthetic author-built regression evidence only**, not an empirical claim about production reliability.

The perfect precision arises because test families are intentionally simple and neatly follow the five-service declared graph. It is neither a robust robustness guarantee nor evidence of zero false merges on real traces. Missing-trace false negatives persist deliberately. F1 computed on this toy dataset should not be mixed with older V0.4 RCA Top-1 results.

## Scientific hardening checklist before publication

- Collect a **permitted, sanitized and independently annotated** incident corpus; do not export credentials/PII/client logs.
- Split by incident family, service and time window to prevent train–test leakage.
- Compare fixed-key, exact fingerprint, graph+key, graph-only and a learned correlation model under matched load.
- Add noisy timestamps, trace collisions across related services, skew, partial dependencies, unknown topology, delayed logs, and contradictory signals.
- Report P/R/F1 plus confidence intervals, alert volume, latency, policy sensitivity, abstention, and cost.
- Have at least two reviewers annotate suspected causal links blindly; resolve disagreements and report inter-rater agreement.
- Evaluate impact of wrong merge separately from wrong split; false merges can mask independent P0 outages.

The current V0.6 benchmarks are appropriate for a **portfolio demo + regression suite**, not a research paper's external validity claim.
