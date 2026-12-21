# searchart

A news search engine over one week of English news from GDELT, 2026-12-12 to 2026-12-18 UTC.
`GET /search?q=` returns the 5 most relevant articles (`&limit=` for more). The design is in [docs/design](docs/design/README.md).

> [!IMPORTANT]
> **To test the engine, you do not need to run the ingestion.** It was already run on the week, and
> the result is published as a GitHub Release: `make build-from-snapshot` downloads it (0.9 GB).
> `make build-from-gdelt` reruns the whole pipeline instead, to see it work or to build other
> dates.

## Two ways to get the data

| | `make build-from-snapshot` | `make build-from-gdelt` |
|---|---|---|
| For | testing the engine: **start here** | seeing the pipeline run, or other dates |
| What it does | downloads the week already built, checks it against `SHA256SUMS`, unpacks it | downloads the raw GDELT files, then runs the whole pipeline: silver, gold, `searchart.db` |
| Dates | 2026-12-12 to 2026-12-18 | the `[window]` in `searchart.toml` |
| Cost | 0.9 GB to download | 3.3 GB a week to download, then about 4 minutes of processing |

Both write the same thing into `data/`: `searchart.db`, the search database (1.6 GB), and `gold/`,
the processed articles. Each one first deletes what the other wrote, so you can switch from one to
the other.

## Setup

Requires [uv](https://docs.astral.sh/uv/) and Python 3.14; `make explore` also needs the
[DuckDB](https://duckdb.org/) CLI (`brew install duckdb`).

```sh
make                       # lists the commands
make build-from-snapshot   # dependencies, then the week already built
make serve                 # the search API on http://127.0.0.1:8000
make explore               # browse the data in DuckDB
make test                  # tests
```

## Search

`make serve` loads the week (about 10 s, 1.5 GB of RAM for the vectors), then answers
`GET /search?q=`:

```sh
curl 'http://127.0.0.1:8000/search?q=netflix+world+cup'
```

```json
{
  "query": "netflix world cup",
  "results": [
    {
      "title": "Netflix wins US rights for 2030 and 2034 World Cup",
      "url": "https://www.rte.ie/news/business/2026/1218/1603333-netflix-wins-us-rights-for-2030-and-2034-world-cup/",
      "source": "RTE.ie",
      "published_at": "2026-12-18T07:45:00Z"
    }
  ]
}
```

At most 5 results, or `limit` of them (1 to 50, `?q=...&limit=10`), one per story and one per
site; `source` is the outlet's name, else the site. An empty `q` or a `limit` out of range gets a 422. The OpenAPI page is on `/docs`. Without the API, from the terminal:
`uv run searchart search "netflix world cup"` (`--limit 10` for more).

How a search works: the query goes to the full-text index (any of its words, BM25 ranking) and to
the vectors (closeness of meaning); the two lists are merged, then fresher articles and bigger
stories get a bonus. The details are in [Retrieval](docs/design/03-retrieval.md) and
[Ranking](docs/design/04-ranking.md); every setting is in `[search]` of `searchart.toml`.

## Rebuild from GDELT

> [!WARNING]
> Not needed to test the engine. One week means 3.3 GB downloaded from GDELT, then about 4 minutes
> of processing.

1. Set the dates in `searchart.toml` (`[window]`, UTC, in slots of 15 minutes).
2. Run `make build-from-gdelt`.

It runs three steps, each of which can also run on its own with `uv run searchart <step>`:
`fetch` (the GDELT files into `data/bronze/`), `process` (silver, then gold) and `load`
(`data/searchart.db`). The steps skip what is already done. `data/bronze/` is kept between
rebuilds: GDELT files never change, so a rebuild downloads only the dates it lacks.

> [!NOTE]
> **Not how a production pipeline would run.** Building one week once on a laptop and shipping it
> as a file is a choice made to make the engine easy to test. In production, ingestion would run
> every 15 minutes as a scheduled job (one task per slot: the code already works slot by slot), the
> raw files would live in object storage, the search index would be a served database fed batch by
> batch while the API runs, and the history would go back months, with freshness weighed at query
> time.

## Explore the data

With the DuckDB CLI, from the repo root:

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

One Parquet file per 15-minute slot, in `data/gold/`. After `make build-from-gdelt`, silver has
the same columns but the last two, in `data/silver/`: read it with
`SELECT * FROM 'data/silver/*.parquet'`.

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

After `make build-from-gdelt`, `make snapshot` writes `searchart.db.zst`, `gold.tar.zst` and
`SHA256SUMS` into `data/snapshot/`. Publish them as a new Release, then point `tag` in
`searchart.toml` at it:

```sh
gh release create <tag> data/snapshot/*
```

## Data

News metadata from the [GDELT Project](https://www.gdeltproject.org/): the Article List and the
Global Knowledge Graph 2.1.
