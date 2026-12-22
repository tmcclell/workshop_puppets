# Repository instructions

## Purpose and boundaries

- Implement the public-safe workshop tooling and sanitized fixtures in this
  repository. Keep production masters, raw agent traces, signing keys, private
  account details, models, and uncleared media outside the checkout.
- Do not present a fixture package, passing test, or issue closure as media,
  release, GH-600 domain, or owner acceptance.
- Unknown or consequential actions default to owner review. Agents do not
  approve their own work, grant permissions, publish, deploy, upload, spend, or
  sign owner receipts.

## Development

- Use Python 3.12. The committed `uv.lock` currently has no third-party
  runtime dependencies; offline JSON Schema validation and OpenSSH signature
  verification are implemented in the standard library and system tools.
- From the repository root, run
  `uv run --no-sync python -m unittest discover -s tests -v` and
  `uv run --no-sync python -I -S tools/workshop_puppets.py validate`. Use the
  launcher for operator commands so a fresh isolated Python cache is used.
- Keep JSON records versioned and schema-validated. Add a focused test for every
  behavior change, including rejection paths for unsafe or stale inputs.
- Keep runner stage order and approval hashes data-driven. Do not hard-code a
  second workshop's ID, beat count, or production service into the runner.

## Public content

- Before adding data, remove credentials, private URLs, local paths, personal
  or customer data, raw traces, model weights, and unreviewed rights metadata.
- Every imported media or script dependency needs a provenance record, permitted
  uses, source/output hashes, restrictions, reviewer, and owner decision.
- Preserve accepted artifacts by creating new versions. Never overwrite an
  accepted input to make a checkpoint resume.
