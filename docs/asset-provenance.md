# Asset provenance and public-data rules

The MIT license covers repository code and documentation. It does not transfer
or clear rights for imported characters, scripts, rigs, animation workflows,
voices, models, music, fonts, images, captions, or video.

## Before an asset enters the public checkout

Record the following in a file validated against
`schemas/provenance-record.schema.json`:

1. Stable asset ID, type, origin, import date, and third-party components.
2. Rights basis, evidence location, expiry, permitted uses, and restrictions.
3. Source and output SHA-256 hashes or an explicit null when no output exists.
4. Independent reviewer and separate owner decision.
5. Scope of the clearance: authoring, public repository use, YouTube use, or a
   narrower fixture-only purpose.

Owner authorization to reuse a source repository does not clear third-party
voices, models, fonts, music, likenesses, or generated outputs. Generated media
is not accepted merely because generation succeeded.

## Storage boundary

Raw projects, masters, model weights, source tracks, private approval records,
and raw usage logs stay outside the checkout. A Git ignore rule is only a
last-line guard, not the privacy boundary. Before a push, review file content,
metadata, paths, embedded documents, and archive contents.

Public fixtures must be synthetic and labeled. Public receipts must omit
credentials, private URLs, tenant/account mappings, billing details, and local
path mappings. CI does not sanitize material after disclosure.

## Change control

Never overwrite an accepted asset. A changed hash creates a new version and
invalidates dependent approval, quality, and release decisions. Retain prior
receipts and explicitly compare continuity, claims, captions, rights, and
quality before re-acceptance.
