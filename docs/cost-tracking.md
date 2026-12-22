# PTP-01 cost baseline and workshop forecast

Recorded: 2026-12-21. No measured production baseline exists yet. The initial
paid-media budget is $0, adjustable only with owner approval. Local-first does
not mean every resource or service is free.

Start the private usage log before planning PTP-01. Include research, agent
coordination, production, verification, failures, retries, review, editing, and
rework. Publish only sanitized summaries, never billing details or credentials.

## Per-stage records

| Field | Requirement |
|---|---|
| Identity | Run, project, beat, stage, attempt, date, and input/output revisions |
| Category | One-time setup, pilot-only experiment, recurring production, or reuse run |
| AI usage | Actual Copilot/API credits or tokens, active entitlement, and locally recorded billing attribution |
| Media/resources | Narration units, GPU/render time, storage, editing time, and other measured units |
| Pricing | Rate source/date, units, currency, estimated versus actual charge |
| Outcome | Completed, failed, retried, reworked, or reused; reason and evidence link |
| Authorization | Approved envelope/budget reference, limit remaining, escalation if needed |

Keep included allowance consumption and estimated local resource costs separate
from cash spending. Unknown prices remain **pending**, not $0. Token counts are
usage measurements, not authentication tokens; never record credentials.

Separate ordinary `tmcclell` development usage from governed demo-user usage.
Verify actual entitlement/billing attribution rather than assuming it follows
`gh` login, repository ownership, or a token used for an administrative API call.
Do not assume credits transfer between accounts.

## Pilot baseline

Measure the first completed PTP-01 clip and its unchanged-input reuse run
separately. Include failures, retries, and normal rework in production totals,
but do not let cheap reuse runs distort the production rate.

Calculate:

```text
recurring cost per finished minute =
    recurring production cost including normal rework / accepted finished minutes

full-workshop forecast =
    actual spend to date + estimated remaining production + outstanding one-time costs
```

Keep labor, local resource estimates, included AI usage, and cash charges
separately visible. Record assumptions and avoid double-counting setup.

An estimated record may inform a scenario comparison, but it does not enter the
measured recurring production rate or change its forecast status from pending.
The summarizer reports estimated cash separately from measured cash.

## Forecasting the remaining beats

Prepare low, expected, and high forecasts for the remaining 27 beats and the
full workshop. Use planned durations, animation complexity, expected asset reuse,
retry assumptions, both delivery profiles, and unpriced items. Do not simply
multiply the entire pilot cost by 28.

At the PTP-01 owner checkpoint, report measured stage usage, setup versus
recurring cost, cost per finished minute, reuse-run cost, uncertainty, and
forecast. A forecast is not approval to spend.

Update estimates against actuals as clips finish. Flag projected overruns before
committing more spend, explain the expected benefit and local alternatives, and
obtain owner approval before raising the limit. Set time, storage, retry, and
spending limits before each production batch.

## Current baseline

| Item | Status |
|---|---|
| Initial paid-media limit | $0; no increase authorized by this document |
| Offline PTP-01 fixture | Implemented; elapsed test usage only, not a production or accepted-clip baseline |
| Offline unchanged-output reuse run | Implemented; copied fixture evidence is marked `reused`, not counted as a cheap production rate |
| PTP-01 actual usage and charges | Pending measurement |
| Recurring production cost per finished minute | Pending accepted clip and stage log |
| Remaining/full-workshop low, expected, high forecast | Pending pilot baseline |
| Ordinary and demo-lab AI usage attribution | Pending verification |

Standard hosted runners for public repositories are free, subject to platform
limits. Larger runners and other services may be billed. Account for applicable
Actions compute/storage in the isolated lab separately. See
[Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions).
