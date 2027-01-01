# Production Incident Response Runbook

NovaPay Core Platform incident response for FinTech and digital payments
infrastructure.

## Declare and assign

1. Declare the incident in #ops-war-room within 5 minutes of the alert.
2. For SEV-1 and SEV-2 incidents, assign an Incident Commander (IC) and a
   Communications Lead.
3. Record the affected service, severity, start time, customer impact, and
   current status in the incident record.

## First checks

1. Check recent deployments from the last 2 hours first.
2. If a recent deployment correlates with the incident by more than 70%,
   initiate an immediate rollback under the rollback deployment policy.
3. Check service health, upstream bank or partner status, database locks,
   queue backlogs, cache pressure, and error-rate changes.

## Communications

- Post status page updates every 30 minutes until the incident is resolved.
- The Communications Lead owns stakeholder updates; the Incident Commander
  owns mitigation decisions.
- Prefer mitigation, such as rollback, traffic rerouting, circuit-breaker
  changes, or scaling, over root-cause fixes while payments are affected.

## Closing the incident

- Mark the incident resolved only after metrics return to normal and the
  affected payment or settlement flow is verified.
- Record the root cause, mitigation, rollback version if any, and follow-up
  actions in the incident summary.
