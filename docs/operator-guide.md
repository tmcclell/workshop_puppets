# PTP-01 operator guide

This guide runs the offline PTP-01 fixture. It does not render or accept a clip.
Keep private keys, raw production logs, models, and masters outside the
checkout.

## Prerequisites

- Python 3.12 and uv.
- `ssh-keygen` for approval verification and dry-run signing tests.
- A checkout with `uv.lock`.
- For a real run, an owner-controlled Ed25519 signing key, trusted public key,
  revocation list, and append-oriented audit directory outside agent and CI
  access.

Run operator commands through `tools/workshop_puppets.py` with
`python -I -S`. The launcher rejects non-isolated interpreters, reads the
reviewed `workshop_puppets` package through a source-only import hook, and uses
a fresh per-process bytecode directory. It derives the repository root from
the executed checkout, so `--root` is not accepted. Do not replace it with
`python -m` for approval-bearing commands.

## Local worktree lifecycle

The worktree helper uses Git's registered worktree list as its registry. The
default linked-worktree root is the sibling directory named
`<main-repository-name>.worktrees`; `--worktrees-root` can set a different
operator-controlled root. Relative overrides resolve from the main repository,
and repository roots, filesystem roots, symlink paths, and paths outside that
root are rejected.

Inspection and planning are read-only:

```text
uv run --no-sync python -I -S tools/workshop_puppets.py worktree list
uv run --no-sync python -I -S tools/workshop_puppets.py worktree create issue-42 --branch feature/issue-42
uv run --no-sync python -I -S tools/workshop_puppets.py worktree complete issue-42 --archive-tag archive/issue-42
```

Review the JSON `commands` array, then repeat a mutation with `--apply`.
Creation refuses an existing destination or branch. It uses the local `main`
branch unless `--update-base` explicitly fetches `origin/main` into its
remote-tracking ref:

```text
uv run --no-sync python -I -S tools/workshop_puppets.py worktree create issue-42 --branch feature/issue-42 --update-base --apply
uv run --no-sync python -I -S tools/workshop_puppets.py worktree open issue-42 --apply
```

`complete` is always read-only. It uses `gh` to require a matching pushed PR
head, a merged PR, no pending/failing checks, and no changes-requested review.
After completion, archive the verified merged commit:

```text
uv run --no-sync python -I -S tools/workshop_puppets.py worktree archive issue-42 --archive-tag archive/issue-42
uv run --no-sync python -I -S tools/workshop_puppets.py worktree archive issue-42 --archive-tag archive/issue-42 --apply
```

Archive creates an annotated tag and never replaces an existing tag. Add
`--push-tag` only when the reviewed command should publish that tag. Removal
preserves the branch by default and requires the verified archive tag:

```text
uv run --no-sync python -I -S tools/workshop_puppets.py worktree remove issue-42 --archive-tag archive/issue-42
uv run --no-sync python -I -S tools/workshop_puppets.py worktree remove issue-42 --archive-tag archive/issue-42 --apply
```

The command refuses the main/current worktree and dirty, locked, stale,
unmerged, or unarchived state. Dirty, unmerged, and unarchived conditions have
separate `--allow-dirty`, `--allow-unmerged`, and `--allow-unarchived`
overrides; do not combine them without owner review. `--delete-branch` uses
`git branch -d` only after successful worktree removal and never force-deletes.

If a removed worktree leaves an orphan directory, close the process using it
and inspect it manually. Prune first; then optionally remove only empty direct
children of the configured worktree root:

```text
uv run --no-sync python -I -S tools/workshop_puppets.py worktree prune
uv run --no-sync python -I -S tools/workshop_puppets.py worktree prune --remove-empty-orphans --apply
```

Non-empty directories, files, and symlinks are never recursively deleted.

With experimental extensions enabled and the project extension trusted, Copilot
registers `manage-worktrees`:

```text
copilot --experimental workflow run manage-worktrees --args '{"operation":"list"}'
```

The workflow invokes one bounded subagent and the same isolated launcher. An
operation with `"apply": true` still pauses after its journaled plan; resume
that paused run only after reviewing the commands and resolved paths. The
workflow journals the extension handler's actual launcher result, not the
subagent's echoed text. It hashes that exact JSON plan and sends the digest on
resume; the launcher recomputes the complete plan and rejects a changed target,
remote commit, orphan list, PR state, check result, or command.

Creation plans pin the exact local or advertised remote base commit. A base that
advances during approval is a new plan and requires another review. The
extension uses `uv` or a Python 3.12 executable on `PATH`. On a restricted
operator system, `WORKSHOP_PUPPETS_PYTHON` may name the exact executable.

Create the fixed owner-controlled configuration outside the checkout. Windows
uses `%USERPROFILE%\AppData\Roaming\workshop-puppets\operator.json`; other
systems use `$HOME/.config/workshop-puppets/operator.json`.

```json
{
  "schema_version": "1.0",
  "state_namespace": "owner-local-workstation",
  "state_root": "state",
  "revocations_path": "revocations.json",
  "trust_store_path": "trust-store.json",
  "audit_root": "audit",
  "openssh_path": "C:\\Windows\\System32\\OpenSSH\\ssh-keygen.exe"
}
```

Create `revocations.json` beside that configuration with an initially empty
request list:

```json
{
  "request_ids": []
}
```

Create `trust-store.json` with the schema shown below. The command line has no
state, revocation, audit, or trust-store override. The fixed owner config
resolves all four paths outside the repository, and the signed approval binds
their resolved fingerprints plus the trust-store file hash. Keep this directory
owner-controlled and outside agent write scope. The runner can append receipts
there, but repository agents must not be able to replace the trust store,
revocation file, OpenSSH binary, or audit journals.

## 1. Validate the repository

```text
uv sync --frozen --no-install-project
uv run --no-sync python -I -S tools/workshop_puppets.py validate
uv run --no-sync python -m unittest discover -s tests -v
```

Validation checks every active project/beat, input hash, cited claim, GH-600
objective map, and agent handoff. The read-only plan command reports the exact
action version, scope, and hashes:

```text
uv run --no-sync python -I -S tools/workshop_puppets.py plan
```

## 2. Create an approval envelope

Print a short-lived, unsigned template:

```text
uv run --no-sync python -I -S tools/workshop_puppets.py approval-template --signer-id OWNER_SIGNER_ID --expires-minutes 60
```

Persist the output in private or ignored operator storage. The owner reviews the
project, beat, pipeline version, action, T1 write scope, and input hashes. The
owner-only CLI helper canonicalizes that exact object and signs it with
OpenSSH Ed25519 outside the agent's environment:

```text
uv run --no-sync python -I -S tools/workshop_puppets.py sign-approval UNSIGNED_TEMPLATE --private-key PATH_OUTSIDE_REPOSITORY --output APPROVAL_ENVELOPE
```

The signing helper rejects a private key inside the repository. Place this
trust-store document at the configured `trust_store_path`; it contains only
the public key:

```json
{
  "schema_version": "1.0",
  "owner": "OWNER_SIGNER_ID",
  "signers": [
    {
      "id": "OWNER_SIGNER_ID",
      "public_key_openssh": "ssh-ed25519 BASE64_PUBLIC_KEY owner",
      "status": "active"
    }
  ]
}
```

Optional revocations use:

```json
{
  "request_ids": []
}
```

Never treat this receipt as authority for another action, version, or run.

## 3. Demonstrate failure and recovery

Run with one controlled trace failure:

```text
uv run --no-sync python -I -S tools/workshop_puppets.py run --approval APPROVAL_ENVELOPE --simulate-failure trace
```

The command exits nonzero at the failed trace stage. The run manifest records
the missing stage as an injected failure and preserves successful `validate` and
`prepare` outputs. Take the printed `run_id`, then resume with the same approval
and unchanged inputs:

```text
uv run --no-sync python -I -S tools/workshop_puppets.py resume --run-id RUN_ID --approval APPROVAL_ENVELOPE
```

Resume rejects a changed input, approval envelope, project, beat, expired or
revoked permission, or unrelated run. It reuses completed stage outputs and
retries only the failed stage, subject to the signed attempt limit.

## 4. Prove unchanged-input reuse

After a completed run, create a separate `reuse-fixture` approval bound to that
run's output hashes:

```text
uv run --no-sync python -I -S tools/workshop_puppets.py approval-template --signer-id OWNER_SIGNER_ID --expires-minutes 60 --reuse-from SOURCE_RUN_ID
```

Sign the reviewed reuse template with the owner-only helper, then run:

```text
uv run --no-sync python -I -S tools/workshop_puppets.py run --approval REUSE_APPROVAL_ENVELOPE --reuse-from SOURCE_RUN_ID
```

The new run copies verified `validate`, `prepare`, `trace`, `package`, and
`verify` outputs by hash while executing a fresh report. A changed source
output, project input, pipeline code file, or schema invalidates the reuse.

To inspect a permission without consuming it:

```text
uv run --no-sync python -I -S tools/workshop_puppets.py check-approval --approval APPROVAL_ENVELOPE
```

## 5. Inspect evidence

The completed run state contains:

- `manifest.json` with input hashes and stage events;
- `outputs/validation.json`;
- `outputs/prepared-plan.json`;
- `outputs/release-trace.json`;
- `outputs/fixture-package/captions.vtt`;
- `outputs/package.json`;
- `outputs/verification.json`;
- `outputs/summary.json`; and
- `outputs/usage.jsonl`.

`outputs/package.json` sets `clip_path` and `clip_sha256` to null and labels the
output `fixture-evidence-only`. It is not a narrated 25 fps clip.

The separately configured audit root contains the per-request receipts,
`consumption-journal.jsonl`, and `checkpoint-journal.jsonl`. Resume checks all
three rather than treating the mutable run directory as authoritative.

The owner configuration must keep state and audit paths disjoint; a nested
audit directory, or trust/revocation file inside either mutable tree, is
rejected.

Summarize a sanitized usage ledger:

```text
uv run --no-sync python -I -S tools/workshop_puppets.py cost-summary USAGE_LEDGER --finished-minutes 0 --remaining-minutes 60
```

An unknown charge remains unknown and does not become zero. A forecast remains
pending until there is an accepted, measured production clip.

## Owner checkpoint

Before producing or scaling media, the owner records:

- the accepted brief and PTP-01 script/topic map;
- cleared character, voice, model, and output rights;
- validated tool versions and local resource limits;
- quality and accessibility thresholds;
- the cost baseline and low/expected/high forecast; and
- a separate production and review decision.

No command here uploads, publishes, deploys, spends, accepts an asset, accepts
PTP-01, or accepts a GH-600 domain.
