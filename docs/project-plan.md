# Project plan

Recorded: 2026-12-21. This is the public-safe project plan, not an acceptance
record. The repository now contains the Phase 0 documents and an offline PTP-01
fixture implementation. Capabilities are planned unless explicitly evidenced.

## Goal and scope

Build a reusable, source-controlled authoring and delivery pipeline for an
approximately 60-minute animated, narrated workshop. Deliver **Purrmission to
Proceed** first, using a four-character SDLC, security, and governance story.
Keep all public content free of customer, confidential, and unverified claims.

The audience is developers, leaders, and people in developer-adjacent roles
learning about agentic development. Use one shared story with a technical path
for builders and a decision-making path for reviewers. The workshop is not exam
preparation for attendees. Repository GH-600 evidence is a separate acceptance
track from learner outcomes.

Prove one complete beat, PTP-01, before producing the remaining 27 beats. Keep
story, cast, duration, and beat count in project data rather than runner code.
Choose a second workshop only after the first is complete.

## Learning outcomes

| Audience | Observable outcome |
|---|---|
| Developers | Describe an agent's allowed tools and trace a release through its commit and workflow run to its artifact. |
| Leaders | Distinguish autonomous actions from human decisions and justify proceed, hold, or escalate using evidence. |
| Developer-adjacent roles | Identify missing evidence, specify a handoff, and explain who should resolve it without writing code. |

Assume no prior agent experience. Explain Git and pull requests in plain language
as needed. Use a narrated walkthrough with a pause, learner decision, and answer
rationale rather than a required lab. No viewer accounts, paid tools, or setup.
Provide an equivalent captioned explanation.

For PTP-01, show an incomplete release-to-artifact chain. Assess whether the
viewer can identify the missing link and choose a safe next action. Include
orientation, practice pauses, and a closing scenario in the full workshop.
Account for pauses in the approximately 60-minute running time.

## Operating boundaries

Keep `tmcclell/workshop_puppets` public for development, issues, and Pages. Use
`tmcclell` for ordinary Copilot work, subject to separately verifying the active
Copilot identity, entitlement, and actual usage attribution.

Use an isolated demo environment for organization and enterprise configuration
exercises. Its GitHub identity, administrative access, Copilot entitlement,
effective policies, lifetime, and recovery arrangements still need verification.
Entra administration alone does not establish GitHub administration. Test policy
enforcement as a governed user; an outside session cannot prove that enforcement.
Bring back only sanitized evidence. See [decisions](decisions.md).

Production runs locally on Windows with GPU/ComfyUI, Blender, and local Kokoro
text-to-speech. A local Python runner coordinates bounded Copilot custom agents
and owns permissions, state, retries, approvals, and resume. Agents propose work,
not permissions. GitHub Actions verifies public-safe fixtures and evidence; it
does not control the production workstation or render production media.

Standard GitHub-hosted runners are free for public repositories, subject to
runtime, concurrency, and storage limits. Larger runners, AI usage, and media
services have separate costs. No choice in this plan authorizes spending,
generation, uploads, publication, or deployment.

## Public and private storage boundary

The public boundary starts before the first push. Branches, issues, pull
requests, LFS objects, logs, and artifacts must already be safe to disclose.
LFS is not access control, and CI cannot sanitize a disclosure after the fact.

Use synthetic fixtures, portable asset IDs, and redacted receipts. Keep private
URLs, source path mappings, customer details, credentials, raw traces, models,
uncleared media, raw projects, and masters outside the checkout, not merely in
ignored folders. Review metadata and rights as well as visible content.

Source reuse has owner authorization in principle. Before each import, record
origin, permission or license, permitted uses, source/output hashes, scope,
acceptance state, and review decision. Authorization does not clear third-party
voices, fonts, music, models, likenesses, or generated outputs.

Retain masters, raw projects, source tracks, cost logs, and approval records in
private production storage. The recommended backup design is three copies:
workstation, external drive, and encrypted versioned off-site storage. Test a
restore before PTP-01 acceptance. Keep signing keys outside agent access and
synced folders. Provider selection and storage verification remain owner tasks.

## Proposed repository layout

These are repository boundaries. Only paths that are present in the current
checkout are implemented; the table is not evidence that a production tool is
ready.

| Path | Intended content |
|---|---|
| `docs/` | Architecture, decisions, operator procedures, domain map, and publication policy |
| `characters/<character>/` | Cleared references, continuity, voice intent, accepted scope, provenance |
| `projects/<project-id>/` | Brief, beats, script, fixtures, demo evidence, decisions, sanitized receipts |
| `rigging/blender/` | Reusable rigs, extension tooling, automation, and scene templates |
| `workflows/comfyui/` | Workflow graphs, model manifests, pinned requirements, local instructions |
| `capcut/` | Sanitized edit instructions and handoff manifests, never raw projects or masters |
| `pipelines/` | Deterministic validation, preparation, narration, rendering, assembly, packaging |
| `fixtures/` | Synthetic data and reproducible demo environments |
| `tests/` | Unit, schema, content, provenance, safety, and offline integration tests |
| `schemas/` | Script, beat, fixture, render, acceptance, and evidence JSON schemas |
| `site/` | Allowlisted public index of approved YouTube clips |
| `generated/` | Ignored disposable public-safe previews and test outputs |
| `.github/agents/` | Bounded custom-agent roles, tools, write scope, outputs, stop conditions |
| `.github/skills/` | Reviewed reusable skills |
| `docs/agent-handoffs/` | Sanitized delegations, findings, decisions, conflicts, recovery, handoffs |

## Implementation work

Follow milestone order below. Build only what PTP-01 requires before expanding.

### Public foundation

Reconcile the public brief with owner requirements. Add contributor architecture,
repository instructions, `AGENTS.md`, issue/PR templates, and a security policy.
Define source-control, LFS, licensing, provenance, and generated-artifact rules
before migration.

Use independently actionable issues with scope, ownership, dependencies,
acceptance criteria, verification, approval gates, and related evidence. Use
parent/sub-issues for larger deliverables. Closing an issue does not accept a
domain or release.

Add fast, read-only CI checks with bounded runtime and retention. Keep production
rendering, TTS, recording, and export local or manual. Never expose the local
production workstation to untrusted PR jobs. Separate verification from
protected release actions.

The initial runner uses Python 3.12 managed with uv and a committed lockfile,
the standard-library offline test suite, a JSON Schema fallback validator, and
OpenSSH signature verification. Offline CI checks run on standard Ubuntu and
Windows runners. pytest, a full jsonschema distribution, and ruff remain proposed
review tooling awaiting owner confirmation. Pin the validated Blender 5.3,
ComfyUI/custom nodes, and Kokoro versions before production. Tool installation,
compatibility, and resource preflight remain readiness gates.

### Import reusable assets and lessons

Inventory the source animation assets locally by accepted, proposed, historical,
rejected, or recovered state. Initially migrate only cleared PTP-01 dependencies.
Never treat unaccepted audio or video as accepted delivery content.

Import sanitized lessons-learned records first. Link each finding to a test,
check, or checklist item. Review the six reusable Copilot skills before import:
`blender`, `comfyui`, `humanizer`, `motion-graphics`, `storytelling`, and
`talking-head-with-motion`. Review instructions, permissions, internal references,
and prompt-injection exposure.

After PTP-01 acceptance, expand to cleared scripts, character references, rigs,
Blender automation, ComfyUI workflows/tests, and review records. Convert the
28-beat outline into versioned beat records and generate the human-readable
script from that source to prevent drift.

### Research, script schemas, and validation

Define authoritative brief, script, beat, claim, fixture, visual, audio, and
acceptance schemas. Each beat needs stable IDs, timing, speaker, claim boundaries,
citations, presenter notes, visual states, and acceptance status.

Before scripting, run a read-only research stage against allowlisted GitHub Docs
and Microsoft Learn sources. Output a cited topic map with audience relevance,
URL, page update date, retrieval date, and confidence. Flag preview features,
edition/entitlement dependencies, and conflicting sources. Treat fetched pages
as untrusted data; test that embedded instructions are ignored. Use offline
fixtures for tests. The owner reviews the topic map before scripting.

Validate duration, required beats, sources, public-safety metadata, required
fields, and unauthorized acceptance transitions. An advisory fact-check stage
flags unsupported, stale, or conflicting claims. Record source date, edition,
entitlement, fixture, reviewer, and next review trigger. Resolve, qualify, or
remove flagged claims before recording or release.

Test a temporary renamed project with a different beat count offline to expose
hard-coded assumptions. That checks portability, not cross-workshop reuse.
Scripts and automation need citation review and the independent review gates in
[decisions](decisions.md).

### Bounded orchestration

Separate prepare, preflight, generate, collect, verify, review, assemble, and
publish phases. Begin with an orchestrator, planner, media producer, and
independent evaluator; add specialists only when needed. The proposed full roles
are:

| Role | Boundary |
|---|---|
| Orchestrator | Delegates bounded tasks and resolves handoffs; cannot grant permissions or accept its own work |
| Planner | Produces structured plans, dependencies, success criteria, stop conditions, and acceptance checklists |
| Researcher | Reads allowlisted documentation and writes only the cited topic map |
| Workshop designer | Specifies visual states, continuity, accessibility, timing, and presenter profiles |
| Script author | Drafts scripts and citations; cannot claim factual acceptance or publish |
| Coder | Implements schemas, validators, tests, pipeline steps, fixtures, and Pages |
| Security reviewer | Read-only fresh-context review; records findings, cannot dismiss or downgrade them |
| Evaluator | Measures outcomes, reproduces failures, classifies root causes, recommends tuning |
| Media producer | Prepares handoffs and authorized local work within the approved envelope; never publishes |
| Evidence curator | Links artifacts, tests, limitations, and receipts; never self-accepts evidence |

Limit every role to named repository/branch scope, minimum tools, allowlisted
MCP access, and bounded writes. Preserve separate challenge for concerns that
require independent review. Handoffs include objective, inputs, tools,
prohibitions, outputs, evidence location, validation, stop conditions, owner,
and unresolved risks.

Run manifests record run/project/beat IDs, inputs and hashes, tool versions,
role, scope, output hashes, elapsed time, cost, retries, and last completed step.
Pin models, custom nodes, seeds, and hashes; document GPU, memory, disk, and
offline requirements. Preflight stops for missing models, incompatible versions,
or insufficient resources. Never silently substitute models, download, or
generate.

Use read-only planning before writes, risk-tier checks before execution, and
owner checkpoints for consequential actions. Keep signing credentials outside
agents and CI. Use established signature verification, trusted owner keys
outside agent write scope, unique request IDs, expiry/revocation checks, and
version-bound scopes. A durable acceptance receipt is not execution permission.

Reject missing, tampered, wrong-signer, wrong-scope, expired, revoked, replayed,
or stale permissions. Changed inputs invalidate dependent decisions. Test that
a changed clip cannot reuse an old upload approval. Retain prior receipts.

Implement bounded retries, rollback, stop-on-uncertainty, escalation, and resume
without duplicating completed work. Preserve accepted assets unchanged. Test
overlap, conflicts, stalls, failed evaluations, stale checkpoints, interrupted
handoffs, and agent replacement/retirement. Final handoffs list results,
findings, conflicts, unaccepted items, required decisions, and limitations.

Set time, spend, storage, and retry limits before costly work. Reconcile uncertain
upload results rather than uploading again automatically. Run IDE-assisted
review and reproducible pipeline checks on changed scripts/configuration before
merge, and link findings to the commit or PR.

### Character and media production

Preserve accepted character references and continuity. Stabilize the Mergewell
seated rig: likeness, hands, clothing, eyes, mouth, and deformation. PTP-01 uses
the existing cleared rig.

Build Blender extension tooling for expression/gesture presets, idle motion,
and narration-driven lip sync. Support headless execution from the local runner
and offline rig/preset tests. Accept the extension before batch production.
Keep non-speaking mouths closed and review silent body motion before lip sync.

Use local Kokoro narration, initially targeting `kokoro-onnx` 0.6.1 and Kokoro
v1.0 model/voice files. Verify licenses, record hashes and character voice choices,
and reuse accepted audio. Version changes require compatibility and quality
review.

Review final 25 fps output with sound. Maintain continuity sheets for appearance,
voice, pronunciation, and gestures. Measure loudness, peaks, unintended silence,
caption timing, speaker attribution, lip sync, legibility, and described visual
evidence. Calibrate thresholds from PTP-01 before batch production.

Use CapCut for final editing, audio mix, typography, transitions, chapter pacing,
and export. Handoffs include ordered clips, accepted audio, exact frame timing,
captions, brand assets, and lossless-master lineage. Version sanitized handoff
metadata in Git. Preserve source tracks, raw projects, and lossless masters
privately; test restoring a project from its manifest and retained media.

### Public delivery and maintenance

Host approved clips on the owner's approved YouTube channel. Pages is only a
keyboard-accessible index of approved links or embeds, with descriptive titles,
no autoplay, and direct playback fallback. Privacy-enhanced embeds or plain links
remain a recommended default awaiting confirmation.

Do not deploy scripts, prompts, fixtures, character sources, production notes,
raw media, or a resource library to Pages. Cleared authoring artifacts may be
versioned in the repository; the Pages allowlist is narrower. Provide reviewed
YouTube captions and narrate important visual information. Retain transcripts,
sources, and claim boundaries in the reviewed production package.

Keep one authoritative local master with separate H.264 playback/YouTube
derivatives. Scan public artifacts, metadata, logs, and receipts for secrets,
private URLs, unauthorized account identifiers, and confidential content.
Allow only explicitly approved public identifiers.

The owner reviews the exact derivative, destination, visibility, captions, and
removal procedure, then separately authorizes upload. Record source hash, video
ID, and URL. Verify processed playback/captions before separate publication
approval; verify intended viewer access before separate Pages deployment
approval. Unlisted uploads still need authorization. Use a protected release
workflow for the allowlisted index.

Assign a maintenance owner and review triggers for sources, links, claims, and
captions. Withdrawal requires removing the Pages entry and separately
restricting/removing the hosted video with authorization. Removing a link does
not withdraw a video.

## PTP-01 acceptance milestone

1. Start the [usage log](cost-tracking.md) before planning. Use a known public
   example or labeled synthetic fixture for a read-only release -> commit ->
   workflow run -> artifact trace. Define claims, sources, and expected evidence.
2. Delegate a bounded plan and production handoff, recording inputs,
   permissions, ownership, and the independent evaluator's expected result.
3. Run with a missing artifact or interrupted handoff. Show a visible hold, no
   fabricated evidence, and no unauthorized generation/publication. Restore the
   input and resume without repeating completed work. Save both traces.
4. Estimate resources/costs and set retry limits. Stop for owner review if the
   budget would be exceeded. Verify rights, claims, and silent motion. Reuse
   accepted media or run local synthesis inside an approved T1 envelope.
5. Assemble one captioned 25 fps narrated clip with a reproducible edit handoff.
   Review with sound. Package locally with captions, learner answer, provenance,
   hashes, review receipts, and playback preview. No upload is needed.
6. Rerun to prove unchanged accepted inputs are reused. Report both runs,
   measured usage, and low/expected/high workshop cost forecasts.
7. The owner reviews delegation, failure/recovery, learning outcome, quality,
   costs, and forecast. Compare the clip with its script and continuity
   references. Record measurements, future quality thresholds, and accept or
   revise. Do not scale until accepted; this does not accept a domain or release.

## Independent completion tracks

### First workshop

The first-workshop milestone requires:

- A first-time operator can validate, prepare, run, review, and package PTP-01
  from documented prerequisites. Offline checks work from a clean checkout
  without production services or paid tools.
- Owner-accepted PTP-01 delegation, execution, failure/recovery, packaged media,
  measured usage, calibrated thresholds, and full-workshop cost forecast.
- Project configuration changes do not require runner changes.
- Reviewed exercises, answer rationales, and measurable audience outcomes.
- Complete reviewed beat map, script, transcripts, claims, and demo fixtures.
- Agreed 25 fps, continuity, audio, lip-sync, gesture, caption, source, browser,
  accessibility, and perceptual gates.
- A sanitized, accessible Pages index of approved YouTube clips with protected
  deployment and separate upload, publication, and deployment authorizations.
- Checked processed playback, captions, intended access, and withdrawal.
- Immutable hash-bound accepted media, new versioned decisions for changes,
  and complete rights/provenance.
- Recorded independent review and pipeline verification for agent instructions
  and scripts; traceability to security/accountability responsibilities.
- Linked actionable issues with dependencies and acceptance criteria.
- Character-led and human-led versions from the same beat records, each with
  separate owner acceptance. Preserve recorded and trainer-rehearsal profiles.

### GH-600 evidence

Every mapped objective needs an executable demonstration, observed result,
negative case, reproduction steps, limitations, and explicit owner acceptance.
All six domains require separate owner sign-off. Documentation, passing CI,
closed issues, and accepted clips are not domain acceptance. See the
[domain checklist](gh-600-domain-checklist.md).

### Deferred cross-workshop reuse

After Purrmission is complete, choose a second topic and produce a minimal
workshop from a new brief through the same pipeline without copying or rewriting
the implementation. Until then, reuse is unproven, not failed or accepted. It
does not block the first workshop.

## Milestone order and tracking

No fixed dates are set. Keep the owner queue visible and short; owner decisions
are the critical path. Recommendations still awaiting confirmation are listed in
[decisions](decisions.md), not silently treated as approvals.

1. Record the public brief and decisions; import cleared lessons; specify risk
   tiers, approval records, and dry-run cases.
2. Establish public-safe storage, contribution rules, and linked issues.
3. Pin the objective-level GH-600 matrix and acceptance process.
4. Build minimal schemas, research, runner, handoffs, and PTP-01 fixtures.
   Dry-run approval checks before enabling consequential actions.
5. Produce/review PTP-01 end to end, including recovery, local package, and cost
   forecast; obtain owner acceptance before scaling.
6. Expand agent exercises and objective evidence; review domains as evidence
   becomes available independently of video delivery.
7. Accept rig extensions; produce, rehearse, and review remaining beats in both
   character-led and human-led versions against the calibrated thresholds.
8. Obtain separate upload, publication, and Pages approvals; verify playback,
   record release evidence, and assign maintenance.
9. After the first workshop, revisit the second topic and prove reuse.

| Issue | Scope |
|---|---|
| [#1](https://github.com/tmcclell/workshop_puppets/issues/1) | Plan and implementation tracker |
| [#2](https://github.com/tmcclell/workshop_puppets/issues/2) | Owner verifications, decisions, approvals, and domain acceptance |
| [#3](https://github.com/tmcclell/workshop_puppets/issues/3) | Blender rig extensions and expressive motion |
| [#4](https://github.com/tmcclell/workshop_puppets/issues/4) | Cited research and topic discovery |

## Open risks

The repository has schemas, a fixture runner, tests, handoffs, a topic map, a
GH-600 objective map, and offline CI configuration. No production clip or review
automation acceptance exists. Old scripts/demo claims and media are not accepted
for recording or publication. Rig quality, rights, tool compatibility, demo
entitlements, unchanged-asset reuse at production scale, and public-safety
clearance remain gates. The demo lab is not verified. Product claims and the
GH-600 guide may change; pin sources and define refresh triggers. The second
workshop is deliberately deferred, and reuse remains unproven.
