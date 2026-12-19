# searchart: rules for coding agents

A news search engine built as a take-home exercise. The statement is in `ENONCE.md`, kept local and
git-ignored. The design is in `docs/design/`.
The depth goes into the offline data pipeline: sourcing → processing → dedup → enrichment → indexing.
The online part (`/search`) stays simple, and its quality is measured.

## Data distribution

- Data never goes into Git: no raw dumps, databases or embedding files in the repo.
- The processed snapshot is published as a GitHub Release asset with its checksum, each file under 2 GiB.
- The snapshot records what produced it: date range, source, embedding model and version, and the
  prompt version of any LLM enrichment. The API refuses to start when its query embedding model
  differs from the snapshot's.

## Setup

- Every step runs through the Makefile.
- The README takes a reviewer from clone to a first `/search` call in a handful of commands.
- Two paths must work: download the published snapshot (fast), or rebuild it from the source with
  the pipeline (slow).

## Scope

- One-shot snapshot of one week of English news, no continuous ingestion. The README states the
  date range and what a production version would change (depth of history, freshness, volume).
- No LLM at query time. An LLM may run offline during enrichment, behind a cost cap checked before
  any call, a content-addressed cache and a dry-run mode that estimates the cost without spending.
