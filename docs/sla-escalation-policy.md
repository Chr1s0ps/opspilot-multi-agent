# SLA & Escalation Matrix Policy

These numbers are the source of truth shared with `data/init.sql`
(`sla_targets` table). If one changes, change both in the same pull request.

## Service SLA targets

- **payment-gateway-api** (tier-1): 99.99% availability, 5-minute response,
  60-minute resolution.
- **ledger-settlement-engine** (tier-1): 99.95% availability, 15-minute
  response, 240-minute resolution.
- **fraud-scoring-worker** (tier-1): 99.95% availability, 10-minute
  response, 120-minute resolution.
- **kyc-verification-service** (tier-2): 99.90% availability, 60-minute
  response, 480-minute resolution.
- **notification-dispatcher** (tier-2): 99.50% availability, 120-minute
  response, 720-minute resolution.

## Tier rules

- Tier-1 services require 99.95% or higher uptime and a 15-minute or faster
  response target.
- Tier-2 services follow a 60-minute standard response target, except
  notification-dispatcher, whose approved target is 120 minutes.

## Escalation timelines

- Unacknowledged SEV-1 alerts auto-escalate to the Engineering Director at
  10 minutes.
- Unacknowledged SEV-1 alerts auto-escalate to the VP of Engineering at
  20 minutes.
- Tier-2 incidents escalate to the Squad Lead after 45 minutes without
  acknowledgement or meaningful progress.
- Breaching a service resolution target requires a postmortem and an
  error-budget review before the next feature deployment to that service.
