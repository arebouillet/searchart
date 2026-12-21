"""Gold: group the copies of the same dispatch into stories, one silver slot at a time.

Stateful: slots must run in time order. The state lives in data_dir/gold/state.db: the URLs
already seen, the stories opened in the last 72 hours and the slots already processed.
"""

import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import polars as pl

from searchart.fetch import stamp
from searchart.silver import SCHEMA

WINDOW = timedelta(hours=72)  # copies join a story within 72 h of its first copy
MIN_TITLE = 25  # shorter titles ("Live updates") are too generic to group on

GOLD_SCHEMA = SCHEMA | {"cluster_id": pl.String, "cluster_size": pl.Int64}


def gold_slot(t: datetime, data_dir: Path) -> dict:
    """Write data_dir/gold/<t>.parquet: the slot's new documents, each with its story id and the
    story's size so far. A slot already processed is skipped."""
    gold_dir = Path(data_dir) / "gold"
    gold_dir.mkdir(parents=True, exist_ok=True)
    con = _state(gold_dir / "state.db")
    slot = stamp(t)
    if con.execute("SELECT 1 FROM processed WHERE slot = ?", (slot,)).fetchone():
        return {"slot": slot, "skipped": True}

    now = int(t.timestamp())
    con.execute("DELETE FROM stories WHERE created_at < ?", (now - int(WINDOW.total_seconds()),))
    rows, seen_again, copies = [], 0, 0
    for row in pl.read_parquet(Path(data_dir) / "silver" / f"{slot}.parquet").to_dicts():
        if con.execute("INSERT OR IGNORE INTO seen_urls VALUES (?)", (row["url_norm"],)).rowcount == 0:
            seen_again += 1
            continue
        row["cluster_id"], row["cluster_size"] = row["url_norm"], 1
        key = row["title_key"]
        if len(key) >= MIN_TITLE:
            story = con.execute("SELECT cluster_id, size FROM stories WHERE title_key = ?", (key,)).fetchone()
            if story:
                row["cluster_id"], row["cluster_size"] = story[0], story[1] + 1
                copies += 1
                con.execute("UPDATE stories SET size = size + 1 WHERE title_key = ?", (key,))
            else:
                con.execute("INSERT INTO stories VALUES (?, ?, ?, 1)", (key, row["url_norm"], now))
        rows.append(row)

    out = gold_dir / f"{slot}.parquet"
    tmp = out.with_name(out.name + ".tmp")
    pl.DataFrame(rows, schema=GOLD_SCHEMA).write_parquet(tmp)
    tmp.replace(out)
    con.execute("INSERT INTO processed VALUES (?)", (slot,))
    con.commit()  # the state moves on only once the gold file is written
    con.close()
    return {"slot": slot, "skipped": False, "documents": len(rows), "copies": copies, "seen_again": seen_again}


def processed_slots(data_dir: Path) -> set[str]:
    path = Path(data_dir) / "gold" / "state.db"
    if not path.exists():
        return set()
    con = _state(path)
    done = {slot for (slot,) in con.execute("SELECT slot FROM processed")}
    con.close()
    return done


def _state(path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(path)
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS processed (slot TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS seen_urls (url_norm TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS stories (
            title_key TEXT PRIMARY KEY, cluster_id TEXT, created_at INTEGER, size INTEGER
        );
        """
    )
    return con
