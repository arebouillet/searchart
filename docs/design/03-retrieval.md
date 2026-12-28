# 03 · Retrieval

Retrieval turns a free-text query into candidates for Ranking. It runs two searches over the
snapshot and hands the best of both to the reranker. No LLM runs at query time.

## 1. Two searches, one list

| | Keyword search (BM25) | Meaning search (vectors) |
|---|---|---|
| Finds | exact words, names, rare terms | the same topic in other words, vague questions |
| Over | title, description and GKG names, one weight per field | an embedding (a vector of the meaning) of title + description, one per article |
| Engine | SQLite FTS5 finds the articles with the words, BM25 ranks them ([Storage](02-storage.md)) | exact scan in numpy ([Storage](02-storage.md)) |
| Returns | top 200 | top 200, above a minimum similarity of 0.2 |

**Why both.** The dataset comparison ([Sourcing § 1](01-sourcing.md#1-two-datasets-compared-gdelt-chosen))
used BM25 alone. It does well on topics (74–78 % good results in the top 5) and, with the names,
on people. It fails on vague questions: *"how is Europe regulating big tech"* got 0 to 2 good
results out of 5. The vector search covers that case.

**Abstention.** When no word of the query is in the index (`qwxz plorb`), the vectors alone must
reach a cosine of 0.7, which nothing does: the query gets no result instead of 5 random ones.

## 2. Merging the two lists

BM25 scores and vector similarities have no common scale.

- **With the reranker (the default):** the first 10 candidates of BM25 and the first 40 of the
  vectors go to the cross-encoder, which scores all of them on one scale
  ([Ranking](04-ranking.md#steps)). Feeding it the first 50 of the fusion below instead gives 0.87
  at 5 instead of 0.89: the small reranker is drawn to articles that only share words with the
  query, so BM25 brings 10 of the 50.
- **Without it:** reciprocal rank fusion (RRF) uses ranks only: each list gives a document
  `1 / (60 + rank)` points, and the points add up. Nothing to tune.

**Settings**, all in `[search]` of `searchart.toml`: 200 candidates per search, BM25 field weights
title 3, description 1, names 1 (the title says the topic; the GKG names carry noise, such as the
reporter's name), minimum similarity 0.2. Measured on the evaluation set, other values (title 1 or
6, names 0, RRF k 20, vectors weighing double) move the precision at 5 by 0.03 at most, the size of
the noise on 39 queries: the V0 values stay.

## 3. Embedding model

- Small and local: the same model embeds the documents offline and the query at search time.
- `potion-retrieval-32M`, a static model (an average of word vectors), embedded the 961k articles of 12 to 21 December in
  under 3 minutes on a laptop CPU. `bge-small-en-v1.5`, a transformer, took 2 h 10 min for the same
  work; it was not measured end to end, the reranker having closed most of the gap.
- Stored as int8, 512 dimensions: the snapshot stays under 2 GiB per Release asset.
- The snapshot records the model and its version; the API refuses to start with another one.

## 4. The query

The query goes as typed to both searches: its words, without stopwords, to BM25; the whole text to
the embedding model. No spelling correction or query rewriting in the MVP.

FTS5 joins the words of a query with AND by default: *"Japanese monetary tightening"* matches no
article, none has all three words. Retrieval joins them with OR, so that BM25 ranks first the
articles with the most, and the rarest, of the words.

## 5. Evaluation

57 queries on the news of 12 to 28 December, judged by type of query: see [eval/](../../eval/README.md).
The variants were compared on the snapshot of 12 to 21 December, with the 39 queries it could answer:

| | p@5 | p@10 |
|---|---|---|
| BM25 alone | 0.77 | 0.76 |
| Vectors alone | 0.83 | 0.81 |
| Both, merged by RRF | 0.83 | 0.82 |
| Both, then the reranker (the engine) | **0.89** | **0.88** |
