# searchart

A news search engine over one week of English news from GDELT, 2026-12-12 to 2026-12-18 UTC.
`GET /search?q=` returns the 5 most relevant articles. The design is in [docs/design](docs/design/README.md).

> [!IMPORTANT]
> **To test the engine, you do not need to run the ingestion.** The week is already downloaded
> from GDELT, processed and published as a GitHub Release. `make setup` downloads it (0.9 GB) and
> checks it: the data is ready to explore and search.
>
> To see the pipeline run, you can still rebuild it, for instance on other dates: see
> [Rebuild from GDELT](#rebuild-from-gdelt).

## Setup

Requires [uv](https://docs.astral.sh/uv/) and Python 3.14.

```sh
make           # lists the commands
make setup     # dependencies, then the week already built: searchart.db and gold
make explore   # browse the data in DuckDB
make test      # tests
```

`make setup` downloads two files from the Release, checks them against `SHA256SUMS`, then unpacks
them into `data/`: `searchart.db`, the search database (1.6 GB), and `gold/`, the processed
articles. A second run downloads nothing.

## Rebuild from GDELT

> [!WARNING]
> Not needed to test the engine. One week means 3.3 GB downloaded from GDELT and about 8 minutes.

1. Set the dates in `searchart.toml` (`[window]`, UTC, in slots of 15 minutes).
2. Delete what the Release gave, then rebuild:

   ```sh
   rm -rf data/gold data/searchart.db && make build
   ```

`make build` runs `searchart fetch` (GDELT files into `data/bronze/`), `searchart process` (silver,
then gold) and `searchart load` (`data/searchart.db`); each can also run on its own with
`uv run searchart <step>`. It skips what is already done, so a second run takes a few seconds.
The same `rm -rf` is needed after a change to the processing code; after a change of embedding
model (also in `searchart.toml`), only `data/searchart.db` needs to go.

> [!NOTE]
> **Not how a production pipeline would run.** Building one week once on a laptop and shipping it as
> a file is a choice made to make the engine easy to test. In production, ingestion would run every 15 minutes
> as a scheduled job (one task per slot, the code already works slot by slot), the raw files would
> live in object storage, the search index would be a served database fed batch by batch while the
> API runs, and the history would go back months, with freshness weighed at query time.

## Explore the data

With the [DuckDB](https://duckdb.org/) CLI (`brew install duckdb`), from the repo root:

```sh
make explore                                  # web interface in the browser
duckdb -init explore.sql data/explore.duckdb  # or a SQL shell
```

Both run `explore.sql` first, so the views are always up to date.

```sql
SHOW TABLES;                      -- gold, then the tables of searchart.db
DESCRIBE gold;                    -- the schema below
SELECT title, outlet_name, cluster_size FROM gold ORDER BY cluster_size DESC LIMIT 5;
```

### gold

One Parquet file per 15-minute slot, in `data/gold/`. After `make build`, silver has the same
columns but the last two, in `data/silver/`: read it with `SELECT * FROM 'data/silver/*.parquet'`.

| Column | Type | Content |
|---|---|---|
| `url_norm` | text | key: the URL without scheme, `www.` or tracking parameters |
| `url` | text | the URL as published |
| `domain`, `outlet_name` | text | the site and the outlet's name |
| `title`, `description` | text | as published, HTML entities decoded |
| `title_key` | text | the title used to find copies: no outlet suffix, lowercase, no punctuation |
| `published_at` | timestamp | the publication time: the GKG precise time, else the Article List date, else the slot |
| `published_at_source` | text | where `published_at` comes from: `gkg` (precise time in the GKG), `gdelt` (the Article List date) or `seen` (only the time GDELT saw the page, a few hours after publication) |
| `names`, `persons`, `organizations`, `locations` | list of text | from the GKG, empty when the article has no GKG row |
| `first_seen_at` | timestamp | the slot in which GDELT listed the article |
| `cluster_id`, `cluster_size` | text, integer | gold only: the story (its first copy's `url_norm`) and its size so far |

### searchart.db

The search database: one SQLite file, `data/searchart.db`, that the API will read.

```sql
SELECT * FROM snapshot_meta;      -- what built it: window, source, embedding model, int8 scale
SELECT c.size, d.title FROM clusters c JOIN docs d ON d.url_norm = c.cluster_id
ORDER BY c.size DESC LIMIT 5;     -- the biggest stories of the week, by their first copy
```

| Table | Columns | Content |
|---|---|---|
| `docs` | `id`, then the gold columns but `title_key` and `cluster_size` | one row per article, never rewritten once loaded; lists of names joined by `; ` |
| `clusters` | `cluster_id`, `size` | the size of each story |
| `vectors` | `id`, `v` | the embedding of the title and description of `docs.id`: 512 int8 values with the current model |
| `snapshot_meta` | `key`, `value` | the window, the source, the embedding model and its revision, the int8 scale, the schema version |
| `batches` | `slot`, `docs` | the gold slots loaded, and how many documents each added |

`docs_fts` is the full-text index (SQLite FTS5) of the title, the description and the names: for
each word, reduced to its stem, the articles that contain it. FTS5 finds the articles that match a
query, and BM25 ranks them (`ORDER BY rank`). DuckDB cannot read an FTS5 table; query it with
`sqlite3`:

```sh
sqlite3 data/searchart.db "SELECT title FROM docs_fts WHERE docs_fts MATCH 'jensen huang' ORDER BY rank LIMIT 5"
```

`vectors` holds the meaning of each article: 512 numbers computed by the embedding model from its
title and description. Two articles on the same topic have close vectors, even in other words. The
numbers are stored as integers from -127 to 127, to take 4 times less room: an integer divided by
`int8_scale` gives the original number back, within 0.002.

## Publish a new snapshot (maintainers)

After a rebuild, `make snapshot` writes `searchart.db.zst`, `gold.tar.zst` and `SHA256SUMS` into
`data/snapshot/`. Publish them as a new Release, then point `tag` in `searchart.toml` at it:

```sh
gh release create <tag> data/snapshot/*
```

## Data

News metadata from the [GDELT Project](https://www.gdeltproject.org/): the Article List and the
Global Knowledge Graph 2.1.
