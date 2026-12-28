[← README](../README.md) · [Setup](setup.md) · [Usage](usage.md) · [Sourcing](01-sourcing.md) · [Storage](02-storage.md) · [Retrieval](03-retrieval.md) · **Ranking** · [Evaluation](05-evaluation.md) · [Appendix](appendix.md)

# 4. Ranking

> Read the 50 candidates closely, put the relevant and fresh ones first, and never show two copies of a
> story.

Code: `rerank.py` and `search.py` (`_rerank`, `_rank`), in `src/searchart/`.

## How it works

```mermaid
flowchart LR
    C["50 candidates"] --> X["<b>Cross-encoder</b><br/>relevance,<br/>0 to 1"]
    X --> B["<b>Boosts</b><br/>freshness,<br/>story size"]
    B --> D["<b>One per story,<br/>one per site</b>"]
    D --> T["5 articles"]
```

**1. The cross-encoder gives the relevance.** Retrieval never reads the query and an article
together. The cross-encoder does, with the article's title and description (not its names), so it can tell an article on the *Transnistria
presidential election* from one on troops near Transnistria. It is far too slow for a million articles, but
fine for 50: about 200 ms on a laptop CPU. The model, `ms-marco-MiniLM-L-6`, is small (90 MB) and only
gives a score: it is not an LLM.

**2. Two boosts adjust it.**

```
score = relevance × (1 + freshness + 0.05 × ln(story size))
```

- **Freshness** is 1 for an article published now, 0.5 if it is 2 days old, 0.09 if it is a week old. It can
  double a score.
- **Story size** is a small push for stories that many sites republished: it adds 0.32 for 600 copies.

**3. Duplicates go.** From the best score down, an article is skipped if its story or its site is
already in the results.

## Choices

- **A cross-encoder over both searches.** This is the step that helps most. Out of the 5 articles shown, how many are
  relevant, without and with it, on [53 test queries](05-evaluation.md):

  | Type of query | Example | Without | ✅ **With** |
  |---|---|--:|--:|
  | **entity**: a name | `howard lutnick` | 80 % | **98 %** |
  | **keywords**: a few words | `french riots` | 82 % | **88 %** |
  | **question** | `who won the mls cup?` | 95 % | **98 %** |
  | **broad**: a theme | `russia ukraine war` | 85 % | **90 %** |
  | **paraphrase**: other words than the article's | `senators grill cabinet official over advanced chips reaching beijing` | 53 % | **60 %** |
  | **All** | | **78 %** | **87 %** |

  **What it changes for `howard lutnick`:** the first 3 results, without and with it.

  | | Without | ✅ **With** |
  |--:|---|---|
  | 1 | Howard Lutnick had a rough week before Congress. What did his testimony reveal? | Analysis: Howard Lutnick shifts from brash New York financier to victim during Senate testimony |
  | 2 | ❌ Howard Lutnick (@howardlutnick), *a profile page* | Howard Lutnick had a rough week before Congress. What did his testimony reveal? |
  | 3 | ❌ Howard Lutnick – PolitiFact, *a profile page* | Howard Lutnick gives Nvidia stock investors a reason to cheer |

  It is not always right: it improves 20 queries of the 53, changes nothing for 27 and makes 6 worse.

  It costs about 200 ms: a search takes 300 ms instead of 100. Remove `[rerank]` from `searchart.toml` to turn it
  off.
- **Freshness weighs a lot,** because this is a news engine. Tried while tuning, twice the weight let fresh
  but off-topic articles in, and removing it did no better.
- **"Now" is the end of the snapshot** (28 December, 14:00 UTC), not the real time: the data is frozen.
- **Half the bonus for a doubtful date.** For 36 % of the articles, we only know when GDELT saw the page: about
  2 hours late for a fresh article, wrong for an old page seen again.
- **One result per site,** so that a single site cannot fill the page.

## What could be better

- **Freshness can win over the event asked for:** `india coal mine blast` now puts a more recent blast first.
  The bonus could depend on the query.
- **Dates in the future:** 127 articles are dated after the end of the snapshot, up to 2028, and get the full
  freshness bonus. Sourcing should fall back on the time GDELT saw them.
- **Outlet authority:** today Reuters and an unknown local site weigh the same. A score per outlet, built in the
  pipeline, would be one more boost in the formula. It could come from a public list of popular sites, or from our
  own data: an outlet that others often republish is probably an original source.
- **A fake-news filter:** push down or remove unreliable articles. Two signals to start with: a public list of
  unreliable sites, and whether independent outlets report the same event. A title and a description are not enough to
  tell what is true, so it should lower a score or show a warning before it removes anything.
- **A larger cross-encoder:** in an early trial, `bge-reranker-base` (1 GB) helped mostly on paraphrases,
  for 650 ms a search.
