# 03 · Retrieval

Retrieval turns a free-text query into candidates for Ranking (200 per search in the V0). It runs two searches
over the snapshot and merges them into one list. No LLM runs at query time.

## 1. Two searches, one list

| | Keyword search (BM25) | Meaning search (vectors) |
|---|---|---|
| Finds | exact words, names, rare terms | the same topic in other words, vague questions |
| Over | title, description and GKG names, one weight per field | an embedding (a vector of the meaning) of title + description, one per article |
| Engine | SQLite FTS5 finds the articles with the words, BM25 ranks them ([Storage](02-storage.md)) | exact scan in numpy ([Storage](02-storage.md)) |
| Returns | top 200 | top 200, above a minimum similarity (0.2 in the V0) |

**Why both.** The dataset comparison ([Sourcing § 1](01-sourcing.md#1-two-datasets-compared-gdelt-chosen))
used BM25 alone. It does well on topics (74–78 % good results in the top 5) and, with the names,
on people. It fails on vague questions: *"how is Europe regulating big tech"* got 0 to 2 good
results out of 5. The vector search covers that case.

## 2. Merging: reciprocal rank fusion (RRF)

BM25 scores and vector similarities have no common scale. RRF uses ranks only: each list gives a
document `1 / (60 + rank)` points, and the points add up. A document 1st in BM25 and 10th in the
vector search scores 1/61 + 1/70. Nothing to tune. A weighted sum of normalized scores can be
measured later on the evaluation set if RRF falls short.

**V0 settings**, all in `[search]` of `searchart.toml`, to tune on the evaluation set: 200
candidates per search, RRF k = 60, BM25 field weights title 3, description 1, names 1 (the title
says the topic; the GKG names carry noise, such as the reporter's name), minimum similarity 0.2.
The similarity floor keeps a query far from every article from returning 5 random ones; 0.2 is
still too low for this model (a nonsense query gets 5 results), to raise on the evaluation set.

## 3. Embedding model

- Small and local: the same model embeds the documents offline and the query at search time.
- Chosen by measuring 2 or 3 small models on the evaluation set: quality, and time to embed a
  week (about 1M texts) on a laptop.
- Stored as int8, so the snapshot stays under 2 GiB (Storage). The current model,
  `potion-retrieval-32M`, gives 512 dimensions: the week fits in 1.66 GiB.
- The snapshot records the model and its version; the API refuses to start with another one.

## 4. The query

The query goes as typed to both searches: its words, without stopwords, to BM25; the whole text to
the embedding model. No spelling correction or query rewriting in the MVP.

FTS5 joins the words of a query with AND by default: *"Japanese monetary tightening"* matches no
article, none has all three words. Retrieval joins them with OR, so that BM25 ranks first the
articles with the most, and the rarest, of the words.

## 5. Evaluation

- **The set:** the 30 searches of the dataset comparison, plus about 20 new ones on people and
  vague questions, all written before searching.
- **The judgment:** each result judged relevant or not, blind to the method that found it, as in
  the dataset comparison. A human checks a sample of the judgments.
- **The comparison:** BM25 alone, vectors alone, and the hybrid. Scores are reported by kind of
  query (topic, person, vague), never as one number only.
- **It tunes:** the BM25 field weights and the choice of embedding model.
