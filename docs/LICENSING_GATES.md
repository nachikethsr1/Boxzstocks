# Licensing Gates (V1.8)

Every record carries its provider's licensing state, and the pipeline
enforces gates **before** any fetch/write. Evidence and verbatim terms for
real-world providers live in `datasets/dataset_a/licensing/`; this document
defines the runtime semantics in `historical_data/provenance.py`
(`LicensingGate`).

## Statuses (the only recognised states)

`EXPLICITLY_ALLOWED` · `EXPLICITLY_PROHIBITED` ·
`REQUIRES_WRITTEN_PERMISSION` · `UNCLEAR` · `NOT_DOCUMENTED`

Silence is never permission. API access is not data rights. Personal use is
not AI-training permission. Internal research is not redistribution.

## Gate rules

| Purpose | Allowed when |
|---|---|
| `training` | status is `EXPLICITLY_ALLOWED`, **or** a recorded approval covers `training` |
| `ingest_replay` / `replay` / `research` / `display` | not `not_configured`, not `EXPLICITLY_PROHIBITED` (unless approval), else allowed — with `UNCLEAR`/`NOT_DOCUMENTED`/`REQUIRES_WRITTEN_PERMISSION` recorded as **unverified rights**: ingest for replay/research only, training gate stays closed |

`not_configured` providers (the licensed-provider capability record) are
denied for every purpose: no agreement, no credentials, no fetch path.

Every evaluation is persisted (`gate_decisions`: provider, purpose,
allowed, status, reason, run, timestamp) and surfaced in the dashboard's
Providers & Licensing page.

## Approvals

```python
provenance.record_approval(provider_id, scope="training",
                           approved_by="...", note="...")
```

Scopes: `training`, or any ingest purpose / `ingest`. Approvals are the
human/legal act that opens a closed gate; they are row-level auditable and
never inferred from marketing pages.

## Current provider posture (evidence in `datasets/dataset_a/`)

- `dataset_b_synthetic` — `EXPLICITLY_ALLOWED` (project-held synthetic);
  training gate open.
- `licensed_provider` — `REQUIRES_WRITTEN_PERMISSION` + `not_configured`;
  all gates closed. This is the correct state until a real agreement exists.
- `user_csv` — `NOT_DOCUMENTED` (V1.5 stance preserved): user asserts
  rights to their file; ingest allowed for replay, training denied without
  a recorded approval.
- V1.5 `synthetic_generator` / `fictional_feed` — `EXPLICITLY_ALLOWED`
  (project-authored); capability records only in V1.8 (no adapter fetch).

## Dataset separation under the gate

Provenance stores `dataset_classification` per record (A/B/C/mock/
user_supplied/…). Classifications are never rewritten by mapping or
adjustment: synthetic stays synthetic, metadata stays metadata, and no
code path promotes research (A) into data. Committing restricted provider
data to git is prohibited by policy regardless of gate state — only
metadata/schemas/docs/hashes may be committed for licensed sources.
