# Decisions and approval boundaries

Recorded: 2026-12-21. These are planning decisions, not implementation evidence,
execution permissions, spending approval, or release acceptance.

## Recorded decisions

| ID | Decision |
|---|---|
| D01 | Keep `tmcclell/workshop_puppets` public for source, issues, and Pages. Do not transfer the repository. |
| D02 | Prove PTP-01 end to end, including failure/recovery, before scaling to the remaining 27 beats. |
| D03 | Teach agentic development to developers, leaders, and developer-adjacent roles; no required attendee setup or exam preparation. |
| D04 | Use a local Python runner and bounded Copilot custom agents. Actions validates sanitized offline fixtures/evidence, not production media. |
| D05 | The owner alone accepts consequential actions, assets, releases, and domains. Agents and CI do not approve themselves. |
| D06 | Use cleared existing character assets and import sanitized skills and lessons with provenance. Owner source-reuse authorization does not clear third-party rights. |
| D07 | Use local Windows/GPU resources, Blender, ComfyUI, local Kokoro TTS, and CapCut handoffs. Pin validated versions and asset hashes. |
| D08 | Host approved clips on the owner's approved YouTube channel; Pages is a video-access index only. Upload, publication, and deployment need separate approvals. |
| D09 | Start local-first with a $0 paid-media budget; it can change with owner approval. Measure PTP-01 costs and forecast the full workshop. |
| D10 | Calibrate measurable quality thresholds at the PTP-01 owner review before batch production. |
| D11 | Keep character-led and human-led versions from shared beats, each with separate owner acceptance. |
| D12 | Defer the second topic and reuse demonstration until the first workshop is complete. No fixed schedule. |
| D13 | Use `tmcclell` for ordinary Copilot development, verifying actual identity/entitlement/usage separately from repository authentication. Use a separate isolated demo lab for organization/enterprise exercises. |
| D14 | Use risk tiers and bounded batch approvals to avoid an individual prompt for every reversible local production step. |

## Account and demo-lab separation

GitHub CLI authentication, Copilot identity, repository permissions, Copilot
entitlement, and policy applicability must be verified separately. A repository's
location alone does not establish which account supplies AI usage or which
policies govern a session.

Use task-specific credentials with minimum permissions. Check inherited
`COPILOT_GITHUB_TOKEN`, `GH_TOKEN`, and `GITHUB_TOKEN` before launching a session;
token overrides can select an unintended identity. Keep credentials out of
source, logs, issue bodies, screenshots, and evidence.

Before relying on the demo environment, verify its GitHub identity, organization
or enterprise administrative permissions, Copilot entitlement, effective policy
scope, billing attribution, environment lifetime, and recovery/export plan.
Changing admin settings and proving enforcement are different tasks. Enforcement
tests must use a user governed by those policies, with positive and negative
cases and sanitized evidence. An outside `tmcclell` session is not proof.

The specific lab destination remains unverified. Keep private tenant details,
account mappings, policy exports, and raw evidence private. Only reviewed,
sanitized results may be imported into the public repository. Do not alter
shared production organization policies for an isolated exercise.

## Independent review: target workflow

This workflow is planned, not configured yet:

1. A PR passes required tests, schema validation, lint, and secret/public-safety
   checks.
2. Automatic Copilot code review runs on the PR.
3. A read-only security-reviewer agent reviews the diff in a fresh context. It
   does not review its own implementation, write changes, or dismiss/downgrade
   findings.
4. The owner records a disposition for every finding: fixed, accepted risk with
   rationale, or a follow-up issue. Unresolved blocking findings prevent merge.
5. The owner merges after reviewing the evidence.

An author cannot approve their own PR. The proposed solo-maintainer ruleset
requires a PR and passing status checks, with zero required approving reviews.
Owner merge is the human gate. Agents push only to branches.

Review includes instructions, source claims, scripts, tool/MCP permissions,
prompt-injection exposure, secrets, dependency risk, egress, write/branch scope,
and publication side effects. Link IDE-assisted findings and reproducible
pipeline results to the reviewed revision. Review does not authorize an external
action or accept a GH-600 domain.

## Risk tiers

| Tier | Examples | Required control |
|---|---|---|
| T0: read-only | Reading, planning, research, offline validation/tests | Autonomous within scope, logged |
| T1: reversible local writes | Branch commits, drafts, local Blender/ComfyUI/Kokoro output in scratch space | Owner-signed batch envelope specifying inputs, scope, budget, retries, and stop conditions |
| T2: consequential but recoverable | Merge, asset acceptance, source import, agent permission/MCP changes | Separate owner-signed action/version decision |
| T3: external, irreversible, or compliance | Spend increase, upload, publication/visibility, Pages deployment, domain acceptance, withdrawal, key rotation | Separate single-use owner-signed action/version approval |

Unknown actions default to T3. Agents cannot lower tiers. Changing the table is a
T2 decision. Changes outside a T1 envelope require a new envelope. No accepted
media is overwritten; edits produce a new version.

Approval verification must bind the trusted owner identity, action, scope,
input/artifact hashes, decision, time, expiry where applicable, revocation state,
and unique request ID. Use an established signing tool and owner key outside
agent write scope. Keep signing credentials inaccessible to agents and CI.

Retain acceptance receipts for audit, but never reuse them as permission to
execute. Prevent replay on retry/resume. Changed inputs invalidate dependent
decisions. Dry-run valid, absent, tampered, wrong-signer, wrong-scope, expired,
revoked, replayed, and changed-input cases before enabling consequential actions.

This document defines the intended mechanism; it does not claim that mechanism
is implemented or that current planning work has signed production receipts.

## Recommendations awaiting owner confirmation

Track these in [owner checklist #2](https://github.com/tmcclell/workshop_puppets/issues/2).
Do not treat unchecked items as implemented or accepted.

| Area | Recommendation / outstanding verification |
|---|---|
| Private storage | Three copies on workstation, external drive, and encrypted versioned off-site storage; choose provider and pass a restore test |
| Signing-key custody | Hardware key or password manager, never agent-accessible or in a synced folder |
| Toolchain | Python 3.12, uv lockfile, pytest, jsonschema, ruff, offline Ubuntu/Windows CI; validate Blender 5.3, ComfyUI/custom nodes, Kokoro versions |
| Risk controls | Confirm the tier table, batch-envelope details, and dry-run results |
| Review | Confirm the independent review workflow and verify automation/entitlements before relying on it |
| YouTube | "Not made for kids" audience setting; disclose AI characters/voices; assess altered/synthetic-content labeling per upload |
| Pages | Privacy-enhanced YouTube embeds or plain links; no autoplay |
| Learning outcomes | Rubric review with viewers from each audience group; retention only a secondary signal |

## Owner gates

The owner alone checks verification/acceptance boxes. Agents prepare evidence
and report status. Keep separate decisions for the public brief, source/asset
acceptance, signing-key setup and approval dry runs, PTP-01 and its cost/quality
baseline, spending increases, each delivery version, upload, publication, Pages,
and each GH-600 domain. No issue closure or passing build substitutes for these.

## References

- [Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions)
- [Actions limits](https://docs.github.com/en/actions/reference/limits)
- [Managed-user restrictions](https://docs.github.com/en/enterprise-cloud@latest/admin/managing-iam/understanding-iam-for-enterprises/abilities-and-restrictions-of-managed-user-accounts)
- [Pages limits](https://docs.github.com/en/enterprise-cloud@latest/pages/getting-started-with-github-pages/github-pages-limits)
