# 02 · Storage

> **Work in progress.** Options are being benchmarked. The decision and the full section will be
> added once they are measured and decided.

Storage persists the documents that Sourcing emits and keeps a BM25 index and a vector index up to
date as batches arrive. It is what ships to reviewers as the snapshot.

## Requirements

| # | Requirement | Where it comes from |
|---|---|---|
| R1 | Order-independent, idempotent upserts keyed by `url_norm` | [Sourcing contract](01-sourcing.md#7-output-contract-to-storage) |
| R2 | A document's names can arrive before or after the document, and the BM25 index must reflect them | [Sourcing § 4.4](01-sourcing.md#44-join-article-list--gkg) |
| R3 | `cluster_size` is updated when a story grows | [Sourcing § 4.5](01-sourcing.md#45-dedup) |
| R4 | BM25 over three fields (title, description, names), with separate weights | Source spike |
| R5 | Vector top-k, with filters on date and domain | [Retrieval](03-retrieval.md) |
| R6 | Duplicates collapsed by `cluster_id` at query time, in the store or in the application | [Ranking](04-ranking.md) |
| R7 | Room for ≈ 1 M documents | ≈ 960 k English articles a week before dedup |
| R8 | Shipped as files under 2 GiB each, with checksums, and no server to run if possible | [Constraints](README.md#constraints-decided) |
| R9 | Wheels for Python ≥ 3.14 on macOS arm64 and Linux | `pyproject.toml` |

## Measured so far (benchmark in progress)

- **Six options are under test:** SQLite FTS5 + sqlite-vec (float32 and int8), SQLite FTS5 +
  usearch, Tantivy + usearch + SQLite, DuckDB FTS + VSS, LanceDB.
- **At 30 k documents, all of them** handle idempotent upserts, size updates and replayed batches.
- **DuckDB is likely out.** Its vector index is rewritten in full at every checkpoint: the file
  grows from 96 MiB to 1.2 GiB after 21 batches at 30 k documents, and its persistence is still
  marked experimental.
- **float32 vectors in SQLite do not fit.** sqlite-vec with float32 vectors at 1 M documents makes
  a 2.1 GiB file, over the asset limit.
- **hnswlib is out:** no wheel published since 2023.

## Work in progress

- Choice of the BM25 engine and of the vector index.
- Vector precision.
- Snapshot format and loading.
- Write and read paths.
- Latency and build time at 1 M documents.
