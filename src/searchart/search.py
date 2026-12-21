"""Retrieval and ranking over searchart.db: two searches merged, re-ranked, then boosts and one
article per story and per site. No LLM at query time.

Retrieval: the full-text index (FTS5 finds the articles with any of the query words, BM25 ranks
them) and the vectors (exact cosine over every article, in RAM), merged by reciprocal rank fusion.
Re-ranking: a small cross-encoder reads the query with each of the first candidates of both
searches and gives its relevance, from 0 to 1. Without a reranker, the relevance is the fusion score.
Ranking: score = relevance x (1 + w_recency x freshness + w_size x ln(story size)).
"""

import math
import re
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from searchart.embed import Embedder
from searchart.rerank import Reranker

# Words too common to help BM25. The vector search still sees the whole query.
STOPWORDS = frozenset("""
a about after all also an and any are as at be been but by can could did do does for from had has have
he her his how i if in into is it its may me might my no not of on or our out over she should so than
that the their them then there these they this those to up was we were what when where which who why
will with would you your
""".split())


@dataclass(frozen=True)
class Settings:
    """Every knob of the search, set in [search] of searchart.toml. V0 values, tuned on the
    evaluation set."""

    candidates: int = 200  # per search, before one article per story and per site
    rrf_k: int = 60
    title_weight: float = 3.0  # BM25 weight of each field
    description_weight: float = 1.0
    names_weight: float = 1.0
    min_similarity: float = 0.2  # below it, a vector candidate is too far from the query
    min_similarity_alone: float = 0.7  # the same when no query word is in the index: gibberish gets nothing
    rerank_from_bm25: int = 10  # the reranker reads these first candidates of each search; the rest are dropped
    rerank_from_vectors: int = 40
    w_recency: float = 1.0
    half_life_hours: float = 48.0
    seen_credit: float = 0.5  # share of the freshness bonus for a date that is only when GDELT saw the page
    w_size: float = 0.05
    results: int = 5


def fts_query(q: str) -> str:
    """The query for FTS5: its words but the stopwords, each one quoted, joined with OR."""
    words = [w for w in re.findall(r"\w+", q.lower()) if w not in STOPWORDS]
    return " OR ".join(f'"{w}"' for w in dict.fromkeys(words))


def freshness(published_at: datetime, source: str, now: datetime, settings: Settings) -> float:
    """1 for an article published now, halved every half-life; a `seen` date gets a share of it."""
    age_hours = max((now - published_at).total_seconds() / 3600, 0.0)
    bonus = 0.5 ** (age_hours / settings.half_life_hours)
    return bonus * settings.seen_credit if source == "seen" else bonus


class Engine:
    """Opens searchart.db read-only and loads its vectors in RAM (float32, 1.8 GiB for 12 to 21 December)."""

    def __init__(self, db_path: Path, embedder: Embedder, settings: Settings, reranker: Reranker | None = None):
        self.con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, check_same_thread=False)
        meta = dict(self.con.execute("SELECT key, value FROM snapshot_meta"))
        built = meta["embedding_model"], meta["embedding_revision"]
        if built != (embedder.model, embedder.revision):
            raise SystemExit(f"{db_path} was embedded with {built[0]}@{built[1]}, not {embedder.model}@"
                             f"{embedder.revision}: the query would not be comparable. Set the snapshot's "
                             "model in searchart.toml, or rebuild the database.")
        self.embedder, self.settings, self.reranker = embedder, settings, reranker
        self.now = _time(meta["window_end"])  # the snapshot is frozen: "now" is the end of its window
        rows = self.con.execute("SELECT id, v FROM vectors ORDER BY id").fetchall()
        ids, blobs = [r[0] for r in rows], b"".join(r[1] for r in rows)
        vectors = np.frombuffer(blobs, dtype=np.int8).reshape(len(ids), int(meta["embedding_dim"]))
        self.vectors = vectors.astype(np.float32)
        self.vectors /= np.maximum(np.linalg.norm(self.vectors, axis=1, keepdims=True), 1e-12)
        self.ids = np.array(ids)

    def search(self, q: str, limit: int | None = None) -> list[dict]:
        """The best articles for q: settings.results of them, or limit."""
        s = self.settings
        lexical = self._bm25(q)
        semantic = self._knn(q, s.min_similarity if lexical else s.min_similarity_alone)
        rrf: dict[int, float] = {}
        for ranked in (lexical, semantic):
            for rank, doc_id in enumerate(ranked, start=1):
                rrf[doc_id] = rrf.get(doc_id, 0.0) + 1 / (s.rrf_k + rank)
        if self.reranker and rrf:
            pool = list(dict.fromkeys(lexical[: s.rerank_from_bm25] + semantic[: s.rerank_from_vectors]))
            return self._rank(self._rerank(q, pool), limit or s.results)
        return self._rank(rrf, limit or s.results)

    def _rerank(self, q: str, top: list[int]) -> dict[int, float]:
        """The reranker's relevance (0 to 1) of each candidate, from its title and description."""
        assert self.reranker
        if not top:
            return {}
        texts = dict(self.con.execute(
            "SELECT id, title || coalesce('. ' || nullif(description, ''), '') FROM docs "
            f"WHERE id IN ({','.join('?' * len(top))})", top))
        logits = self.reranker.score(q, [texts[doc_id] for doc_id in top])
        return {doc_id: float(1 / (1 + np.exp(-logit))) for doc_id, logit in zip(top, logits)}

    def _bm25(self, q: str) -> list[int]:
        match = fts_query(q)
        if not match:
            return []
        s = self.settings
        weights = f"bm25({s.title_weight}, {s.description_weight}, {s.names_weight})"
        rows = self.con.execute("SELECT rowid FROM docs_fts WHERE docs_fts MATCH ? AND rank MATCH ? "
                                "ORDER BY rank LIMIT ?", (match, weights, s.candidates))
        return [doc_id for (doc_id,) in rows]

    def _knn(self, q: str, min_similarity: float) -> list[int]:
        query = self.embedder.encode([q])[0].astype(np.float32)
        query /= max(float(np.linalg.norm(query)), 1e-12)
        similarity = self.vectors @ query
        n = min(self.settings.candidates, len(similarity))
        top = np.argpartition(-similarity, n - 1)[:n] if n else np.array([], dtype=int)
        top = top[np.argsort(-similarity[top])]
        return [int(self.ids[i]) for i in top if similarity[i] >= min_similarity]

    def _rank(self, relevance: dict[int, float], limit: int) -> list[dict]:
        if not relevance:
            return []
        s, marks = self.settings, ",".join("?" * len(relevance))
        rows = self.con.execute(
            "SELECT d.id, d.title, d.url, d.domain, d.outlet_name, d.published_at, d.published_at_source, "
            f"d.cluster_id, c.size FROM docs d JOIN clusters c USING (cluster_id) WHERE d.id IN ({marks})",
            list(relevance))
        scored = []
        for doc_id, title, url, domain, outlet, published_at, source, cluster_id, size in rows:
            boost = (s.w_recency * freshness(_time(published_at), source, self.now, s)
                     + s.w_size * math.log(max(size, 1)))
            scored.append((relevance[doc_id] * (1 + boost), doc_id, title, url, domain, outlet, published_at,
                           cluster_id))
        results, stories, sites = [], set(), set()
        for _, _, title, url, domain, outlet, published_at, cluster_id in sorted(scored, reverse=True):
            if cluster_id in stories or domain in sites:
                continue
            stories.add(cluster_id)
            sites.add(domain)
            results.append({"title": title, "url": url, "source": outlet or domain, "published_at": published_at})
            if len(results) == limit:
                break
        return results


def _time(iso: str) -> datetime:
    return datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
