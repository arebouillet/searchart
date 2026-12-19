# 03 · Retrieval

> **Work in progress.** This page records what is known so far.

Retrieval turns a free-text query into a set of scored candidates for Ranking. It combines a BM25
search and a vector search over the snapshot. No LLM runs at query time.

## What the source spike showed

The spike ran BM25 only: 30 queries, LLM judges, top 5 after merging identical titles (see
[Sourcing § 1](01-sourcing.md#1-two-datasets-compared-gdelt-chosen)).

| Finding | Number | Consequence |
|---|---|---|
| Title + description are enough for topic queries | 74–78 % precision at 5 | BM25 on title and description is the base |
| GKG names help person queries | 1.6 to 5.2 times more matches, the name on the page in 24 of 26 checks | Names are a third BM25 field, with its own weight |
| Vague queries fail with BM25 | "how is Europe regulating big tech": 0 to 2 relevant out of 5 | Vector search is needed |
| A query on a little-covered person fails | "Umar Kremlev": 1 to 2 relevant out of 5 | Names field plus vector search |

## Decided

- No LLM at query time.
- Hybrid retrieval: BM25 plus embeddings.

## Work in progress

- **Embedding model:** small, local, pinned, and recorded in the snapshot. Which text to embed:
  title + description, maybe the names.
- **Fusion method:** reciprocal rank fusion, or a weighted sum of normalized scores.
- **Query processing:** stopwords, phrase detection for names.
- **Number of candidates** passed to Ranking.
- **Evaluation:** extend the 30 spike queries into a proper evaluation set, with recall measured
  as well.
