# Release Notes — v1.0.0 (2026-12-17)

## Headline

37,450 satellite-gravity candidates → 222 credible → 36 sonar-backed review
candidates → 30 pass the radius-aware rule → **15 independently replicated by a
second multibeam survey** → **0 expert-confirmed**.

Ocean-only random audit: 1,500 samples, 264 direct NCEI measurements, **15.9%**
precision (95% CI 12.0–20.8), **~48** directly verifiable candidates in the
1,701-candidate ocean pool.

## What ships in this release

- `data/candidates/review_packet.csv` — 36-row packet with a uniform schema,
  `status`, `mgds_flag`, `independent`, and MGDS measurements.
- `data/candidates/review_packet_manifest.json` — SHA-256 for every input.
- `data/candidates/audit_ocean_1500.csv/.json` — ocean-only audit.
- `data/candidates/mgds_measurements.csv/.json` — 22 MGDS re-measurements
  (15 confirmed, 3 conflict, 4 no data).
- `data/candidates/raw_queue_v2.csv` — deduplicated, coverage-aware raw queue.
- `server/` — pipeline, audit, re-scoring, queue, MGDS, R2R navigation code.
- `docs/RESEARCH_LOG.md` — accepted and rejected experiments, including the
  negative results.
- `docs/TRANSIT_PROPOSAL.md`, `docs/OUTREACH.md` — ship/USV ask and drafts.

## Verification

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -v
PYTHONPATH=src .venv/bin/python -m server.build_review_packet
```

The packet rebuilds from the tracked inputs and prints the manifest hashes.

## Known limits

- No expert-confirmed discovery; expert review is the next step.
- Three pass candidates carry an MGDS conflict and are flagged.
- Four pass candidates have no MGDS data; eight have no MGDS file within 20 km.
- The ocean pool has direct NCEI coverage for only 17.6% of candidates.
- JAMSTEC raw MBES remains blocked; 99 targeted rows lack R2R navigation.
- No DOI yet. Cite this repository and `CITATION.cff` until one is minted.

## Data and licence

Code: MIT. Derived data: CC BY 4.0. Upstream sources keep their own terms; see
`DATA_LICENSE.md`.
