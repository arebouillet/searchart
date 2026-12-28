[← README](../README.md) · [Setup](setup.md) · [Usage](usage.md) · [Sourcing](01-sourcing.md) · [Storage](02-storage.md) · **Retrieval** · [Ranking](04-ranking.md) · [Evaluation](05-evaluation.md) · [Appendix](appendix.md)

# 3. Retrieval

> From 1.5 million articles to 50 candidates in about 100 ms, by searching the words and the meaning.

Code: `search.py` (`_bm25`, `_knn`), in `src/searchart/`.

## How it works

```mermaid
flowchart LR
    Q["query"] -->|"its words, joined by OR"| B["<b>BM25</b><br/>title × 3,<br/>description, names"]
    Q -->|"the whole text,<br/>embedded"| V["<b>Vectors</b><br/>closest meanings"]
    B -->|"first 10"| P["<b>50 candidates</b>"]
    V -->|"first 40"| P
    P --> R["Ranking"]
```

| | BM25: the words | Vectors: the meaning |
|---|---|---|
| Good at | names, rare words, exact terms | the same topic in other words |
| Bad at | a query without the words of the article | names and rare words |
| How | the full-text index finds the articles with any word of the query; BM25 puts first those with the most, and the rarest, of them | the query becomes 512 numbers, compared with those of every article |

**Two real queries show why both are there.**
- `Japanese monetary tightening`: few articles use these words, but the vectors find *Bank of Japan
  raises interest rates to 31-year high*.
- `jensen huang`: the name is what matters, and BM25 finds it, even when only the GKG gave it.

**No result rather than a random one.** The vectors always find something "closest". When no word of the
query is in the index (`qwxz plorb`), they must be very close (a cosine of 0.7) to count, and nothing is.

## Choices

- **Hybrid rather than one search.** Each one misses what the other finds. Before any re-ranking, both
  together give better results than either alone (share of relevant results in the first 5, on
  [53 queries](05-evaluation.md)):

  | BM25 alone | Vectors alone | Both |
  |---|---|---|
  | 72 % | 75 % | **78 %** |

- **10 candidates from BM25, 40 from the vectors.** The [cross-encoder](04-ranking.md) that reads them next
  is easily fooled by an article that only shares words with the query, so BM25 brings fewer.
- **Words joined by OR.** With AND, SQLite's default, `Japanese monetary tightening` finds a single
  article out of 1.5 million: the others never use the three words together.
- **The title counts three times more** than the description and the names. It says the topic; the names
  carry noise, such as the reporter's. Other weights changed the scores by less than the noise.
- **The query is used as typed:** no spelling correction, no rewriting, and no LLM.
- **Without the cross-encoder,** the two lists are merged by rank (reciprocal rank fusion): an article
  gets `1 / (60 + rank)` points from each list. It needs no common scale between the two scores.

## What could be better

- **Paraphrases** are the weak point: `chatbot maker halts in-house system that got online without
  permission` gets no relevant article, although the story is in the base. A stronger embedding model is the first
  thing to try; `bge-small-en-v1.5` needs 2 hours of CPU per build.
- **Queries about another time:** `paris 2024 olympics opening ceremony` returns today's articles that mention it.
  Reading the dates in the query would help.
- **Spelling:** a mistyped name is only caught by the vectors, badly.
