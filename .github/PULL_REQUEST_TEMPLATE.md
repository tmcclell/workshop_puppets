## Scope

Link the issue and identify the exact project, beat, paths, and excluded work.

## Implementation

Describe the behavior change and why the existing pattern or schema was used.

## Verification

- [ ] `uv lock --check --offline`
- [ ] `uv run --no-sync python -m compileall -q src tests`
- [ ] `uv run --no-sync python -m unittest discover -s tests -v`
- [ ] `uv run --no-sync python -I -S tools/workshop_puppets.py validate`

Link sanitized output for any new failure/recovery, permission, or provenance
case. State tests that were not run and why.

## Public safety and rights

- [ ] No credentials, local paths, private URLs, customer data, raw traces, models, or masters.
- [ ] New media or source dependencies have hash-bound provenance and permitted-use review.
- [ ] Changed inputs invalidate dependent approvals and checkpoints.

## Owner boundary

Name affected owner gates. This pull request does not upload, publish, deploy,
spend, accept an asset, accept PTP-01, or accept a GH-600 domain unless the owner
records that separate decision.
