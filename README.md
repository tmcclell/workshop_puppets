# Workshop Puppets

A source-controlled authoring pipeline for animated, narrated workshops about
agentic development.

The first workshop, **Purrmission to Proceed**, is an approximately 60-minute
SDLC, security, and governance story for developers, leaders, and people in
developer-adjacent roles. It will have both character-led and human-led versions.
Viewers will not need accounts, paid tools, or a local setup.

## Status and next milestone

Phase 0 is versioned, and the repository now has a validated offline PTP-01
fixture pipeline. It covers project and beat schemas, cited-topic checks,
hash-bound OpenSSH owner approvals, replay/stale-input rejection, bounded
handoffs, checkpoints, a controlled failure, resume, captions, and a sanitized
cost report.

The fixture is **not a production clip**. No Blender, ComfyUI, Kokoro, lip-sync,
rights, audio, continuity, or owner review evidence exists yet. The next
acceptance milestone remains one complete, owner-reviewed PTP-01 production clip
and an unchanged-input rerun before the other 27 beats begin.

## Project and operator documents

- [Project plan](docs/project-plan.md): scope, milestones, architecture, and
  acceptance criteria.
- [Worktree management plan](plans/worktree-management.md): safe local
  worktree lifecycle and the experimental Copilot workflow contract.
- [Operator guide](docs/operator-guide.md): offline validation, approval,
  failure, resume, worktree, evidence, and cost commands.
- [Architecture](docs/architecture.md): trust boundaries, stages, checkpoints,
  and production handoff limits.
- [Decisions](docs/decisions.md): account boundaries, risk tiers, review,
  approvals, and recommendations awaiting confirmation.
- [GH-600 objective map](projects/purrmission-to-proceed/gh-600-evidence.json):
  guide revision, 19 mapped objective areas, planned evidence, and not-started
  acceptance state.
- [GH-600 checklist](docs/gh-600-domain-checklist.md): evidence contract and
  owner-only domain acceptance.
- [Cost tracking](docs/cost-tracking.md): PTP-01 measurement and workshop
  forecast.
- [Asset provenance](docs/asset-provenance.md): licensing, permitted uses,
  third-party review, and public-data rules.

## Offline checks

Use Python 3.12 and uv. Run offline validation and tests directly from source:

```text
uv sync --frozen --no-install-project
uv run --no-sync python -m compileall -q src tests
uv run --no-sync python -m unittest discover -s tests -v
uv run --no-sync python -I -S tools/workshop_puppets.py validate
```

The plan command is read-only:

```text
uv run --no-sync python -I -S tools/workshop_puppets.py plan
```

The local worktree command is also plan-first. A mutation runs only when the
operator repeats the reviewed command with `--apply`:

```text
uv run --no-sync python -I -S tools/workshop_puppets.py worktree list
uv run --no-sync python -I -S tools/workshop_puppets.py worktree create issue-42 --branch feature/issue-42
```

With experimental extensions enabled, `.github/extensions/worktree-manager/`
registers the `manage-worktrees` Dynamic Workflow. It runs the same launcher,
pauses after a dry-run, and requires a resumable apply step. See the
[operator guide](docs/operator-guide.md) for completion, archive, removal, and
recovery commands.

`run` and `resume` require the fixed owner profile configuration outside the
checkout, a valid short-lived owner-signed T1 approval, its dynamic revocation
list, the pinned public trust store, and `ssh-keygen`. See the
[operator guide](docs/operator-guide.md).

Track implementation in [#1](https://github.com/tmcclell/workshop_puppets/issues/1)
and owner-only decisions in
[#2](https://github.com/tmcclell/workshop_puppets/issues/2). The public
repository stays here; organization and enterprise configuration exercises
belong in a separate isolated demo environment.

Approved videos will be hosted only after separate upload and publication
decisions. GitHub Pages, if separately approved and deployed, will provide an
accessible approved-video index rather than production sources or raw media.
