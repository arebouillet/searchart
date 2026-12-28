[← README](../README.md) · [Setup](setup.md) · [Usage](usage.md) · [Sourcing](01-sourcing.md) · **Storage** · [Retrieval](03-retrieval.md) · [Ranking](04-ranking.md) · [Evaluation](05-evaluation.md) · [Appendix](appendix.md)

# 2. Storage

> One SQLite file holds everything a search needs: the articles, an index of their words, and a vector
> of their meaning.

Code: `load.py`, `embed.py`, `snapshot.py`, in `src/searchart/`.

## How it works

```mermaid
flowchart LR
    G[("<b>gold</b><br/>one slot")] --> D["<b>docs</b><br/>the articles"]
    G -->|"title + description"| E["embedding<br/>model"]
    E --> V["<b>vectors</b><br/>the meaning"]
    D -->|trigger| F["<b>docs_fts</b><br/>the words"]
    G --> C["<b>clusters</b><br/>size of each story"]
    subgraph db["searchart.db"]
        D
        F
        V
        C
    end
```

**Full-text index (`docs_fts`).** Like the index of a book: for each word, reduced to its stem, the
articles that contain it. It covers the title, the description and the names. FTS5, SQLite's engine,
**finds** the articles; BM25, a formula, **ranks** them.

**Vectors.** A small model turns the title and description of each article into 512 numbers. Two
articles on the same topic get close numbers, even with other words.

**Loading** goes slot by slot, one transaction each:
1. insert the new articles; the ones already there are skipped, so loading twice changes nothing;
2. compute and insert their vectors;
3. record the size of each story of the slot;
4. mark the slot as loaded.

For 12 to 28 December: 1,515,078 articles in about 5 minutes, embeddings included.

### The tables

| Table | Content | Size |
|---|---|---|
| `docs` | one row per article: the gold columns but `title_key` and `cluster_size` | 1.5 GiB |
| `docs_fts` | the full-text index | 349 MiB |
| `vectors` | `id` (that of `docs`) and `v`, 512 small integers | 848 MiB |
| `clusters` | `cluster_id`, `size` | 92 MiB |
| `snapshot_meta` | what built the file: dates, source, embedding model and its revision, vector scale | |
| `batches` | the slots loaded, and how many articles each added | |

The file is 3.2 GiB, about 450 MiB of it in the indexes of these tables.

## Choices

- **SQLite rather than a search server.** One file to download, nothing to install, and it does
  everything we need: keyword index, unique keys, transactions. It was compared with Tantivy, LanceDB,
  DuckDB and two vector libraries on the same 1M documents
  ([numbers](appendix.md#engines-compared)).
  Some are faster, but they keep several files, or cost more to update after each slot.
- **No approximate vector index.** In the benchmark (1M documents, 384 numbers per vector), comparing the
  query with every vector took 30 ms and missed almost nothing. The approximate indexes (HNSW) were faster
  but missed 7 to 23 % of the true best results, depending on their settings.
- **`potion-retrieval-32M` as the embedding model.** It embedded 961,000 articles in under 3 minutes on
  a laptop CPU, where a transformer, `bge-small-en-v1.5`, took 2 h 10.
- **Vectors stored as one-byte integers.** 4 times smaller for a recall of 0.994, and each file of the
  Release stays under GitHub's 2 GiB limit.
- **Story sizes in their own table.** When a story gets a copy, one short row changes, not the articles.
- **The database remembers its model.** The API refuses to start with another one: its vectors would
  not be comparable with the query's.
- **Published as a GitHub Release,** never in Git: `searchart.db` (1.0 GiB compressed) to search, gold
  (617 MiB) to explore, and their checksums.

## What could be better

- **Memory:** the vectors take 2.9 GiB of RAM, because numpy is slow on one-byte integers. A scan
  that reads the bytes directly would need a quarter of it.
- **More history:** the scan grows with the number of articles. With months of news, an approximate
  index would become worth its loss
  ([recall measured](appendix.md#vector-precision-and-approximate-indexes)).
- **A served database:** in production, the API must see new articles while it runs. Here it serves a
  fixed file.
- **Filters:** by date or by source. The columns are there, the API does not expose them.

Full benchmark: [appendix](appendix.md#storage).
