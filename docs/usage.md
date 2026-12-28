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
| `published_at` | the publication time, in UTC; when unknown, the time GDELT saw the page |

## What to type

The articles are those GDELT listed from **12 to 28 December 2026**, in English.

| You type | You get, near the top |
|---|---|
| a name: `howard lutnick` | *Analysis: Howard Lutnick shifts from brash New York financier to victim during Senate testimony* |
| a few words: `us strikes cuba` | *Trump says US has launched strikes on Cuba in a major escalation* |
| a question: `who won the mls cup?` | *Laborda scores and the Whitecaps defeat the Revolution 1-0 for the MLS Cup* |
| other words than the article's: `japanese monetary tightening` | *Bank of Japan raises rates to 31-year high of 1.5%, signals scope for further hikes* |

## What to expect

- **One article per story and per site.** Copies with the same title are left out; a dispatch that a site
  retitled can still show twice.
- **Fresh news is favored:** it can pass an older article that is a bit more relevant. "Now" is 28 December, 14:00 UTC,
  the end of the collection.
- **Words that no article contains** (`qwxz plorb`) **get an empty list.** An empty `q` or a `limit` out of range gets an error 422.
- **About 0.3 s a search,** up to a second or so for the first ones, while the file is not yet in the system's cache.
- **No filter** by date or by source, and no spelling correction.
- **An event from before the dates** may still return articles: recent ones on the same subject.

Every setting of the search (weights, freshness, cross-encoder) is in `searchart.toml`. For example, removing its
`[rerank]` section turns the cross-encoder off: about 0.1 s a search, but [less precise](04-ranking.md#choices).
