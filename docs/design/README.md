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

Everything in these pages is decided. The search settings and the reranker were chosen on an
evaluation set of 42 queries, then checked on 15 new ones ([eval](../../eval/README.md)).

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
- **Cross-encoder (reranker):** a small model that reads a query and one article together and scores
  how well the article answers it. Precise but slow, so it only re-reads the first candidates.
- **ANN index (HNSW):** a structure that finds close vectors fast, but approximately.
- **Recall:** the share of the true best results that a search finds.
- **p95:** the time under which 95 % of the queries answer.

## What the engine does

One endpoint, `GET /search?q=<free text>`, returns the 5 most relevant articles of the snapshot;
`&limit=` asks for 1 to 50.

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
- Served with FastAPI. Latency is measured and reported, not a target: about 0.3 s a search on a
  laptop, 0.2 s of it re-ranking ([Ranking](04-ranking.md#steps)).

## Constraints

- **English news from 2026-12-12 00:00 to 2026-12-28 14:00 UTC,** taken once and replayed as GDELT's
  15-minute batches, the way a production pipeline would consume them. The repo README states the
  range and what production would change: depth of history, freshness, volume.
- **No LLM at query time.** The MVP has no LLM step at all; the reranker is a 22M-parameter
  cross-encoder. An offline one (a one-sentence topic per story) is left out; if added, it runs behind a cost cap, a content-addressed cache and a dry-run,
  and its prompt version goes into the snapshot.
- **Local and embedded.** The snapshot ships as GitHub Release assets under 2 GiB each, with their
  checksums: the search database, and gold for exploring. A tester goes from clone to a first
  `/search` call with a few `make` commands, or rebuilds the snapshot from GDELT. `make explore`
  opens gold and the database in DuckDB's web interface, through the views of `explore.sql`.

## The four blocks

The [architecture diagram](../../README.md#how-it-works) and what each data layer holds are in the
repo README.

| Block | Does | Hands over |
|---|---|---|
| Sourcing | Download GDELT, keep the raw files, clean, join, group copies into stories | One Parquet file per 15-minute batch, keyed by `url_norm`: schema in [Sourcing § 4](01-sourcing.md#4-what-storage-receives) |
| Storage | Embed, then keep documents, the full-text index and the vectors, batch by batch | The snapshot: one SQLite file plus its checksum |
| Retrieval | Search the words (BM25) and the meaning (vectors) | 50 candidates: 10 from BM25, 40 from the vectors |
| Ranking | Score each candidate with the cross-encoder, add freshness and story size, keep one per story and per site | 5 results |

## Cross-cutting

- **Evaluation.** The main choices are backed by a measurement: the dataset
  ([Sourcing § 1](01-sourcing.md#1-two-datasets-compared-gdelt-chosen)), the storage engine
  ([appendix](appendix.md#storage)) and the search ([eval](../../eval/README.md)). Results are judged
  without knowing which option produced them.
- **Configuration.** The date window, the embedding model and every search setting live in one
  config file, `searchart.toml`; the snapshot records the window and the model.
- **Observability.** Every run writes a report: files, rows kept and dropped by reason, join rate,
  share of copies.

## What the evaluation decided

Measured on 42 queries judged by type ([eval](../../eval/README.md)): precision at 5 went from 0.82
(the V0) to 0.89, on the snapshot of 12 to 21 December. On the final snapshot it is 0.88 on the same
queries, and 0.86 on 14 new ones never used for tuning.
1. **Listing pages out, in silver:** tag, author and archive pages ranked high on people and
   companies; dropping them took those queries from 0.78 to 0.85.
2. **Abstention:** gibberish gets no result ([Retrieval § 1](03-retrieval.md#1-two-searches-one-list)).
3. **A reranker over both searches:** 0.83 to 0.89 ([Ranking](04-ranking.md#steps)).
4. **The V0 weights stay:** other values move the score by 0.03 at most, the size of the noise.

## Improvements, after the V0

- **First, a small frozen gold for regression tests,** the base for improving the engine further. CI
  runs the unit tests only, and `make eval` needs the full 3.5 GB database. A few thousand articles
  (those already judged, plus random ones as noise), published with the Release, would let CI load
  them with the real code and models, run the evaluation on every pull request and fail when a score
  drops. Finding an article among a few thousand is easier than among 1.5 million, so it would catch
  regressions, not replace `make eval`.
- **Measure freshness:** precision at 5 only says whether a result is about the right event, not
  whether a newer article was missed. A separate score, the median age of the relevant results in
  the top 5 against that of all the relevant articles already judged for the query, would tell if
  the freshness bonus does its job. It needs no new judgment.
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
- **Outlet authority:** the articles a news search engine puts first (BBC, Reuters, Al Jazeera)
  reach our top 10 for 1 query in 30 (`reference@10`): the engine knows nothing of the outlet. A
  score per outlet, built in the pipeline, would weigh them.
- **A stronger reranker or encoder:** `bge-reranker-base` gains a few points on paraphrases for
  650 ms a search; a transformer encoder (`bge-small-en-v1.5`) needs 2 hours of CPU per build.
