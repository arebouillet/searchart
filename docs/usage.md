[← README](../README.md) · [Setup](setup.md) · **Usage** · [Sourcing](01-sourcing.md) · [Storage](02-storage.md) · [Retrieval](03-retrieval.md) · [Ranking](04-ranking.md) · [Evaluation](05-evaluation.md) · [Appendix](appendix.md)

# Using the search

> Type what you are looking for as you would in any search engine: a name, a few words, a question.

The data must be there first: [Setup](setup.md).

## Three ways to search

### 1. In the browser, with the API's test page

Start the API with `make serve`, open **http://127.0.0.1:8000/docs**, unfold `GET /search`, click *Try it out*, fill `q`,
then *Execute*:

![The API's test page: the query "who won the mls cup?" with a limit of 3, and its JSON answer](assets/api-docs.png)

### 2. From the terminal, without the API

```sh
uv run searchart search "us strikes cuba"
```

![The terminal: 5 articles on the US strikes on Cuba, with their outlet, date and URL](assets/terminal.png)

Each run loads the engine again (about 15 s). `--limit 10` gives more results.

### 3. From any program, over HTTP

```sh
curl 'http://127.0.0.1:8000/search?q=netflix+world+cup&limit=3'
```

| Parameter | Meaning |
|---|---|
| `q` | the query, free text, required |
| `limit` | how many results, from 1 to 50; 5 by default |

| Field of a result | Meaning |
|---|---|
| `title`, `url` | as published |
| `source` | the outlet's name, else its site |
| `published_at` | the publication date, in UTC |

## What to type

The articles go from **12 to 28 December 2026**, in English.

| You type | You get first |
|---|---|
| a name: `howard lutnick` | *Analysis: Howard Lutnick shifts from brash New York financier to victim during Senate testimony* |
| a few words: `us strikes cuba` | *Trump says US has launched strikes on Cuba in a major escalation* |
| a question: `who won the mls cup?` | *Vancouver Whitecaps' MLS Cup win blew last year's Canadian TV numbers out of the water* |
| other words than the article's: `japanese monetary tightening` | *Japan faces higher debt burden as inflation fuels expectations of further rate hikes*, then the Bank of Japan's decision |

## What to expect

- **One article per story and per site.** The copies of a same dispatch are left out.
- **Fresh news first,** among articles that are equally relevant. "Now" is 28 December, 14:00 UTC, the end of the data.
- **Gibberish gets an empty list,** and an empty `q` or a `limit` out of range gets an error 422.
- **About 0.3 s a search,** up to a second or so for the first ones, while the file is not yet in the system's cache.
- **No filter** by date or by source, and no spelling correction.
- **An event from before the dates** may still return articles: recent ones that mention it.

Every setting of the search (weights, freshness, cross-encoder) is in `searchart.toml`. For example, removing its
`[rerank]` section turns the cross-encoder off: about 0.1 s a search, but [less precise](04-ranking.md#choices).
