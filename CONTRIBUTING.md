# Contributing

Contributions must remain reviewable, reproducible, and safe for a public
repository. Start with the relevant owner-tracked issue and keep a proposed
change separate from acceptance of an asset, clip, release, or GH-600 domain.

## Scope and approval

Describe the proposed change, dependencies, verification, evidence, and owner
gate in an issue. Small local edits may proceed in a branch; asset acceptance,
spending, publication, account policy, upload, withdrawal, and deployment remain
owner-only decisions.

Do not modify or close a task to imply owner approval. Link sanitized evidence
to the reviewed commit or pull request.

## Local checks

Install Python 3.12 and uv, then run:

```text
uv sync --frozen --no-install-project
```

Run tests with the source path:

```text
uv run --no-sync python -m compileall -q src tests
uv run --no-sync python -m unittest discover -s tests -v
uv run --no-sync python -I -S tools/workshop_puppets.py validate
```

The tests require `ssh-keygen`. Use `tools/workshop_puppets.py` for operator
commands; it isolates Python bytecode from unreviewed ignored caches.

## Public-data boundary

Never commit credentials, private URLs, local path mappings, customer or
personal data, raw prompts/traces, signing keys, raw production projects,
masters, models, or uncleared media. Ignoring a file is not a substitute for
keeping private material outside the checkout.

Sanitize fixtures and retain only the minimum synthetic evidence needed to
reproduce a result. Verify metadata, hashes, captions, and rights. A generated
output is not automatically licensed or cleared.

## Code and media rights

The repository `LICENSE` covers repository code and documentation. It does not
clear third-party or generated scripts, characters, voices, models, music,
fonts, images, or video. Each imported asset needs a record conforming to
`schemas/provenance-record.schema.json` and a separate owner decision. Record
permitted uses and restrictions, not just a general origin claim.

## Pull requests

Use the pull request template. Include:

- the reviewed scope and issue link;
- behavior and rejection-path evidence;
- exact offline commands and results;
- public-safety and provenance review;
- affected owner gates; and
- any unresolved risk or follow-up issue.

CI provides reproducible checks, not acceptance. The owner retains final
merge and consequential-action authority.
