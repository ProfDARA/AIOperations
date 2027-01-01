# ExternalSecret / ClusterSecretStore unavailable

## Symptoms
ExternalSecret UpdateFailed, ClusterSecretStore not ready, secret_ready 0, provider authentication errors, unable to refresh secret material.

## Read-only verification
- Inspect ExternalSecret and ClusterSecretStore status and controller warnings.
- Check provider reachability, token permissions, IAM and expiry *without printing secret contents*.
- Compare failure onset against credential and controller changes.
- Escalate any credential rotation to the authorized operator; do not self-remediate.
