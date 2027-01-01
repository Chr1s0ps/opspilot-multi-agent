# Incident Runbook

## Severity definitions

- **SEV-1** — Customer-facing outage or data-loss risk on a tier-1 service
  (checkout-api, auth-service, billing-api). Example: checkout payment
  timeouts above 30%. Page the on-call immediately, open an incident channel,
  and update stakeholders every 30 minutes.
- **SEV-2** — Major degradation with a workaround, or a tier-1 service
  breaching its error budget. Example: token refresh latency p95 above 2s,
  or an elevated checkout 5xx rate. Page the on-call during working hours
  and notify the service owner.
- **SEV-3** — Minor degradation with no customer impact, typically on a
  tier-2 service (search-index, notifications-worker). Example: stale search
  results or delayed email notifications. Handle in the next business day
  unless it escalates.

## First 15 minutes

1. Acknowledge the page and declare the severity (SEV-1, SEV-2, or SEV-3).
2. Check the service status and the most recent deployment for that service.
   If symptoms started within 60 minutes of a deployment, treat the deploy
   as the prime suspect and prepare a rollback.
3. Post the first stakeholder update: impact, severity, owner, next update time.

## During the incident

- One incident commander owns decisions; one scribe owns the timeline.
- Prefer mitigation (rollback, feature-flag off, scale out) over root-cause
  fixes while customers are affected.
- SEV-1 updates every 30 minutes, SEV-2 every 2 hours, SEV-3 daily.

## Closing the incident

- Mark the incident resolved only after 30 minutes of clean metrics.
- A blameless postmortem is required within 3 business days for every SEV-1
  and for any SEV-2 that breached its resolution target.
