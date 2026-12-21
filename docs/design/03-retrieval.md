# 03 · Retrieval

Retrieval turns a free-text query into 100 to 200 candidates for Ranking. It runs two searches
over the snapshot and merges them into one list. No LLM runs at query time.

## 1. Two searches, one list

| | Keyword search (BM25) | Meaning search (vectors) |
|---|---|---|
| Finds | exact words, names, rare terms | the same topic in other words, vague questions |
| Over | title, description and GKG names, one weight per field | an embedding (a vector of the meaning) of title + description, one per article |
| Engine | SQLite FTS5 ([Storage](02-storage.md)) | exact scan in numpy ([Storage](02-storage.md)) |
| Returns | top 100 to 200 | top 100 to 200 |

**Why both.** The dataset comparison ([Sourcing § 1](01-sourcing.md#1-two-datasets-compared-gdelt-chosen))
used BM25 alone. It does well on topics (74–78 % good results in the top 5) and, with the names,
on people. It fails on vague questions: *"how is Europe regulating big tech"* got 0 to 2 good
results out of 5. The vector search covers that case.

## 2. Merging: reciprocal rank fusion (RRF)

BM25 scores and vector similarities have no common scale. RRF uses ranks only: each list gives a
document `1 / (60 + rank)` points, and the points add up. A document 1st in BM25 and 10th in the
vector search scores 1/61 + 1/70. Nothing to tune. A weighted sum of normalized scores can be
measured later on the evaluation set if RRF falls short.

## 3. Embedding model

- Small and local: the same model embeds the documents offline and the query at search time.
- Chosen by measuring 2 or 3 small models on the evaluation set: quality, and time to embed a
  week (about 1M texts) on a laptop.
- About 384 dimensions, stored as int8, so the snapshot stays under 2 GiB (Storage).
- The snapshot records the model and its version; the API refuses to start with another one.

## 4. The query

The query goes as typed to both searches: its words, without stopwords, to BM25; the whole text to
the embedding model. No spelling correction or query rewriting in the MVP.

## 5. Evaluation

- **The set:** the 30 searches of the dataset comparison, plus about 20 new ones on people and
  vague questions, all written before searching.
- **The judgment:** each result judged relevant or not, blind to the method that found it, as in
  the dataset comparison. A human checks a sample of the judgments.
- **The comparison:** BM25 alone, vectors alone, and the hybrid. Scores are reported by kind of
  query (topic, person, vague), never as one number only.
- **It tunes:** the BM25 field weights and the choice of embedding model.

## Decisions

Statuses are defined in the [README](README.md).

| # | Decision | Status |
|---|---|---|
| RE1 | No LLM at query time | Decided |
| RE2 | Hybrid: BM25 on title, description and names, plus vectors on title + description | Decided |
| RE3 | One embedding per article | Decided |
| RE4 | Embedding model chosen by measuring 2 or 3 small local models | Decided |
| RE5 | Reciprocal rank fusion, constant 60 | Decided |
| RE6 | Each search returns 100 to 200 candidates | Proposed |
| RE7 | The query goes as typed, stopwords removed for BM25 | Proposed |
| RE8 | Evaluation set of about 50 searches, judged blind, scored by kind of query | Proposed |
