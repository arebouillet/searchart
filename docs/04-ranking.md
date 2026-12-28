[← README](../README.md) · [Setup](setup.md) · [Usage](usage.md) · [Sourcing](01-sourcing.md) · [Storage](02-storage.md) · [Retrieval](03-retrieval.md) · **Ranking** · [Evaluation](05-evaluation.md) · [Appendix](appendix.md)

# 4. Ranking

> Read the 50 candidates closely, put the relevant and fresh ones first, and never show the same story
> twice.

Code: `rerank.py` and `search.py` (`_rerank`, `_rank`), in `src/searchart/`.

## How it works

```mermaid
flowchart LR
    C["50 candidates"] --> X["<b>Cross-encoder</b><br/>relevance,<br/>0 to 1"]
    X --> B["<b>Boosts</b><br/>freshness,<br/>story size"]
    B --> D["<b>One per story,<br/>one per site</b>"]
    D --> T["5 articles"]
```

**1. The cross-encoder gives the relevance.** Retrieval compares a query and an article that were each
summarized apart. The cross-encoder reads **both together**, so it tells an article on the *Transnistria
presidential election* from one on troops near Transnistria. It is far too slow for a million articles, but
fine for 50: about 200 ms on a laptop CPU. The model, `ms-marco-MiniLM-L-6`, is small (80 MB) and only
gives a score: it is not an LLM.

**2. Two boosts adjust it.**

```
score = relevance × (1 + freshness + 0.05 × ln(story size))
```

- **Freshness** goes from 1 for an article of the last hour to 0.5 two days earlier and 0.09 a week
  earlier. The freshest article can double its score.
- **Story size** is a small push for stories that many sites republished: a third more for 600 copies.

**3. Duplicates go.** Only the best article of each story is kept, then the best of each site.

## Choices

- **A cross-encoder over both searches.** This is the step that helps most (share of relevant results in the
  first 5, on [53 queries](05-evaluation.md)):

  | Type of query | Without | With |
  |---|---|---|
  | keywords | 82 % | 88 % |
  | entity | 80 % | 98 % |
  | question | 95 % | 98 % |
  | paraphrase | 53 % | 60 % |
  | broad | 85 % | 90 % |
  | **all** | **78 %** | **87 %** |

  It costs about 200 ms: a search takes 300 ms instead of 100. Remove `[rerank]` from `searchart.toml` to turn it
  off.
- **Freshness weighs a lot,** because this is a news engine. Tried while tuning, twice the weight let fresh
  but off-topic articles in, and no freshness at all lost 3 points.
- **"Now" is the end of the snapshot** (28 December, 14:00 UTC), not the real time: the data is frozen.
- **Half the bonus for a doubtful date.** For 36 % of the articles, we only know when GDELT saw the page: about
  2 hours late for a fresh article, wrong for an old page seen again.
- **One result per site,** so that a network of sites cannot fill the page.

## What could be better

- **Freshness can win over the event asked for:** `india coal mine blast` now puts a more recent blast first.
  The bonus could depend on the query.
- **Outlet authority:** the engine does not know that the BBC or Reuters carry more weight than a local site.
  A score per outlet, built in the pipeline, would let the ranking use it.
- **A larger cross-encoder:** in an early trial, `bge-reranker-base` (1 GB) helped mostly on paraphrases,
  for 650 ms a search.
