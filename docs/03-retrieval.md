[← README](../README.md) · [Setup](setup.md) · [Usage](usage.md) · [Sourcing](01-sourcing.md) · [Storage](02-storage.md) · **Retrieval** · [Ranking](04-ranking.md) · [Evaluation](05-evaluation.md) · [Appendix](appendix.md)

# 3. Retrieval

> From 1.5 million articles to at most 50 candidates in about 100 ms, by searching the words and the meaning.

Code: `search.py` (`_bm25`, `_knn`), in `src/searchart/`.

## How it works

```mermaid
flowchart LR
    Q["query"] -->|"its words, minus<br/>the common ones"| B["<b>BM25</b><br/>title × 3,<br/>description, names"]
    Q -->|"the whole text,<br/>embedded"| V["<b>Vectors</b><br/>closest meanings"]
    B -->|"first 10"| P["<b>at most<br/>50 candidates</b>"]
    V -->|"first 40"| P
    P --> R["Ranking"]
```

| | BM25: the words | Vectors: the meaning |
|---|---|---|
| Good at | exact terms, rare words | the same topic in other words |
| Bad at | a query without the words of the article | an exact term, when many articles are close in meaning |

- **BM25:** the full-text index finds the articles with any word of the query, but the common ones (*the*, *who*…).
  BM25 puts first those with the most, and the rarest, of them.
- **Vectors:** the query becomes 512 numbers, compared with those of every article.

**An example.** For `Japanese monetary tightening`, BM25 puts first an article on Indian stocks and
*global monetary tightening*; the vectors put first *Bank of Japan raises interest rates to 31-year high*.

**No result rather than a random one.** The vectors always find something "closest". When no word of the
query is in the index (`qwxz plorb`), they must be very close (a cosine of 0.7) to count, and nothing is.

## Choices

- **Hybrid rather than one search.** Share of relevant results in the first 5, on
  [53 queries](05-evaluation.md):

  | | BM25 alone | Vectors alone | ✅ **Both** |
  |---|--:|--:|--:|
  | Before the cross-encoder | 72 % | 75 % | **78 %** |
  | After it | not measured | 86 % | **87 %** |

  The gain over the vectors alone is small, about the size of the noise. BM25 stays because it brings the exact
  words, and because it is what tells gibberish.

- **10 candidates from BM25, 40 from the vectors.** The [cross-encoder](04-ranking.md) reads them next, and
  BM25's candidates help it less: on paraphrases, it even does better without them (69 % against 60 %, on 11
  queries).
- **Words joined by OR.** With AND, SQLite's default, `Japanese monetary tightening` finds a single
  article out of 1.5 million: the others never use the three words together.
- **The title counts three times more** than the description and the names. It says the topic; the names
  carry noise, such as the reporter's. It is a sensible start, not a tuned value: other weights did not beat
  the noise.
- **No rewriting of the query:** no spelling correction, no LLM.
- **Without the cross-encoder,** the two lists are merged by rank (reciprocal rank fusion): an article
  gets `1 / (60 + rank)` points from each list. It needs no common scale between the two scores.

## What could be better

- **Paraphrases** are the weak point: `chatbot maker halts in-house system that got online without
  permission` gets no relevant article, although the story is in the base. A stronger embedding model is the first
  thing to try; `bge-small-en-v1.5` would need about 3 hours of CPU per build (estimate).
- **Queries about another time:** `paris 2024 olympics opening ceremony` returns recent articles on the
  same subject.
  Reading the dates in the query would help.
- **Spelling:** nothing corrects it. A query whose only word is mistyped usually gets no result.
