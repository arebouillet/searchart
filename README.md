# searchart

A news search engine over one week of English news from GDELT, 2026-12-12 to 2026-12-18 UTC.
`GET /search?q=` returns the 5 most relevant articles. The design is in [docs/design](docs/design/README.md).

## Setup

Requires [uv](https://docs.astral.sh/uv/) and Python 3.14.

```sh
make install   # dependencies
make test      # tests
make fetch     # download the week's GDELT files into data/bronze (about 3.3 GB, 4 min)
make process   # clean, join and group copies: data/silver, then data/gold
```

The week is set in `searchart.toml`; change it to rebuild another period.

## Explore the data

With the [DuckDB](https://duckdb.org/) CLI (`brew install duckdb`), from the repo root:

```sh
make explore                      # builds data/explore.duckdb: one view per data layer
make explore-data-ui              # refreshes the views and opens the DuckDB web interface
duckdb data/explore.duckdb        # or a SQL shell
```

```sql
SHOW TABLES;                      -- gold, silver
DESCRIBE gold;                    -- the schema below
SELECT title, outlet_name, cluster_size FROM gold ORDER BY cluster_size DESC LIMIT 5;
```

| Column | Type | Content |
|---|---|---|
| `url_norm` | text | key: the URL without scheme, `www.` or tracking parameters |
| `url` | text | the URL as published |
| `domain`, `outlet_name` | text | the site and the outlet's name |
| `title`, `description` | text | as published, HTML entities decoded |
| `title_key` | text | the title used to find copies: no outlet suffix, lowercase, no punctuation |
| `published_at` | timestamp | the GKG precise publication time, else the Article List date |
| `names`, `persons`, `organizations`, `locations` | list of text | from the GKG, empty when the article has no GKG row |
| `first_seen_at` | timestamp | the slot in which GDELT listed the article |
| `cluster_id`, `cluster_size` | text, integer | gold only: the story (its first copy's `url_norm`) and its size so far |

## Data

News metadata from the [GDELT Project](https://www.gdeltproject.org/): the Article List and the
Global Knowledge Graph 2.1.
