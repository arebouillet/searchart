# searchart design

A news search engine: a free-text query returns 5 news articles (title, url, source, date). The
depth goes into the offline data pipeline: collecting, cleaning, grouping copies and indexing.

| Block | Page | Status |
|---|---|---|
| Sourcing | [01-sourcing.md](01-sourcing.md) | Decided |
| Storage | [02-storage.md](02-storage.md) | Decided |
| Retrieval | [03-retrieval.md](03-retrieval.md) | Decided; candidate count, query handling and evaluation set proposed |
| Ranking | [04-ranking.md](04-ranking.md) | Decided; boost weights to set on the evaluation set |
| Appendix | [appendix.md](appendix.md) | Measurements and details, for readers who want to dig further |

Statuses used in every page: **Decided** (the author decided it), **Proposed** (a suggestion still
to validate), **Work in progress** (not defined yet).

## Glossary

- **Batch, slot:** 15 minutes of GDELT files, the unit of processing.
- **bronze, silver, gold:** the raw files; the cleaned and joined articles; the articles grouped
  into stories, ready for Storage.
- **`url_norm`:** the normalized article URL, the key of every document.
- **Story:** the copies of the same dispatch republished by several sites. They share a
  `cluster_id`; no copy is deleted.
- **BM25:** keyword search ranking, where the rare words of a query weigh more.
- **Embedding:** a vector that represents the meaning of a text; texts on the same topic are close.
- **ANN index (HNSW):** a structure that finds close vectors fast, but approximately.
- **Recall:** the share of the true best results that a search finds.
- **p95:** the time under which 95 % of the queries answer.

## What the engine does

One endpoint, `GET /search?q=<free text>`, returns the 5 most relevant articles of the snapshot.

```json
{
  "query": "Micron earnings",
  "results": [
    {"title": "...", "url": "https://...", "source": "CNBC", "published_at": "2026-12-18T11:14:04Z"}
  ]
}
```

| # | Decision | Status |
|---|---|---|
| A1 | 4 fields per result: `title`, `url`, `source` (the outlet name, else its domain), `published_at`. More may come later | Decided |
| A2 | Served with FastAPI | Decided |
| A3 | p95 ≤ 150 ms server side ([Storage](02-storage.md), ST5) | Decided |
| A4 | An empty query is rejected (422); a query with few matches returns fewer than 5 results | Proposed |

## Constraints (Decided)

- **One week of English news, 2026-12-12 to 2026-12-18 UTC,** taken once and replayed as GDELT's
  15-minute batches, the way a production pipeline would consume them. The repo README states the
  range and what production would change: depth of history, freshness, volume.
- **No LLM at query time.** The MVP has no LLM step at all. An offline one (a one-sentence topic per
  story) is left out; if added, it runs behind a cost cap, a content-addressed cache and a dry-run,
  and its prompt version goes into the snapshot.
- **Local and embedded.** The snapshot ships as a GitHub Release asset under 2 GiB, with its
  checksum. A reviewer goes from clone to a first `/search` call with a few `make` commands, or
  rebuilds the snapshot from GDELT.

## The four blocks

```mermaid
flowchart LR
    subgraph offline["Offline: build the snapshot"]
        SRC["GDELT<br/>Article List + GKG"] --> SO["<b>Sourcing</b><br/>download, keep raw, clean,<br/>join, group copies, embed"]
        SO -->|"one Parquet file<br/>per 15-min batch"| ST[("<b>Storage</b><br/>documents, BM25 index,<br/>vectors")]
    end
    subgraph online["Online: /search"]
        Q["free-text query"] --> RE["<b>Retrieval</b><br/>BM25 + vector candidates,<br/>fusion"]
        RE --> RA["<b>Ranking</b><br/>relevance, recency, story size,<br/>one per story and per site"]
        RA --> OUT["top 5"]
    end
    ST --> RE
```

| Block | Does | Hands over |
|---|---|---|
| Sourcing | Download GDELT, keep the raw files, clean, join, group copies into stories, embed | One Parquet file per 15-minute batch, keyed by `url_norm`: schema in [Sourcing § 4](01-sourcing.md#4-what-storage-receives) |
| Storage | Keep documents, the BM25 index and the vectors, batch by batch | The snapshot: one SQLite file plus its checksum |
| Retrieval | Turn a query into scored candidates | 100 to 200 candidates |
| Ranking | Order the candidates, keep one per story and per site | 5 results |

## Cross-cutting

- **Evaluation.** Every choice is backed by a measurement. The test searches are written before
  looking at the data, and each result is judged without knowing which option produced it. The
  first example is the choice of the dataset
  ([Sourcing § 1](01-sourcing.md#1-two-datasets-compared-gdelt-chosen)).
- **Configuration.** The date window and the embedding model live in one config file; the snapshot
  records them.
- **Observability.** Every run writes a report: files, rows kept and dropped by reason, join rate,
  share of copies.
