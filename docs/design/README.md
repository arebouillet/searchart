# searchart design

A news search engine: a free-text query returns 5 news articles (title, url, source, date). The
depth goes into the offline data pipeline: collecting, cleaning, grouping copies and indexing.

| Block | Page |
|---|---|
| Sourcing | [01-sourcing.md](01-sourcing.md) |
| Storage | [02-storage.md](02-storage.md) |
| Retrieval | [03-retrieval.md](03-retrieval.md) |
| Ranking | [04-ranking.md](04-ranking.md) |
| Measurements and details | [appendix.md](appendix.md) |

Everything in these pages is decided, except the [open points](#open-points), to close while
building the V0.

## Glossary

- **Batch, slot:** 15 minutes of GDELT files, the unit of processing.
- **bronze, silver, gold:** the raw files; the cleaned and joined articles; the articles grouped
  into stories, ready for Storage.
- **`url_norm`:** the normalized article URL, the key of every document.
- **Story:** the copies of the same dispatch republished by several sites. They share a
  `cluster_id`; no copy is deleted.
- **Full-text index (FTS):** like the index of a book: for each word, reduced to its stem, the
  documents that contain it. It finds the documents that match the words of a query. SQLite's is
  FTS5.
- **BM25:** the formula that ranks those matches: the rare words of a query weigh more, a repeated
  word counts with a ceiling, and a word in a short field weighs more than in a long one. FTS5
  finds, BM25 ranks.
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

- 4 fields per result: `title`, `url`, `source` (the outlet name, else its domain) and
  `published_at`. More may come later.
- Served with FastAPI. Latency is measured and reported, not a target: the measured search takes
  under 0.1 s ([Storage](02-storage.md#read-path-what-storage-gives-retrieval)).

## Constraints

- **One week of English news, 2026-12-12 to 2026-12-18 UTC,** taken once and replayed as GDELT's
  15-minute batches, the way a production pipeline would consume them. The repo README states the
  range and what production would change: depth of history, freshness, volume.
- **No LLM at query time.** The MVP has no LLM step at all. An offline one (a one-sentence topic per
  story) is left out; if added, it runs behind a cost cap, a content-addressed cache and a dry-run,
  and its prompt version goes into the snapshot.
- **Local and embedded.** The snapshot ships as GitHub Release assets under 2 GiB each, with their
  checksums: the search database, and gold for exploring. A reviewer goes from clone to a first `/search` call with a few `make` commands, or
  rebuilds the snapshot from GDELT. `make explore` opens every table in DuckDB's web interface,
  through the views of `explore.sql`.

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
| Sourcing | Download GDELT, keep the raw files, clean, join, group copies into stories | One Parquet file per 15-minute batch, keyed by `url_norm`: schema in [Sourcing § 4](01-sourcing.md#4-what-storage-receives) |
| Storage | Embed, then keep documents, the full-text index and the vectors, batch by batch | The snapshot: one SQLite file plus its checksum |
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

## Open points

To close while building the V0, each with a measurement where it applies:
1. **Embedding model:** measure 2 or 3 small local models ([Retrieval § 3](03-retrieval.md#3-embedding-model)).
2. **Candidates per search:** 100 to 200 ([Retrieval § 1](03-retrieval.md#1-two-searches-one-list)).
3. **The query:** used as typed, stopwords removed for BM25 ([Retrieval § 4](03-retrieval.md#4-the-query)).
4. **Evaluation set:** about 50 searches, judged blind, scored by kind of query
   ([Retrieval § 5](03-retrieval.md#5-evaluation)).
5. **Boosts:** freshness weighs strongly; the formula, its weights and how far to trust a `seen`
   date ([Ranking](04-ranking.md)).
6. **Edge queries:** an empty query rejected (422); a query with few matches returns fewer than 5
   results.

## Improvements, after the V0

- **Live ingestion:** run `ingest_slot` from a 15-minute DAG, retrying a missing GKG file for up to
  an hour.
- **Same story, other headline:** group near-duplicate titles and descriptions too, confirmed by
  shared GKG names. The V0 groups identical cleaned titles only.
- **Site boilerplate:** empty the descriptions that a site repeats on many pages.
- **Networks of sites:** count a story's size by parent site (`iheart.com`, not each station's
  subdomain), so that one radio network's 600 copies do not inflate the story-size boost.
- **Code version:** record a hash of `silver.py` and `gold.py` in `state.db` and in a `code_version`
  column, and rebuild silver and gold by themselves when it changes. A hash of the code, not the git
  commit: a squash merge changes the commit, not the code.
- **Listing pages:** a URL seen on 3 days or more (20 846 in the week) is mostly an author, home or
  listing page, not an article: flag it and leave it out of search.
