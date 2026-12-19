# searchart design

A news search engine: a free-text query returns 5 news articles (title, url, source, date), ranked.
The exercise leaves open how news is collected, how a query is understood and how results are
ranked. It asks to go deep where it matters for the role, here data engineering, and to say what was
left out. The depth goes into the offline data pipeline.

| Block | File | Status |
|---|---|---|
| Sourcing | [01-sourcing.md](01-sourcing.md) | Decided |
| Storage | [02-storage.md](02-storage.md) | Decided |
| Retrieval | [03-retrieval.md](03-retrieval.md) | Decided; embedding model to measure |
| Ranking | [04-ranking.md](04-ranking.md) | Decided; boost weights to set on the evaluation set |
| Appendix | [appendix.md](appendix.md) | Details and measurements, for readers who want to dig further |

Statuses used in every file:
- **Decided** means the author decided it.
- **Proposed** means a suggestion still to validate.
- **Work in progress** means not defined yet.

## What the engine does (Decided)

One endpoint, `GET /search?q=<free text>`, returns the 5 most relevant news articles of the
snapshot. Each result carries its title, url, source (the publisher's domain or name) and
publication date.

```json
{
  "query": "Strait of Hormuz ship attacks",
  "results": [
    {"title": "...", "url": "https://...", "source": "stripes.com", "published_at": "2026-12-18T09:49:00Z"}
  ]
}
```

- **Decided:** exactly these 4 fields per result, served with FastAPI, p95 ≤ 150 ms server side.
  More fields (story size, a snippet) may come later.
- **Proposed:** an empty query is rejected (422); a query with few matches returns fewer than 5
  results.

## Constraints (Decided)

- **One-shot snapshot of one week of English news.** No continuous ingestion, but the snapshot is
  built by replaying the source's own 15-minute batches, the way a production pipeline would
  consume them. The README states the date range and what production would change: depth of
  history, freshness, volume.
- **No LLM at query time.** An LLM may run offline to enrich documents, behind a cost cap, a
  content-addressed cache and a dry-run mode.
- **Local and embedded.** The processed snapshot ships as a GitHub Release asset (each file under
  2 GiB, with its checksum). A reviewer goes from clone to a first `/search` call with a few `make`
  commands. The snapshot can also be rebuilt from the source.
- **Raw data is kept.** Processing and indexing can be rerun without downloading again.

## The four blocks

```mermaid
flowchart LR
    subgraph offline["Offline: build the snapshot"]
        SRC["GDELT<br/>Article List + GKG"] --> SO["<b>Sourcing</b><br/>fetch, keep raw, parse,<br/>clean, join, dedup, enrich"]
        SO -->|"document upserts,<br/>15-min batches"| ST[("<b>Storage</b><br/>documents, BM25 index,<br/>vector index")]
    end
    subgraph online["Online: /search"]
        Q["free-text query"] --> RE["<b>Retrieval</b><br/>BM25 + vector candidates,<br/>fusion"]
        RE --> RA["<b>Ranking</b><br/>relevance, recency, story size,<br/>diversity, collapse duplicates"]
        RA --> OUT["top 5"]
    end
    ST --> RE
```

| Block | Responsibility | Input | Output |
|---|---|---|---|
| Sourcing | Acquire the GDELT files and keep them raw. Parse, clean, join the two datasets, deduplicate, enrich | GDELT servers | Document upserts, batch by batch |
| Storage | Persist documents, the BM25 (keyword) index and the vectors, batch by batch | Document upserts | The snapshot: file(s) plus checksum |
| Retrieval | Turn a query into a scored candidate set | Query and snapshot | Candidates with their BM25 and vector scores |
| Ranking | Order the candidates, collapse duplicates, keep 5 | Candidates | 5 results |

**Decided: where the earlier pipeline stages live.** Processing, dedup and enrichment run offline,
so they belong to Sourcing, which hands Storage clean documents. Collapsing duplicates at query
time belongs to Ranking.

### Contract between Sourcing and Storage

Sourcing writes **one Parquet file of upserts per batch** (its gold layer, Decided), keyed by the
normalized URL. An upsert inserts a document, or updates it when its key already exists. Storage
loads these files. The raw batches (bronze) are always kept. The document schema is in
[01-sourcing.md § 4](01-sourcing.md#4-what-storage-receives). Each document arrives complete,
with its GKG names. A later batch only updates the size of a story when it gets new copies.

## Cross-cutting

- **Evaluation.** Every choice is backed by a measurement. The test searches are written before
  looking at the data, and each result is judged without knowing which option produced it. The
  choice of the source is the first example: see
  [01-sourcing.md § 1](01-sourcing.md#1-two-datasets-compared-gdelt-chosen).
- **Configuration.** The date window, the embedding model and the prompt versions live in one config
  file. The snapshot records them.
- **Observability.** Every run writes a report: files, rows kept and dropped by reason, join rate,
  dedup rate.
