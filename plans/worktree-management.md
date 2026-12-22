# Worktree Management Copilot Workflow

## Purpose

Provide a safe, repeatable interface for listing, creating, opening, completing,
archiving, removing, and pruning local Git worktrees. The interface is
plan-first: inspection never mutates, and every side effect requires `--apply`
or a durable workflow resume after review.

The implementation has two layers:

1. `src/workshop_puppets/worktrees.py` owns validation, Git porcelain parsing,
   command planning, and command execution behind the existing isolated
   launcher.
2. `.github/extensions/worktree-manager/extension.mjs` registers the
   `manage-worktrees` Dynamic Workflow. The workflow uses one bounded subagent,
   journals the dry-run result returned by the extension tool, pauses, and
   resumes only when the operator explicitly requests apply. The launcher
   requires the reviewed plan's SHA-256 before any resumed mutation.

Git remains the source of truth. No second worktree registry is stored in the
repository.

## Workflow contract

The workflow accepts an `operation` and operation-specific fields:

| Operation | Required inputs | Optional inputs |
| --- | --- | --- |
| `list` | none | `worktreesRoot` |
| `create` | `name`, `branch` | `base`, `remote`, `updateBase`, `worktreesRoot` |
| `open` | `worktree` | `worktreesRoot` |
| `complete` | `worktree` | `archiveTag`, `remote`, `worktreesRoot` |
| `archive` | `worktree`, `archiveTag` | `remote`, `pushTag`, `worktreesRoot` |
| `remove` | `worktree`, `archiveTag` | `remote`, `deleteBranch`, explicit safety overrides, `worktreesRoot` |
| `prune` | none | `removeEmptyOrphans`, `worktreesRoot` |

`apply` is false by default. When true, the workflow still pauses after the
dry-run and must be resumed before mutation. The workflow never supplies direct
path arguments to Git: selectors are resolved against `git worktree list`, and
new destinations are single safe names beneath the configured worktree root.

## Repository command contract

Operator commands always run through the source-only launcher:

```text
python -I -S tools/workshop_puppets.py worktree list
python -I -S tools/workshop_puppets.py worktree create NAME --branch BRANCH
python -I -S tools/workshop_puppets.py worktree open WORKTREE
python -I -S tools/workshop_puppets.py worktree complete WORKTREE --archive-tag TAG
python -I -S tools/workshop_puppets.py worktree archive WORKTREE --archive-tag TAG
python -I -S tools/workshop_puppets.py worktree remove WORKTREE --archive-tag TAG
python -I -S tools/workshop_puppets.py worktree prune
```

Mutating operations add `--apply`. `--worktrees-root` overrides the default
sibling `<main-repository-name>.worktrees` directory. A relative override is
resolved from the main repository root.

## Safety model

- Every command emits a JSON plan with exact command argument arrays and
  resolved paths before a mutation. A workflow apply passes the reviewed JSON
  output hash; the launcher recomputes the complete plan and rejects any drift.
- Dry-run is the default and creates no directory, branch, tag, or worktree
  registration.
- Worktree destinations stay beneath the configured root and reject absolute
  paths, `..`, symlinks, repository roots, drive roots, and the current
  worktree.
- Selectors resolve uniquely by branch or registered worktree directory name.
  Unknown and ambiguous selectors fail closed.
- Git and `gh` run without a shell, pager, or terminal prompt.
- Creation never force-overwrites a branch or directory. Updating the base
  pins the exact local or advertised remote commit in the plan and in the
  eventual worktree command. Updating the base fetches only that reviewed
  commit into the remote-tracking ref.
- Completion requires a clean, named branch; a matching pushed PR head; a
  merged PR; no failing or pending checks; and no changes-requested review.
- Archive creates an annotated tag at the merged commit. Existing tags are
  verified by type and target and are never replaced.
- Removal refuses the main repository, current worktree, locked/stale
  registrations, dirty worktrees, unmerged branches, and unarchived state.
  Overrides are separate, explicit booleans; force branch deletion is not
  supported.
- Removal preserves the branch by default. A requested branch deletion uses
  `git branch -d` only after successful worktree removal.
- Prune removes Git metadata only. Orphan cleanup is opt-in and calls `rmdir`
  only for a registered-root child that is empty; it never recursively deletes.
- The workflow never merges a PR, deletes a remote branch, or closes an editor
  process.

## Extension registration

The project extension is source-controlled and discovered from
`.github/extensions/worktree-manager/extension.mjs`. It calls
`defineWorkflow()` and passes the handle to `joinSession({ workflows: [...] })`.
Dynamic Workflows are experimental, so the CLI must have experimental mode and
project extensions enabled and trusted. Registration is session-scoped by the
Copilot runtime even though the extension source is persistent.

The extension prefers `uv run --no-sync python`; restricted operator systems can
set `WORKSHOP_PUPPETS_PYTHON` to the exact Python 3.12 executable. The launcher
still enforces `-I -S` and source-only package loading.

Invoke it as:

```text
copilot workflow run manage-worktrees --args '{"operation":"list"}'
copilot workflow run manage-worktrees \
  --args '{"operation":"create","name":"issue-42","branch":"feature/issue-42","apply":true}'
```

An apply run pauses after its dry-run. Resume the paused run with the run ID
after reviewing the exact command plan. The subagent may execute only the
constructed launcher command and must return the command's JSON result.
The workflow journals the extension handler's actual result rather than trusting
subagent-generated JSON, and it passes the reviewed output's SHA-256 on resume.

## Tests and acceptance

Temporary local repositories cover dry-run immutability, apply, path and
symlink rejection, selector ambiguity, creation collisions, completion gates,
annotated archive tags, safe removal, branch preservation/deletion, stale
registrations, and empty-only orphan cleanup. Existing repository checks remain
unchanged:

```text
uv run --no-sync python -m compileall -q src tests
uv run --no-sync python -m unittest discover -s tests -v
uv run --no-sync python -I -S tools/workshop_puppets.py validate
uv lock --check
```

Acceptance requires the current Windows and Ubuntu CI jobs to pass. This plan
does not approve, publish, merge, upload, deploy, sign, or spend on behalf of the
owner.
