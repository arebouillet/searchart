# 04 · Ranking

> **Work in progress.** This page lists the candidate signals.

Ranking orders the candidates from Retrieval, collapses duplicates and keeps the top 5.

## Candidate signals

| Signal | Source | What we know |
|---|---|---|
| Text relevance | Retrieval scores | The base signal |
| Recency | `published_at` | Decided as a signal. Over a one-week window it will be weak and hard to measure, and the README will say so |
| Story size | `cluster_size` from dedup | Proposed: the number of outlets covering a story as a sign of importance |
| One result per story | `cluster_id` | Proposed. In the spike, syndicated copies filled the top 5 (12 identical titles over 13 queries) until they were merged |
| Source diversity | `domain` | Proposed: avoid one network filling the top 5 (`iheart.com` alone makes 7 % of GKG rows) |
| Stale and noisy pages | `is_stale`, blocklist | Proposed: demote rather than drop |

## Work in progress

- **How signals combine,** and how they are tuned on the evaluation set.
- **Tie-breaking.**
- **Whether to expose `cluster_size`** in the API.
