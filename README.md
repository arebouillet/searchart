# searchart

A news search engine over English news from GDELT, 2026-12-12 00:00 to 2026-12-28 14:00 UTC.
`GET /search?q=` returns the 5 most relevant articles (`&limit=` for more).

[Setup](#setup) · [How it works](#how-it-works) · [Search](#search) · [Search quality](#search-quality) ·
[Explore the data](#explore-the-data) · [Design](docs/design/README.md)

> [!IMPORTANT]
> **To test the engine, you do not need to run the ingestion.** It was already run on these dates,
> and the result is published as a GitHub Release: `make build-from-snapshot` downloads it (1.7 GB).
> `make build-from-gdelt` reruns the whole pipeline instead, to see it work or to build other
> dates.

## Two ways to get the data

| | `make build-from-snapshot` | `make build-from-gdelt` |
|---|---|---|
| For | testing the engine: **start here** | seeing the pipeline run, or other dates |
| What it does | downloads the snapshot already built, checks it against `SHA256SUMS`, unpacks it | downloads the raw GDELT files, then runs the whole pipeline: silver, gold, `searchart.db` |
| Dates | 2026-12-12 00:00 to 2026-12-28 14:00 UTC | the `[window]` in `searchart.toml` |
| Cost | 1.7 GB to download | 6.9 GB to download for these dates, then about 12 minutes of processing |

Both write the same thing into `data/`: `searchart.db`, the search database (3.5 GB), and `gold/`,
the processed articles. Each one first deletes what the other wrote, so you can switch from one to
the other.

## Setup

Requires [uv](https://docs.astral.sh/uv/) and Python 3.14; `make explore` also needs the
[DuckDB](https://duckdb.org/) CLI (`brew install duckdb`).

```sh
make                       # lists the commands
make build-from-snapshot   # dependencies, then the snapshot already built
make serve                 # the search API on http://127.0.0.1:8000
make eval                  # score the search on 57 queries, by type of query
make explore               # browse the data in DuckDB
make test                  # unit tests, also run by CI on every pull request
```

## How it works

A pipeline builds the search database offline, 15 minutes of news at a time; the API only reads it.

```mermaid
flowchart TB
    subgraph offline["Offline: build the data (make build-from-gdelt)"]
        direction LR
        G["GDELT<br/>2 datasets"] -->|fetch| B[("<b>bronze</b><br/>raw files")]
        B -->|"clean,<br/>join"| S[("<b>silver</b><br/>clean articles")]
        S -->|"group<br/>copies"| O[("<b>gold</b><br/>articles<br/>and stories")]
        O -->|"index,<br/>embed"| D[("<b>searchart.db</b><br/>text index,<br/>vectors")]
    end
    subgraph online["Online: GET /search?q="]
        direction LR
        Q["query"] --> F["<b>BM25</b><br/>same words"]
        Q --> V["<b>Vectors</b><br/>same meaning"]
        F -->|"first 10"| X["<b>Cross-encoder</b><br/>re-reads the 50<br/>with the query"]
        V -->|"first 40"| X
        X --> K["<b>Ranking</b><br/>freshness, story size,<br/>one per story and site"]
        K --> T["5 articles"]
    end
    offline -->|"searchart.db, read-only"| online
```

### The layers

| Layer | What it holds | Why it exists | 12 to 28 December |
|---|---|---|---|
| **bronze** `data/bronze/` | the GDELT files as downloaded, one folder per 15-minute slot | rebuild everything after a code change, without downloading again | 6.5M article lines, 6.9 GB |
| **silver** `data/silver/` | one row per English article: clean title and URL, with the names cited in its text | one clean schema out of two raw datasets; each slot is independent | 1,766,239 rows |
| **gold** `data/gold/` | each URL once, with its `cluster_id`: the copies of one dispatch share a story | the final data, ready to load in any search engine | 1,515,078 articles, 941,426 stories |
| **searchart.db** | gold, plus a full-text index and one vector per article | what `/search` reads | 1,515,078 articles, 3.5 GB |

The Release holds gold and `searchart.db`. Bronze and silver are only on the machine that runs the
pipeline.

### One article, from GDELT to the results

An AP dispatch published by The Gazette on 18 December:

| Step | What happens to it |
|---|---|
| bronze | A line of the Article List gives its title, description and site. A line of the GKG, another file, gives the names in its text: *Kazuo Ueda, Toyota Motor…* |
| silver | The two lines are joined on the cleaned URL. The GKG also gives the exact publication time, 07:43, where the Article List only had 08:01 |
| gold | Its title is already known from another site: it joins that story, which has 4 copies after this slot and 9 in the end |
| searchart.db | Its words enter the full-text index, its meaning becomes a vector of 512 numbers |
| `/search` | `bank of japan raises interest rates` returns it 4th, and its 8 copies are left out |

The choices behind each block, and what was measured to make them:
[Sourcing](docs/design/01-sourcing.md) (bronze, silver, gold), [Storage](docs/design/02-storage.md),
[Retrieval](docs/design/03-retrieval.md), [Ranking](docs/design/04-ranking.md). The
[overview](docs/design/README.md) has a glossary, the constraints and the possible improvements.

## Search

`make serve` loads the snapshot (about 15 s, 3 GB of RAM for the vectors and up to 6 GB in all; the first start also
downloads the 80 MB reranker), then answers `GET /search?q=`:

```sh
curl 'http://127.0.0.1:8000/search?q=netflix+world+cup'
```

```json
{
  "query": "netflix world cup",
  "results": [
    {
      "title": "Netflix secures FIFA World Cup 2030 and 2034 rights in nearly USD 4 billion deal",
      "url": "http://www.greekherald.com/news/279510716/netflix-secures-fifa-world-cup-2030-and-2034-rights-in-nearly-usd-4-billion-deal",
      "source": "Greek Herald",
      "published_at": "2026-12-18T07:46:00Z"
    }
  ]
}
```

At most 5 results, or `limit` of them (1 to 50, `?q=...&limit=10`), one per story and one per
site; `source` is the outlet's name, else the site. An empty `q` or a `limit` out of range gets a
422, and gibberish gets no result. The OpenAPI page is on `/docs`. Without the API, from the terminal:
`uv run searchart search "netflix world cup"` (`--limit 10` for more).

A search takes about 300 ms on a laptop:
1. **Retrieval:** the query goes to the full-text index (any of its words, BM25 ranking) and to the
   vectors (closeness of meaning).
2. **Re-ranking:** a small cross-encoder (`ms-marco-MiniLM-L-6`, 80 MB, on the CPU, not an LLM)
   reads the query with the first 10 articles of BM25 and the first 40 of the vectors, and scores
   how well each answers it.
3. **Ranking:** fresher articles and bigger stories get a bonus, then one article per story and per
   site.

The details are in [Retrieval](docs/design/03-retrieval.md) and [Ranking](docs/design/04-ranking.md);
every setting is in `searchart.toml`. To search without the reranker (about 100 ms, a little less
precise), remove its `[rerank]` section.

## Search quality

`make eval` runs 57 queries written from the news of 12 to 28 December, and compares the first 10
results of each with relevance judgments. On the 53 queries that have an answer, **87 % of the first
5 results are relevant**:

| Queries | Relevant in the first 5 |
|---|---|
| 39 used to choose the settings | 88 % |
| 14 written afterwards, never used for tuning | 86 % |

The cross-encoder is what helps most: measured on the snapshot of 12 to 21 December, BM25 alone gets
77 %, vectors alone 83 %, both merged 83 %, and both followed by the cross-encoder 89 %.

The weak point is the queries that avoid the usual words of an event (62 %). The judgments come from
an LLM and no human has checked them yet. The method, the scores by type of query and the limits are
in [eval/](eval/README.md).

## Rebuild from GDELT

> [!WARNING]
> Not needed to test the engine. These dates mean 6.9 GB downloaded from GDELT, then about 12
> minutes of processing.

1. Set the dates in `searchart.toml` (`[window]`, UTC, in slots of 15 minutes).
2. Run `make build-from-gdelt`.

It runs three steps, each of which can also run on its own with `uv run searchart <step>`:
`fetch` (the GDELT files into `data/bronze/`), `process` (silver, then gold) and `load`
(`data/searchart.db`). The steps skip what is already done. `data/bronze/` is kept between
rebuilds: GDELT files never change, so a rebuild downloads only the dates it lacks.

To add dates, move the end of `[window]` and run the three steps without deleting anything: only
the new slots are fetched, processed and loaded. That is how 21 to 28 December were added to the
first ten days (660 slots, about 5 minutes of processing).

> [!NOTE]
> **Not how a production pipeline would run.** Building two weeks once on a laptop and shipping them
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
ORDER BY c.size DESC LIMIT 5;     -- the biggest stories, by their first copy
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
