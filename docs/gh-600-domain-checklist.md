# GH-600 evidence and acceptance checklist

Recorded: 2026-12-21. **All six domains are not-started.** This document specifies
required evidence; it is not evidence that the domains have been demonstrated.
Only the owner records acceptance.

Use the official [GH-600 study guide](https://learn.microsoft.com/en-us/credentials/certifications/resources/study-guides/gh-600)
and [certification overview](https://learn.microsoft.com/en-us/credentials/certifications/agentic-ai-developer/).
The planning reference is the guide revision dated 2026-11-30. Capturing a dated
objective snapshot, checking the current guide, and completing the
objective-level mapping remain open tasks.

## Evidence contract

Map every objective to a stable local ID, learning objective, implementation
artifact, executable demo, expected result, negative case, reproduction steps,
observed result, evidence revision, limitations, reviewer, and owner decision.
Label each demo fixture, live, or both. A fixture cannot prove live policy.

Implement machine-readable records such as
`projects/<project-id>/gh-600-evidence.json`. Generate the operator checklist and
CI summary from those records once the schema exists. Do not claim today's
planning table is generated evidence.

Use `not-started`, `evidence-present`, `in-review`, and `accepted`. Report uncovered,
failed, stale, and pending items separately. Reopen affected items when evidence,
versions, or mapped requirements change. Mark lab restrictions as limitations,
not a passing demonstration.

Every objective must have accepted evidence before the owner can accept its
domain. A passing build, closed issue, reviewed document, accepted clip, or
released workshop is not domain acceptance.

## Required domains

| Domain | Required durable evidence | Status |
|---|---|---|
| Prepare agent architecture and SDLC processes | Architecture decision, bounded roles, structured plan schema, SDLC integration map, executable boundary/anti-pattern tests, human plan-review receipt | not-started |
| Implement tool use and environment interaction | MCP/tool manifests, allow/deny lists, repository/branch scope, least privilege, safe execution tests, retry/rollback/escalation traces, tool-call audit | not-started |
| Manage memory, state, and execution | Memory policy, short/long/external state boundaries, checkpoints, fresh-session resume, drift detection, pruning/reset, stale-context tests | not-started |
| Perform evaluation, error analysis, and tuning | Success criteria, qualitative/quantitative cases, logs/traces, root-cause classifications, baseline, thresholds, before/after tuning, regression reruns | not-started |
| Orchestrate multi-agent coordination | Role definitions, orchestration pattern, isolation, overlap/conflict fixtures, handoffs, run manifests, post-hoc analysis, stall/failure recovery, replacement/retirement evidence | not-started |
| Implement guardrails and accountability | Autonomy/risk table, approval gates, least privilege, policy/permission tests, irreversible-action controls, audit trail, review/exception/rollback receipts | not-started |

## Executable cases to implement

- Architecture: expose an anti-pattern, block an unapproved plan, and inspect
  autonomy/intervention signals in an actual run.
- Tools: exercise remote GitHub MCP, registry/allowlists, branch scope, and CI.
  Keep branch/PR creation in a separately authorized isolated exercise, not the
  read-only story demo.
- State: resume in a fresh session/environment, expire stale memory, and reject
  conflicting checkpoints without repeating completed steps.
- Evaluation: establish baseline/thresholds, classify an observed failure, tune
  one variable, and rerun the failing and regression cases.
- Coordination: run independent tasks in parallel, detect overlap, and
  replace/retire an agent without losing continuity or audit records.
- Guardrails: demonstrate autonomy levels, blocked unauthorized actions, voice
  consent, accurate representation, and other Responsible AI criteria.

## Organization and enterprise exercises

The public repository remains under `tmcclell`. These exercises belong in a
separate isolated lab with the appropriate Copilot Business/Enterprise
entitlement and effective administrative rights. The lab is not yet verified.
Track owner prerequisites in [#2](https://github.com/tmcclell/workshop_puppets/issues/2).

- [ ] Verify the lab GitHub identity and effective organization/enterprise role;
  Entra administration alone is insufficient.
- [ ] Verify the governed test user's Copilot entitlement, usage attribution,
  policy scope, environment lifetime, and recovery/export plan.
- [ ] Configure the "MCP servers in Copilot" policy.
- [ ] Configure an MCP registry and registry-only restriction.
- [ ] Configure an MCP allowlist and demonstrate an allowed server and a blocked
  server outside it.
- [ ] Prepare the organization for custom agents.
- [ ] Test enforcement as a governed user; document inherited enterprise policies
  that constrain organization settings.
- [ ] Review sanitized evidence before public import; retain raw configuration,
  credentials, tenant/account mappings, and billing data privately.
- [ ] Record limitations for anything not demonstrated live.

Personal Copilot sessions outside those policies cannot prove enforcement.
Demo configuration, policy enforcement, and AI credit attribution are separate
checks; do not assume one account's credits transfer to another.

## Owner domain acceptance

These boxes are reserved for the owner and are deliberately unchecked.

- [ ] Prepare agent architecture and SDLC processes
- [ ] Implement tool use and environment interaction
- [ ] Manage memory, state, and execution
- [ ] Perform evaluation, error analysis, and tuning
- [ ] Orchestrate multi-agent coordination
- [ ] Implement guardrails and accountability

Assign a human refresh owner and review trigger for study-guide changes. Preserve
the previous snapshot and decisions; remap changed objectives and reopen affected
acceptances rather than silently retaining completion.
