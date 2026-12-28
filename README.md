# searchart

A news search engine: type anything, get up to 5 relevant articles, with their title, URL, source and date.

It searches **1.5 million English articles**, listed by [GDELT](https://www.gdeltproject.org/) from 12 to 28
December 2026. A data pipeline prepares them offline; the search combines keywords, meaning and a small model that
re-reads the best candidates. No LLM runs at search time, and everything runs on a laptop.

**Contents:** [Try it](#try-it) · [How it works](#how-it-works) · [Why it is built this way](#why-it-is-built-this-way) ·
[Does it work?](#does-it-work) · [What comes next](#what-comes-next) · [Documentation](#documentation)

## Try it

> [!IMPORTANT]
> **You do not need to run the ingestion.** It was already run, and its result is published as a GitHub Release:
> `make build-from-snapshot` downloads it.

You need [uv](https://docs.astral.sh/uv/), 1.7 GB to download, 10 GB of disk and up to 6 GB of RAM.

```sh
git clone https://github.com/arebouillet/searchart.git && cd searchart
make build-from-snapshot   # installs the dependencies, downloads the data
make serve                 # starts the API (about 15 s; the first start also downloads the models)
```

Leave it running: the engine is loaded once, then each search takes about 0.3 s. In another terminal:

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

(4 more results in the real answer.) Or search in the browser, on http://127.0.0.1:8000/docs.

[Usage](docs/usage.md) shows the ways to search, with screenshots, and what to type. [Setup](docs/setup.md) covers the rest:
exploring the data in DuckDB, running the whole pipeline yourself, using other dates. `make` alone lists every command.

## How it works

```mermaid
flowchart TB
    subgraph offline["Offline: prepare the data, 15 minutes of news at a time"]
        direction LR
        G["GDELT<br/>2 datasets"] -->|fetch| B[("<b>bronze</b><br/>raw files")]
        B -->|"clean,<br/>join"| S[("<b>silver</b><br/>clean articles")]
        S -->|"group<br/>copies"| O[("<b>gold</b><br/>articles<br/>and stories")]
        O -->|"index,<br/>embed"| D[("<b>searchart.db</b><br/>words and<br/>vectors")]
    end
    subgraph online["Online: GET /search?q="]
        direction LR
        Q["query"] --> F["<b>BM25</b><br/>same words"]
        Q --> V["<b>Vectors</b><br/>same meaning"]
        F -->|"first 10"| X["<b>Cross-encoder</b><br/>re-reads the 50<br/>with the query"]
        V -->|"first 40"| X
        X --> K["<b>Ranking</b><br/>freshness, story size,<br/>no duplicates"]
        K --> T["5 articles"]
    end
    offline -->|"searchart.db, read-only"| online
```

Four blocks, four jobs:

1. **[Sourcing](docs/01-sourcing.md)** downloads the news, cleans it, and groups the copies of a same story.
2. **[Storage](docs/02-storage.md)** puts it in one SQLite file: the articles, an index of their words, a vector of
   their meaning.
3. **[Retrieval](docs/03-retrieval.md)** goes from 1.5 million articles to 50 candidates, by words and by meaning.
4. **[Ranking](docs/04-ranking.md)** re-reads the 50, favors fresh news, and keeps one article per story and per site.

A fifth page, **[Evaluation](docs/05-evaluation.md)**, measures whether the results are good.

## Why it is built this way

- **The work is done before the search.** Downloading and cleaning news takes minutes; a search must take less than a
  second. So the pipeline prepares everything, and the API only reads.
- **GDELT as the source.** Against Common Crawl's news dataset, it found at least as many good articles for a download
  20 times smaller.
- **Raw files kept, then cleaned in two steps.** Any rule can change and be replayed without downloading again.
- **One SQLite file.** Nothing to install or to run next to the API, and one file to share.
- **Words and meaning.** Keywords need the words of the article; vectors find the same idea told otherwise. The engine
  asks both.
- **A second, closer reading.** The cross-encoder is what improves the results most: the share of relevant articles goes
  from 78 % to 87 %.

Each page gives the details of its choices, and what was tried instead.

> [!NOTE]
> **A production version would differ.** Building the data once and shipping it as a file makes the engine easy to test.
> In production, the ingestion would run every 15 minutes as a scheduled job (the code already works slot by slot), the
> raw files would live in object storage, the index in a served database fed while the API runs, and the history would
> go back months.

## Does it work?

`make eval` runs 57 test queries. On the 53 that have an answer, **87 % of the first 5 results are relevant**, and 86 %
on those written after the settings were chosen.

| | Relevant articles in the first 5 |
|---|--:|
| Keywords alone (BM25) | 72 % |
| Meaning alone (vectors) | 75 % |
| Both | 78 % |
| ✅ **Both, then the cross-encoder** | **87 %** |

Two limits to know: queries that avoid the usual words of an event only reach 60 %, and the answers were judged by an
LLM that no human has checked yet. [How it is measured](docs/05-evaluation.md).

## What comes next

1. **Protect the quality:** a small frozen database, so that CI measures the search on every pull request
   ([Evaluation](docs/05-evaluation.md#what-could-be-better)).
2. **Understand paraphrases:** a stronger embedding model ([Retrieval](docs/03-retrieval.md#what-could-be-better)).
3. **Favor trusted outlets:** today Reuters and an unknown local site weigh the same. A score per outlet would put the
   better-known source first when two articles are equally relevant, and could later help filter out fake news
   ([Ranking](docs/04-ranking.md#what-could-be-better)).
4. **Go live,** as the note above describes
   ([Sourcing](docs/01-sourcing.md#what-could-be-better), [Storage](docs/02-storage.md#what-could-be-better)).

## Documentation

From the most general to the most precise:

| Page | What you find there |
|---|---|
| [Setup](docs/setup.md) | install, get the data, explore it, rebuild it |
| [Usage](docs/usage.md) | how to search, with screenshots, and what to expect |
| [1. Sourcing](docs/01-sourcing.md) | GDELT, bronze, silver, gold, how copies are grouped |
| [2. Storage](docs/02-storage.md) | the SQLite file, the word index, the vectors |
| [3. Retrieval](docs/03-retrieval.md) | keyword and meaning search, and how they are combined |
| [4. Ranking](docs/04-ranking.md) | the cross-encoder, freshness, duplicates |
| [5. Evaluation](docs/05-evaluation.md) | the queries, the judgments, the scores, their limits |
| [Appendix](docs/appendix.md) | glossary, one article followed end to end, file formats, benchmarks |

Data: news metadata from the [GDELT Project](https://www.gdeltproject.org/) (Article List and Global Knowledge Graph 2.1).
