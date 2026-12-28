[← README](../README.md) · **Setup** · [Sourcing](01-sourcing.md) · [Storage](02-storage.md) · [Retrieval](03-retrieval.md) · [Ranking](04-ranking.md) · [Evaluation](05-evaluation.md) · [Appendix](appendix.md)

# Setup, data and exploration

From a fresh clone to a search, then to the data behind it.

## 1. Requirements

- [uv](https://docs.astral.sh/uv/); it installs Python 3.14 and the dependencies.
- 1.7 GB to download and 10 GB of free disk.
- RAM: 3 GB for the vectors, up to 6 GB in all while the API starts. Tight on an 8 GB machine.
- Only for `make explore`: the [DuckDB](https://duckdb.org/) CLI (`brew install duckdb`).

## 2. Get the data

There are two ways, and both write the same thing into `data/`. Each one first deletes what the other
wrote, so you can switch from one to the other.

| | `make build-from-snapshot` | `make build-from-gdelt` |
|---|---|---|
| For | testing the engine: **start here** | seeing the pipeline run, or other dates |
| What it does | downloads the data already built, checks its checksums, unpacks it | downloads the raw GDELT files and runs the whole pipeline |
| Dates | 2026-12-12 00:00 to 2026-12-28 14:00 UTC | `[window]` in `searchart.toml` |
| Cost | 1.7 GB to download | 6.9 GB to download for these dates, then about 12 minutes of processing |

## 3. Search

```sh
make serve
```

It loads the vectors (about 15 s; the first start also downloads the models), then answers on
`http://127.0.0.1:8000`:

```sh
curl 'http://127.0.0.1:8000/search?q=netflix+world+cup'
```

| Parameter | Meaning |
|---|---|
| `q` | the free-text query; empty or missing: 422 |
| `limit` | how many results, 1 to 50, 5 by default |

Each result has a `title`, a `url`, a `source` (the outlet's name, else its site) and a
`published_at`. Gibberish gets an empty list. The OpenAPI page is on `/docs`.

Without the API: `uv run searchart search "netflix world cup" --limit 10`.

Every setting of the search is in `searchart.toml`. For example, removing its `[rerank]` section
turns the cross-encoder off: faster (about 100 ms instead of 300), less precise.

## 4. Check it

```sh
make test   # unit tests: no data, no model, about a second
make eval   # search quality on 57 queries: needs the data
```

CI runs the tests and the type checks on every pull request. What `make eval` prints is explained in
[Evaluation](05-evaluation.md).

## 5. Explore the data

```sh
make explore                                  # DuckDB's web interface, in the browser
duckdb -init explore.sql data/explore.duckdb  # or a SQL shell
```

```sql
SHOW TABLES;                      -- gold, then the tables of searchart.db
DESCRIBE gold;
SELECT title, outlet_name, cluster_size FROM gold ORDER BY cluster_size DESC LIMIT 5;

SELECT * FROM snapshot_meta;      -- what built the database: dates, source, model
SELECT c.size, d.title FROM clusters c JOIN docs d ON d.url_norm = c.cluster_id
ORDER BY c.size DESC LIMIT 5;     -- the biggest stories, by their first copy
```

The columns of `gold` are in [Sourcing](01-sourcing.md#the-gold-schema), the tables of `searchart.db`
in [Storage](02-storage.md#the-tables). DuckDB cannot read the full-text index `docs_fts`; `sqlite3`
can:

```sh
sqlite3 data/searchart.db "SELECT title FROM docs_fts WHERE docs_fts MATCH 'jensen huang' ORDER BY rank LIMIT 5"
```

## 6. Rebuild with other dates

1. Set the dates in `searchart.toml` (`[window]`, UTC, in slots of 15 minutes).
2. Run `make build-from-gdelt`.

It runs three steps, which also run on their own with `uv run searchart <step>`: `fetch` (bronze),
`process` (silver, then gold) and `load` (`searchart.db`). `data/bronze/` is kept between rebuilds:
GDELT files never change, so only the missing dates are downloaded.

**To add dates without starting over,** move the end of `[window]` and run the three steps by hand:
only the new slots are fetched, processed and loaded.

The evaluation queries are about the news of 12 to 28 December 2026: on other dates, `make eval` means
nothing.

## 7. Publish a new snapshot (maintainers)

After `make build-from-gdelt`, `make snapshot` writes `searchart.db.zst`, `gold.tar.zst` and
`SHA256SUMS` into `data/snapshot/`. Publish them, then set `tag` in `searchart.toml`:

```sh
gh release create <tag> data/snapshot/*
```
