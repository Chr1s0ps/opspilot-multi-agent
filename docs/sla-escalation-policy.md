# SLA and Escalation Policy

These numbers are the source of truth shared with `data/init.sql`
(`sla_targets` table). If one changes, change both in the same pull request.

## Targets by tier

- **Tier-1 services** (checkout-api, auth-service, billing-api):
  99.95% monthly availability, 15-minute first response, and a
  240-minute (4-hour) resolution target.
- **Tier-2 services** (search-index, notifications-worker):
  99.90% monthly availability, 60-minute first response, and a
  480-minute (8-hour) resolution target.

## Escalation ladder

1. **0 minutes** — The on-call engineer is paged for SEV-1 and SEV-2
   incidents on tier-1 services; tier-2 incidents create a ticket first.
2. **15 minutes** — If a tier-1 incident has no first response within
   15 minutes, escalate to the service owner (for example, payments-team
   for checkout-api and billing-api, identity-team for auth-service).
3. **60 minutes** — If a SEV-1 is not mitigated within 60 minutes, escalate
   to the engineering manager and start 30-minute stakeholder updates.
4. **Resolution target** — Breaching the 240-minute tier-1 or 480-minute
   tier-2 resolution target automatically requires a postmortem and an
   error-budget review before the next feature deployment to that service.

## Error budget rule

If a service burns more than 50% of its monthly error budget in a single
incident, feature deployments to that service freeze until reliability work
restores the budget. SEV-1 incidents always count against the budget of the
affected tier-1 service.
