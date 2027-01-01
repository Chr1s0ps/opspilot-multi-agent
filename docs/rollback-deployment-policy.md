# Deployment & Automated Rollback Policy

## Canary rollout

All tier-1 deployments require a canary rollout of 5% to 25% to 100%, with
15-minute bake windows between stages. Do not advance a canary while error
rate, latency, payment success rate, or settlement lag is degraded.

## Automatic rollback thresholds

Automatic rollback triggers when any of these thresholds is breached:

- HTTP 5xx rate exceeds 0.5%.
- p99 latency degrades by more than 30% against the pre-deploy baseline.
- A SEV-1 incident is declared on the deployed tier-1 service.
- Payment, ledger, fraud-scoring, or settlement correctness is at risk.

## Mandatory rollback steps

1. Stop the rollout and roll back to the previous known-good version.
2. Mark the deployment `rolled_back` and record the reason in its notes.
3. Watch error rate, p99 latency, payment success, and settlement lag for at
   least 30 minutes after rollback.
4. Post status updates every 30 minutes until the incident is resolved.
5. Ship the fix as a new version through the same canary stages; never
   re-push the rolled-back version.

## Database migrations

Database schema migrations must be backward-compatible and decoupled from
application code releases. A migration that creates lock contention, blocks
settlement, or cannot be safely reversed must be stopped and rolled back
under Incident Commander approval.
