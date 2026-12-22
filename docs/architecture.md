# Pipeline architecture

The initial implementation is an offline, data-driven PTP-01 fixture pipeline.
It validates the public contracts and failure/recovery behavior without
pretending to render, narrate, upload, publish, or accept a production clip.

## Components

| Component | Responsibility | Explicit exclusion |
|---|---|---|
| Versioned project and beat records | Scope, audiences, claims, timing, input hashes, and acceptance state | It cannot grant owner approval |
| Topic map | Cited, allowlisted source metadata and audience relevance | It does not prove current live policy or script acceptance |
| Local Python runner | Validation, stage orchestration, durable checkpoints, retries, evidence package, and usage summary | It does not invoke production tools or external accounts |
| OpenSSH approval verifier | Bind action, pipeline version, scope, hashes, signer, expiry, revocation, and replay state | It does not hold private keys or create owner authority |
| Custom agent profiles and handoffs | Minimum role tool lists, bounded outputs, stop conditions, and independent evaluation | Prompt boundaries do not authorize work |
| Offline GitHub Actions checks | Validate schemas, fixture behavior, safety, and cross-platform reproducibility | CI does not render media or accept results |

Approval-bearing CLI commands use
`python -I -S tools/workshop_puppets.py`. The launcher rejects other interpreter
modes, selects the reviewed `workshop_puppets` modules through a source-only
import hook, and uses a fresh per-process bytecode directory. Ignored
`__pycache__`, native-extension, script-directory shadow, or installed-package
files cannot replace the signed `.py` sources. The launcher and executed root
are bound together in approval inputs. `python -m workshop_puppets` and
`--root` are deliberately rejected.

## Data flow

```text
project + beat + cited topic map + synthetic fixture
        |
        v
read-only validation and plan
        |
        +-- invalid, stale, unsafe, or unsupported --> explicit stop
        |
        v
version-bound signed T1 envelope
        |
        v
validate -> prepare -> trace -> package -> verify -> report
             ^                 |
             |                missing evidence / injected failure
             +---- unchanged-input resume ----+
        |
        v
fixture-evidence package + manifest + usage summary
        |
        +-- owner media, cost, quality, and release decisions remain pending
```

All stage inputs resolve inside the repository and are checked against stored
SHA-256 values. Public project records are scanned for common credential
patterns and machine-local paths. Unknown path traversal, symlinks, duplicate
JSON keys, and mismatched source IDs stop the operation.

## Approval and resume boundary

An owner signs the canonical `schema_version` and `approval` payload with an
Ed25519 SSH key. The verifier checks:

1. the pinned absolute OpenSSH binary, trusted signer, and signature;
2. action, pipeline version, repository, project, beat, T1 tier, and write scope;
3. exact project, beat, fixture, pipeline-code, schema, and approved-output
   hashes;
4. issue and expiry times, request revocation, and signer status; and
5. approval replay against the same run, state, and audit namespace.

The receipt is state, not a new permission. Resume accepts the original receipt
only for the same run ID. A changed project, beat, topic map, fixture, approval
envelope, or output boundary requires a new run and decision. Receipt creation
uses an exclusive file create so concurrent callers cannot both consume one
request. The approval also binds the state namespace and resolved state and
revocation-path fingerprints, the audit-root fingerprint, and the pinned
trust-store file hash from the fixed profile configuration outside the
repository. The CLI does not accept a replacement trust store, state root,
revocation list, or audit root.

## Checkpoint behavior

Each run writes stage outputs to owner state and receipt/checkpoint journals to
a separate audit root. A stage event records status, attempt, start and finish
times, duration, output hash, and explicit error. Resume skips only completed
stages whose inputs and complete output closures remain unchanged and retries
the failed stage within the signed attempt limit. The closure includes
auxiliary files such as captions and usage ledgers. The append-oriented
consumption journal prevents deleting a receipt file from resetting replay.
The checkpoint journal binds every durable manifest hash; changed history,
retry limits, stage order, output indexes, or files stop resume rather than
being repaired silently. An OS-held per-run lease, with in-process mutual
exclusion, prevents concurrent resumes and is released by process exit so a
stale file cannot strand recovery.

The controlled PTP-01 failure occurs at the trace stage. It leaves a visible
hold and preserves completed validation and preparation. Resume restores the
same synthetic evidence and produces a fixture-evidence package; it does not
repeat those two completed stages or fabricate a missing artifact.

A separately signed reuse action points to a completed run and binds every
reused evidence/caption output hash. The runner creates a new run directory,
records reused stage events, and executes a fresh report rather than silently
rewriting or overwriting the source run.

The initial run holds the same per-run lease from manifest creation through
finalization, so resume cannot race a newly visible run.

## Cost and acceptance

The runner records sanitized elapsed-stage usage with unknown cash prices as
`null`, never as zero. Forecasting remains pending until an accepted production
clip provides measured recurring usage and finished minutes. Setup, pilot,
reuse, and recurring work remain separate. Explicitly estimated records are
reported separately and never become the measured production rate.

The package manifest sets `clip_path` and `clip_sha256` to null and states that
the output is fixture evidence only. Passing checks do not satisfy PTP-01
acceptance, GH-600 domain acceptance, production quality, rights, or release.

## Future production boundary

Blender, ComfyUI, local Kokoro, CapCut, model weights, masters, and private
approval records are outside the runner's currently permitted action set.
Production adapters must be added as separately validated, local-only stages
with owner-signed envelopes, pinned versions, resource preflight, and immutable
asset hashes. Upload, publication, Pages deployment, withdrawal, and policy
exercises remain separate and are not implemented by this pipeline.
