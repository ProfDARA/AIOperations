# CrashLoopBackOff / application startup failure

## Symptoms
BackOff, CrashLoopBackOff, startup error, repeated restart_delta, reduced ready pods, failed health probe, deployment rollout.

## Read-only verification
- Inspect previous container logs, startup errors and exit status.
- Compare readiness/liveness probes with the recent rollout.
- Verify dependencies and configuration without disclosing credentials.
- Propose rollback to an operator; this lab never runs kubectl.
