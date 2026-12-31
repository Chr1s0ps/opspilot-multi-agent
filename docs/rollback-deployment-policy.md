# Rollback and Deployment Policy

## When to roll back

Roll back immediately, without waiting for root cause, when any of these
hold within 60 minutes of a deployment:

- A SEV-1 is declared on the deployed service (for example, checkout-api
  v2.4.2 caused payment timeouts above 30% and was rolled back).
- The 5xx error rate rises above 2% for 10 consecutive minutes on a
  tier-1 service (checkout-api, auth-service, billing-api).
- p95 latency doubles against the pre-deploy baseline for 15 minutes.

## How to roll back

1. The incident commander approves the rollback; for a SEV-1, the on-call
   engineer may roll back first and inform the commander immediately after.
2. Redeploy the previous known-good version (for checkout-api after v2.4.2,
   that was v2.4.1) and mark the bad deployment `rolled_back` in the
   deployments table with the reason in its notes.
3. Watch error rate and latency for 30 minutes before declaring mitigation.
4. The fixed version ships as a new version number with a canary stage
   (as v2.4.3 did), never as a re-push of the rolled-back version.

## Deployment rules

- Tier-1 services deploy with a canary stage and automatic rollback on the
  error-rate trigger above. Tier-2 services (search-index,
  notifications-worker) may deploy directly but keep the same rollback path.
- No feature deployments to a service whose error budget is frozen under
  the SLA and escalation policy.
- Every deployment records version, status, deployer, and notes so the
  deployments table stays the auditable history, including rollbacks.
