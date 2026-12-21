# 04 · Ranking

Ranking takes the merged candidates from Retrieval and returns the 5 results of `/search`.

## Steps

1. **Relevance first.** Each candidate starts from its RRF score ([Retrieval](03-retrieval.md)).
2. **Two small boosts**, never strong enough to put a less relevant article first:
   - **recency:** the newer the article within the week, the larger the bonus; an article published
     before the week gets none;
   - **story size:** the more copies the story has (`cluster_size`), the larger the bonus, on a log
     scale so that a story with 80 copies does not crush the rest.
3. **One article per story.** Copies of the same dispatch share a `cluster_id`: only the best-scored
   copy is kept.
4. **One article per site.** At most one result per domain in the top 5, so that one network of
   sites cannot fill it.
5. **Top 5.** Each result gives `title`, `url`, `source` (the outlet name, else the domain) and
   `published_at`. If fewer than 5 remain, fewer are returned.

**How the boosts combine.** `score = RRF × (1 + w_recency × recency + w_size × log(cluster_size))`,
with `recency` between 0 and 1 over the week. The two weights are set on the evaluation set, with a
cap so that relevance stays first.

**Why recency stays small.** Over one week every article is recent, so its effect is weak and hard
to measure; the repo README says so. In production, with a deeper history, it would matter more.

## Decisions

Statuses are defined in the [README](README.md).

| # | Decision | Status |
|---|---|---|
| RA1 | Relevance is the RRF score from Retrieval | Decided |
| RA2 | One article per story, the best-scored copy | Decided (Sourcing S9) |
| RA3 | A small recency boost | Decided |
| RA4 | A small story-size boost | Decided |
| RA5 | At most one article per domain in the top 5 | Decided |
| RA6 | Boosts multiply the RRF score; weights set on the evaluation set, capped | Proposed |
