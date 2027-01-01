# Container OOMKilled / memory pressure

## Symptoms
OOMKilled, out of memory, memory allocation failure, high memory_pct, container restarts, memory limit exceeded.

## Read-only verification
- Review pod last terminated reason and restart history.
- Compare memory working set with configured limits and recent changes.
- Inspect heap and allocation behaviour with approved non-invasive tooling.
- Recommend a resource limit change for review; do not execute one.
