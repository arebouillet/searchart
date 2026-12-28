# searchart: rules for coding agents

A news search engine built as a take-home exercise. The statement is in `ENONCE.md`, kept local and
git-ignored. The README is the overview; `docs/` has one page per block
(how it works, choices, what could be better). Keep them in step with the code.
The depth goes into the offline data pipeline: sourcing → processing → dedup → enrichment → indexing.
The online part (`/search`) stays simple, and its quality is measured.

## Data distribution

- Data never goes into Git: no raw dumps, databases or embedding files in the repo.
- The processed snapshot is published as a GitHub Release asset with its checksum, each file under 2 GiB.
- The snapshot records what produced it: date range, source, embedding model and version, and the
  prompt version of any LLM enrichment. The API refuses to start when its query embedding model
  differs from the snapshot's.

## Two ways to get the data

- **`make build-from-snapshot`** (1.7 GB): downloads the snapshot already built, published as a
  GitHub Release, and unpacks it into `data/`. This is the way to test the engine: the ingestion
  was already run, nobody needs to run it again.
- **`make build-from-gdelt`** (6.9 GB for the snapshot's dates, then about 12 minutes of processing): downloads the
  raw GDELT files and runs the whole pipeline (fetch, process, load) on the dates of
  `searchart.toml`. Only to see the pipeline run, or to build other dates.
- Each one first deletes what the other wrote in `data/`. Both must keep working.
- When someone asks to set up, run or test the project, use `make build-from-snapshot`. Use
  `make build-from-gdelt` only when they ask to rebuild from GDELT or to change the dates.
- Shipping a prebuilt week is a choice made to ease testing, not how a production pipeline would
  run; the README says what production would change.

## Setup

- Every step runs through the Makefile; `make` alone lists the commands.
- The README takes a tester from clone to a first `/search` call in a handful of commands.

## Scope

- One-shot snapshot of English news, 12 to 28 December 2026, no continuous ingestion. The README states the
  date range and what a production version would change (depth of history, freshness, volume).
- No LLM at query time. An LLM may run offline during enrichment, behind a cost cap checked before
  any call, a content-addressed cache and a dry-run mode that estimates the cost without spending.
