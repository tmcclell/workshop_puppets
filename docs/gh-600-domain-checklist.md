# GH-600 evidence and acceptance checklist

Recorded: 2026-12-21. **All six domains are not-started.** The guide has been
reviewed and mapped to 19 machine-readable objective areas, but no domain has
evidence or owner acceptance. This document specifies required evidence; it is
not evidence that the domains have been demonstrated.

Use the official [GH-600 study guide](https://learn.microsoft.com/en-us/credentials/certifications/resources/study-guides/gh-600)
and [certification overview](https://learn.microsoft.com/en-us/credentials/certifications/agentic-ai-developer/).
The planning reference is the guide revision dated 2026-11-30. The dated map is
`projects/purrmission-to-proceed/gh-600-evidence.json`; every record preserves
the guide indicators, planned artifact, demonstration, positive and negative
result, reproduction, limitations, status, and owner decision. It is validated by
the offline repository checks. Refresh the guide before collecting live
evidence and reopen affected objectives after a mapped requirement changes.

## Evidence contract

Map every objective to a stable local ID, learning objective, implementation
artifact, executable demo, expected result, negative case, reproduction steps,
observed result, evidence revision, limitations, reviewer, and owner decision.
Label each demo fixture, live, or both. A fixture cannot prove live policy.

The current machine-readable record is
`projects/purrmission-to-proceed/gh-600-evidence.json`, validated by
`schemas/gh600-evidence.schema.json`. The CLI summary counts mapped objectives;
the status is still not-started. Do not claim the planning map is generated
execution evidence.

## Objective-level map

Detailed guide indicators, positive and negative cases, reproduction steps,
planned artifacts, limitations, and decisions are in the machine-readable
record linked above. This table is the operator-facing index.

| ID | Guide objective | Planned executable demonstration | Status |
|---|---|---|---|
| D1.1 | Integrate agents into the SDLC | Validate a structured plan with anti-pattern and missing-success-criteria cases | not-started |
| D1.2 | Separate planning, reasoning, and action | Produce a read-only plan and block execution without a scoped approval | not-started |
| D1.3 | Configure observability and human control | Inspect run events, hashes, failures, and owner checkpoints | not-started |
| D2.1 | Select and configure agent tools | Compare each custom-agent role with its handoff's minimum tools | not-started |
| D2.2 | Configure MCP servers, registries, and allowlists | In the isolated governed lab, allow one server and block a non-allowlisted server | not-started |
| D2.3 | Integrate agents into development environments | Validate repository/branch/CI scope on Ubuntu and Windows | not-started |
| D2.4 | Implement safe execution and errors | Inject failure, bound retry, reject stale input, and resume with a trace | not-started |
| D3.1 | Implement memory strategies | Apply expiration, pruning, reset, and task-scope fixtures | not-started |
| D3.2 | Persist state and manage drift | Resume unchanged in a fresh process and reject a changed fixture | not-started |
| D3.3 | Preserve state across tools and environments | Reconstruct and transfer sanitized run state without conflicts | not-started |
| D4.1 | Define evaluation signals | Evaluate safety, permissions, evidence, recovery, captions, and learning outcome | not-started |
| D4.2 | Analyze failures and root causes | Classify injected, stale-permission, and stale-input failures from artifacts | not-started |
| D4.3 | Tune agent behavior | Record one instruction or tool change with targeted and regression results | not-started |
| D5.1 | Operate multi-agent workflows | Isolate roles and detect overlap, duplication, and contradiction | not-started |
| D5.2 | Observe multi-agent behavior | Reconstruct proposals, handoffs, decisions, and outcomes post hoc | not-started |
| D5.3 | Recover from multi-agent failure | Preserve partial work and pause for human review at conflicts or stalls | not-started |
| D5.4 | Manage agent lifecycle | Add, replace, and retire a role while preserving handoff continuity | not-started |
| D6.1 | Define autonomy levels | Exercise T0-T3 classification and prevent tier lowering | not-started |
| D6.2 | Implement guardrails and human intervention | Reject invalid approvals and unsafe public data with no fallback success | not-started |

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
