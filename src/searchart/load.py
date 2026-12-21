"""Storage: load gold into data_dir/searchart.db, one 15-minute batch per transaction.

Insert only: a document already loaded is never rewritten, so that its id, its full-text entry and
its vector stay in step. Only the size of a story moves, in `clusters`.
"""

import logging
import sqlite3
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import polars as pl

from searchart.embed import Embedder, doc_text
from searchart.fetch import SLOT, slots, stamp

log = logging.getLogger("searchart.load")

SCHEMA_VERSION = "1"
SOURCE = "GDELT Article List + GKG 2.1, English articles"

DOC_COLUMNS = (
    "url_norm", "url", "domain", "outlet_name", "title", "description", "names", "persons", "organizations",
    "locations", "published_at", "published_at_source", "first_seen_at", "cluster_id",
)

DDL = f"""
CREATE TABLE IF NOT EXISTS docs (
    id INTEGER PRIMARY KEY,
    url_norm TEXT NOT NULL UNIQUE,
    {", ".join(f"{c} TEXT" for c in DOC_COLUMNS[1:])}
);
CREATE INDEX IF NOT EXISTS docs_cluster_id ON docs (cluster_id);
-- Full-text index on three fields (FTS5 finds the matches, its bm25() ranks them). It reads the
-- text from docs, and the trigger fills it on insert.
CREATE VIRTUAL TABLE IF NOT EXISTS docs_fts USING fts5 (
    title, description, names, content = 'docs', content_rowid = 'id', tokenize = 'porter unicode61'
);
CREATE TRIGGER IF NOT EXISTS docs_to_fts AFTER INSERT ON docs BEGIN
    INSERT INTO docs_fts (rowid, title, description, names) VALUES (new.id, new.title, new.description, new.names);
END;
CREATE TABLE IF NOT EXISTS clusters (cluster_id TEXT PRIMARY KEY, size INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS vectors (id INTEGER PRIMARY KEY, v BLOB NOT NULL);  -- id = docs.id, v = int8 x dim
CREATE TABLE IF NOT EXISTS snapshot_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS batches (slot TEXT PRIMARY KEY, docs INTEGER NOT NULL);  -- the gold slots loaded
"""

INSERT_DOC = (f"INSERT INTO docs ({', '.join(DOC_COLUMNS)}) VALUES ({', '.join('?' * len(DOC_COLUMNS))}) "
              "ON CONFLICT (url_norm) DO NOTHING RETURNING id")
UPSERT_CLUSTER = ("INSERT INTO clusters VALUES (?, ?) "
                  "ON CONFLICT (cluster_id) DO UPDATE SET size = max(size, excluded.size)")
UPSERT_META = "INSERT INTO snapshot_meta VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value"


def load_window(start: datetime, end: datetime, data_dir: Path, embedder: Embedder) -> dict:
    """Load every slot of [start, end) that has a gold file and is not loaded yet; return the totals."""
    path = Path(data_dir) / "searchart.db"
    con = sqlite3.connect(path)
    con.executescript(DDL)
    _check_model(con, embedder, path)
    done = {slot for (slot,) in con.execute("SELECT slot FROM batches")}
    todo = list(slots(start, end))
    n_done = sum(stamp(t) in done for t in todo)
    log.info("%d slots, %d already loaded, %d to load", len(todo), n_done, len(todo) - n_done)

    missing, skipped, documents, day = [], 0, 0, Counter()
    for t in todo:
        slot, gold = stamp(t), Path(data_dir) / "gold" / f"{stamp(t)}.parquet"
        if slot in done:
            skipped += 1
        elif not gold.exists():
            missing.append(slot)
        else:
            n = _load_slot(con, slot, pl.read_parquet(gold), embedder)
            documents += n
            day.update({"slots": 1, "documents": n})
        if day and (t == todo[-1] or (t + SLOT).date() != t.date()):
            log.info("%s: %d slots, %d documents loaded", t.date(), day["slots"], day["documents"])
            day = Counter()

    _record_window(con)
    con.close()
    return {"slots": len(todo), "skipped": skipped, "documents": documents, "missing": missing}


def load_batch(con: sqlite3.Connection, slot: str, rows: list[dict], vectors: np.ndarray) -> int:
    """One transaction: the new documents with their int8 vectors, the story sizes, the batch mark.
    Loading the same rows again changes nothing. Returns the number of documents inserted."""
    inserted = 0
    with con:
        for row, v in zip(rows, vectors):
            new = con.execute(INSERT_DOC, [_sql(row[c]) for c in DOC_COLUMNS]).fetchall()
            if new:
                con.execute("INSERT INTO vectors VALUES (?, ?)", (new[0][0], v.tobytes()))
                inserted += 1
            con.execute(UPSERT_CLUSTER, (row["cluster_id"], row["cluster_size"]))
        con.execute("INSERT INTO batches VALUES (?, ?)", (slot, inserted))
    return inserted


def _load_slot(con: sqlite3.Connection, slot: str, gold: pl.DataFrame, embedder: Embedder) -> int:
    vectors = np.zeros((0, embedder.dim), dtype=np.int8)
    if gold.height:
        floats = embedder.encode([doc_text(t, d) for t, d in zip(gold["title"], gold["description"])])
        vectors = np.clip(np.rint(floats * _int8_scale(con, floats)), -127, 127).astype(np.int8)
    return load_batch(con, slot, gold.to_dicts(), vectors)


def _int8_scale(con: sqlite3.Connection, floats: np.ndarray) -> float:
    """127 / the largest value of the first batch, kept in snapshot_meta; later values beyond it are clipped."""
    row = con.execute("SELECT value FROM snapshot_meta WHERE key = 'int8_scale'").fetchone()
    if row:
        return float(row[0])
    scale = 127 / float(np.abs(floats).max())
    with con:
        con.execute(UPSERT_META, ("int8_scale", repr(scale)))
    return scale


def _check_model(con: sqlite3.Connection, embedder: Embedder, path: Path) -> None:
    meta = dict(con.execute("SELECT key, value FROM snapshot_meta"))
    built = meta.get("embedding_model"), meta.get("embedding_revision")
    if built == (None, None):
        with con:
            con.executemany(UPSERT_META, [
                ("source", SOURCE), ("schema_version", SCHEMA_VERSION), ("embedding_model", embedder.model),
                ("embedding_revision", embedder.revision), ("embedding_dim", str(embedder.dim)),
            ])
    elif built != (embedder.model, embedder.revision):
        raise SystemExit(f"{path} holds vectors from {built[0]}@{built[1]}, not {embedder.model}@{embedder.revision}: "
                         f"delete it to rebuild it with the new model")


def _record_window(con: sqlite3.Connection) -> None:
    first, last = con.execute("SELECT min(slot), max(slot) FROM batches").fetchone()
    if first:
        with con:
            con.executemany(UPSERT_META, [
                ("window_start", _sql(_parse_stamp(first))), ("window_end", _sql(_parse_stamp(last) + SLOT)),
            ])


def _parse_stamp(slot: str) -> datetime:
    return datetime.strptime(slot, "%Y%m%d%H%M%S").replace(tzinfo=UTC)


def _sql(value):
    """Times as ISO 8601 text in UTC, lists of names as one text joined by '; '."""
    if isinstance(value, datetime):
        return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    if isinstance(value, list):
        return "; ".join(value)
    return value
