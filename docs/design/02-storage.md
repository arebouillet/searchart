# 02 · Storage

Storage keeps the searchable snapshot in one SQLite file. Benchmark numbers are in the
[appendix](appendix.md#storage).

## What

One SQLite file, `searchart.db`, holds the whole searchable snapshot: the documents, a full-text index
on three text fields (FTS5, whose matches BM25 ranks), one embedding per document, and what produced the snapshot. The pipeline
writes it one 15-minute batch at a time; the API opens it read-only.

## Why

- **One file, no server.** A tester downloads one asset (1.0 GiB compressed, 3.2 GiB on disk for
  12 to 28 December) and calls `/search`. Python's standard library reads it.
- **SQLite covers the contract natively:** idempotent upsert on `url_norm`, BM25 with one weight
  per field (FTS5), filters, joins, and one transaction per batch.
- **No ANN index at this size.** At 1M docs an exact scan in numpy takes 30 ms, with a recall of
  0.994 on int8 vectors; the HNSW indexes we tried were faster but missed 7 to 15 % of the true top
  50, and need a second file or a rebuild.
- Compared with Tantivy, LanceDB, DuckDB, sqlite-vec and usearch on the same 1M docs ([appendix](appendix.md#options-compared-at-1m-docs-m-2-bm25-fields-each-search-returns-50-candidates)).

## Key

`url_norm`. One row per article: every copy of a story is kept, `cluster_id` groups them.

## Data model

| Table | Columns | Keys and indexes |
|---|---|---|
| `docs` | `id` (rowid), `url_norm`, `url`, `domain`, `outlet_name`, `title`, `description`, `names`, `persons`, `organizations`, `locations`, `published_at`, `published_at_source`, `first_seen_at`, `cluster_id` | `url_norm` unique; `cluster_id` |
| `docs_fts` | FTS5 on `title`, `description`, `names`, words reduced to their stem, content read from `docs` | filled by a trigger on insert into `docs` |
| `clusters` | `cluster_id`, `size` | primary key `cluster_id` |
| `vectors` | `id` (= `docs.id`), `v`: int8 × dim | primary key `id` |
| `snapshot_meta` | `key`, `value`: date range, source, embedding model, version, dim, int8 scale, schema version | primary key `key` |
| `batches` | `slot`, `docs`: the gold slots loaded, and how many documents each added | primary key `slot` |

`domain` serves the rule of one article per site (Ranking). Times are ISO 8601 text in UTC, and
lists of names one text joined by `; `. `persons`, `organizations` and `locations` are stored but
not indexed.

## Write path: `load_batch(rows)`

One transaction per 15-minute batch of gold rows:

1. **Insert new `docs`**, `ON CONFLICT(url_norm) DO NOTHING`: loading a batch twice changes
   nothing. Never `INSERT OR REPLACE`, which would change the `id` that `vectors` points to.
2. **Insert their `vectors`.** The title and description of each row are embedded with the model
   set in `searchart.toml`, then turned from float32 into int8 with one scale: 127 divided by the
   largest value of the first batch, kept in `snapshot_meta`. Later values beyond it are clipped.
3. **Upsert `clusters`** with `size = max(size, new size)`. When a story gets new copies, only
   this one row changes: `docs` and the FTS index are not rewritten.
4. **Mark the batch in `batches` and commit.** The batch is searchable at once: nothing to
   retrain, merge or optimize. A second run loads only the batches not marked yet.

Measured on 12 to 28 December: 1,592 batches, 1,515,078 documents in about 5 minutes, embeddings
included. The file is 3.2 GiB: `docs` 1.5 GiB, `vectors` 848 MiB (512 dimensions), the full-text index 349 MiB,
the rest in `clusters` and the indexes. A full rebuild replays every batch with `load_batch`.

## Read path: what Storage gives Retrieval

| Call | Where it runs | p50 / p95 at 1M, 200 candidates |
|---|---|---|
| `bm25(query, k)`: top k, field weights set by Retrieval | SQLite FTS5 | 20 / 57 ms |
| `knn(vector, k)`: exact cosine top k | numpy over the vectors loaded at startup | 31 / 34 ms |
| `fetch(ids)`, fusion, boosts, one article per story | SQLite and the app | 1 / 1 ms |
| Whole search, top 5, without the reranker | | 52 / 89 ms |

Each search returns 200 candidates, so that 5 distinct stories remain after keeping one
article per story. These are benchmark numbers; on the final snapshot a search takes about 100 ms,
and 300 ms with the [reranker](04-ranking.md#steps).

## Packaging

- **Release assets:** `searchart.db.zst` (1.0 GiB), `gold.tar.zst` (617 MiB: the gold
  Parquet files and the dedup state) and `SHA256SUMS`.
- **`make snapshot`:** merges the full-text index segments, copies the file without free pages
  (`VACUUM INTO`), compresses both assets with zstd level 9 and writes the checksums (25 s).
- **`make build-from-snapshot`:** fetches the assets through the GitHub API, checks the checksums,
  then unpacks them with Python's standard library. A file that fails its checksum is deleted.
- **At API start:** the API refuses to run if `snapshot_meta` names another embedding model than
  its own, then loads the vectors into RAM as float32: 2.9 GiB and about 15 s. A
  search over them takes 30 ms; numpy has no fast product on int8 or float16 (550 ms measured).

## Left out of the MVP

- **An ANN index.** It becomes worth it past about 3M docs or a 20 ms target: usearch HNSW,
  measured in the [appendix](appendix.md#vector-precision-and-index-recall50-counted-with-ties-1m-docs-m).
- **Article bodies.** GDELT gives none.
- **Date and source filters.** The API takes only `q` and `limit`.
- **Concurrent writers, and an API that picks up new batches while running.** The API serves a
  fixed snapshot.
