# 02 · Storage

Storage keeps the searchable snapshot in one SQLite file. Benchmark numbers are in the
[appendix](appendix.md#storage).

## What

One SQLite file, `searchart.db`, holds the whole searchable snapshot: the documents, a BM25 index
on three text fields, one embedding per document, and what produced the snapshot. The pipeline
writes it one 15-minute batch at a time; the API opens it read-only.

## Why

- **One file, no server.** A reviewer downloads one asset (678 MiB compressed, 1.45 GiB on disk at
  1M docs) and calls `/search`. Python's standard library reads it.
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
| `docs` | `id` (rowid), `url_norm`, `url`, `domain`, `outlet_name`, `title`, `description`, `names`, `persons`, `organizations`, `locations`, `published_at`, `first_seen_at`, `cluster_id` | `url_norm` unique; `cluster_id` |
| `docs_fts` | FTS5 on `title`, `description`, `names`, words reduced to their stem, content read from `docs` | filled by a trigger on insert into `docs` |
| `clusters` | `cluster_id`, `size` | primary key `cluster_id` |
| `vectors` | `id` (= `docs.id`), `v`: int8 × dim | primary key `id` |
| `snapshot_meta` | `key`, `value`: date range, source, embedding model, version, dim, int8 scale, schema version | primary key `key` |

`domain` comes from `url` at load time, for the rule of one article per site (Ranking).
`persons`, `organizations` and `locations` are stored but not indexed.

## Write path: `load_batch(rows)`

One transaction per 15-minute batch of gold rows:

1. **Insert new `docs`**, `ON CONFLICT(url_norm) DO NOTHING`: loading a batch twice changes
   nothing. Never `INSERT OR REPLACE`, which would change the `id` that `vectors` points to.
2. **Insert their `vectors`.** Gold gives a float32 embedding; it is turned into int8 with one
   scale, fixed from a sample before the first batch and kept in `snapshot_meta`. Values beyond the
   scale are clipped.
3. **Upsert `clusters`** with `size = max(size, new size)`. When a story gets new copies, only
   this one row changes: `docs` and the FTS index are not rewritten.
4. **Commit.** The batch is searchable at once: nothing to retrain, merge or optimize.

A real batch is about 1,400 rows and loads in about 0.6 s, so a week of 672 batches takes about
7 minutes, embeddings excluded (estimate from 0.42 s measured for 1,000 rows). A full rebuild
replays every batch with `load_batch`.

## Read path: what Storage gives Retrieval

| Call | Where it runs | p50 / p95 at 1M, 200 candidates |
|---|---|---|
| `bm25(query, k)`: top k, field weights set by Retrieval | SQLite FTS5 | 20 / 57 ms |
| `knn(vector, k)`: exact cosine top k | numpy over the vectors loaded at startup | 31 / 34 ms |
| `fetch(ids)`, fusion, boosts, one article per story | SQLite and the app | 1 / 1 ms |
| Whole search, top 5 | | 52 / 89 ms |

Each search returns 100 to 200 candidates, so that 5 distinct stories remain after keeping one
article per story.

## Packaging

- **Release assets:** `searchart.db.zst` (678 MiB at 1M) and `SHA256SUMS`.
- **`make snapshot`:** makes the file self-contained, compresses it (zstd) and writes the
  checksum.
- **`make download`:** fetches the asset, checks the checksum, and decompresses it with Python's
  standard library.
- **At API start:** the API refuses to run if `snapshot_meta` names another embedding model than
  its own, then loads the vectors into RAM (1.6 s, 1.5 GB).

## Decisions

Statuses are defined in the [README](README.md).

| # | Decision | Status |
|---|---|---|
| ST1 | Documents and BM25 in one SQLite file: FTS5, three weighted fields | Decided |
| ST2 | Vector search is an exact numpy scan, with no ANN index | Decided |
| ST3 | Vectors stored as int8: recall 0.994 | Decided |
| ST4 | Every copy indexed, one article per story at query time | Decided (Sourcing S9) |
| ST5 | Latency target: p95 ≤ 150 ms server side, top 5, 1M docs | Decided |
| ST6 | Documents arrive complete; only the cluster size changes later | Decided (Sourcing S8) |
| ST7 | BM25, filters and row fetch in SQLite; fusion and collapse in the app | Decided |

## Left out of the MVP

- **An ANN index.** It becomes worth it past about 3M docs or a 20 ms target: usearch HNSW,
  measured in the [appendix](appendix.md#vector-precision-and-index-recall50-counted-with-ties-1m-docs-m).
- **Article bodies.** GDELT gives none.
- **Date and source filters.** The API takes only `q`.
- **Concurrent writers, and an API that picks up new batches while running.** The API serves a
  fixed snapshot.
