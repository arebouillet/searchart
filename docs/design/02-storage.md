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
- **No vector index at this size.** At 1M docs an exact scan in numpy takes 30 ms with full
  recall; the HNSW indexes we tried were faster but missed 7 to 15 % of the true top 50, and need a
  second file or a rebuild.
- Compared with Tantivy, LanceDB, DuckDB, sqlite-vec and usearch on the same 1M docs (appendix).

## Key

`url_norm`. One row per article: every copy of a story is kept, `cluster_id` groups them.

## Data model

| Table | Columns | Keys and indexes |
|---|---|---|
| `docs` | `id` (rowid), `url_norm`, `url`, `domain`, `outlet_name`, `title`, `description`, `names`, `persons`, `organizations`, `locations`, `published_at`, `first_seen_at`, `cluster_id`, `content_hash` | `url_norm` unique; `cluster_id`; `published_at`; `(domain, published_at)` |
| `docs_fts` | FTS5 on `title`, `description`, `names`, Porter stemmer, content read from `docs` | kept in step by triggers on insert, delete and update of those three columns |
| `clusters` | `cluster_id`, `size` | primary key `cluster_id` |
| `vectors` | `id` (= `docs.id`), `v`: int8 × dim | primary key `id` |
| `snapshot_meta` | `key`, `value`: date range, source, embedding model, version, dim, int8 scale, schema version | primary key `key` |

`domain` comes from `url` at load time, for the source filter. `persons`, `organizations` and
`locations` are stored but not indexed.

## Write path: `load_batch(rows)`

One transaction per 15-minute batch of gold rows:

1. **Upsert `docs` on `url_norm`.** A row whose `content_hash` has not changed is skipped, so the
   FTS index and the vectors stay untouched. Loading a batch twice changes nothing.
2. **Upsert `vectors`** for new or changed rows. Embeddings are computed before, from title and
   description.
3. **Upsert `clusters`** with `size = max(size, new size)`. When a story gets new copies, only
   this one row changes: `docs` and the FTS index are not rewritten.
4. **Commit.** The batch is searchable at once: nothing to retrain, merge or optimize.

Measured at 1M docs: a 1,000-row batch (docs, vectors, clusters) loads in 0.42 s. A week is 672
batches, so about 7 minutes of storage writes, embeddings excluded (estimate). A full rebuild
replays every batch, or bulk-loads and builds the FTS index once (14 s at 1M).

## Read path: what Storage gives Retrieval

| Call | Where it runs | p50 / p95 at 1M |
|---|---|---|
| `bm25(query, k, since, domain)`: top k, field weights set by Retrieval | SQLite FTS5 | 19 / 56 ms, 30 / 77 ms with a date filter |
| `knn(vector, k, since, domain)`: exact cosine top k | numpy over the vectors loaded at startup (1.6 s) | 29 / 32 ms; domain filter 0.4 ms |
| `fetch(ids)`: rows with their cluster size | SQLite | below 1 ms |
| Fusion, boosts, one article per `cluster_id` | the app (Retrieval, Ranking) | below 1 ms |
| Whole hybrid top 5 | | 50 / 86 ms; 60 / 109 ms with a date filter |

Each search returns 100 to 200 candidates, so that 5 distinct stories remain after the collapse.

## Packaging

- **Release assets:** `searchart.db.zst` (678 MiB at 1M) and `SHA256SUMS`.
- **`make snapshot`:** switches the file to a single-file journal, compresses it (zstd level 10,
  12 s) and writes the checksum.
- **`make download`:** fetches the asset, checks the checksum, and decompresses with Python 3.14's
  `compression.zstd` (1.4 s).
- **At API start:** the API refuses to run if `snapshot_meta` names another embedding model than
  its own, then loads the vectors into RAM (1.6 s, 1.5 GB).

## Decisions

Statuses are defined in the [README](README.md).

| # | Decision | Status |
|---|---|---|
| ST1 | Documents and BM25 in one SQLite file: FTS5, three weighted fields | Decided |
| ST2 | Vector search is an exact numpy scan, with no ANN index | Decided |
| ST3 | Vectors stored as int8: recall 0.994 | Decided |
| ST4 | Every copy indexed, one article per story at query time | Decided |
| ST5 | Latency target: p95 ≤ 150 ms server side, top 5, 1M docs | Decided |
| ST6 | Documents arrive complete; only the cluster size changes later | Decided (Sourcing S8) |
| ST7 | BM25, filters and row fetch in SQLite; fusion and collapse in the app | Decided |

## Left out of the MVP

- **An ANN index.** It becomes worth it past about 3M docs or a 20 ms target: usearch HNSW,
  measured in the appendix.
- **Article bodies.** GDELT gives none.
- **Concurrent writers, and an API that picks up new batches while running.** The API serves a
  fixed snapshot.
