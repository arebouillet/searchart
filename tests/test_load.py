import sqlite3
from datetime import UTC, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from searchart.embed import Embedder
from searchart.fetch import stamp
from searchart.gold import GOLD_SCHEMA
from searchart.load import load_window

T0 = datetime(2026, 12, 12, 0, 0, tzinfo=UTC)
T1 = T0 + timedelta(minutes=15)


def gold_row(url_norm, title, cluster_size=1, **extra):
    return {
        "url_norm": url_norm, "url": f"https://www.{url_norm}", "domain": url_norm.split("/")[0],
        "outlet_name": "CNBC", "title": title, "title_key": title.lower(), "description": "",
        "published_at": T0, "published_at_source": "gkg", "names": ["Jensen Huang"], "persons": [],
        "organizations": [], "locations": [], "first_seen_at": T0, "cluster_id": url_norm,
        "cluster_size": cluster_size,
    } | extra


def write_gold(data_dir, t, rows):
    path = data_dir / "gold" / f"{stamp(t)}.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(rows, schema=GOLD_SCHEMA).write_parquet(path)


class FakeModel:
    """Embeds each text with the vector given for its first word, and counts the texts it saw."""

    def __init__(self, vectors=None, model="fake-model", revision="r1"):
        self.vectors, self.calls = vectors or {}, []
        self.embedder = Embedder(model=model, revision=revision, dim=4, encode=self.encode)

    def encode(self, texts):
        self.calls.append(list(texts))
        return np.array([self.vectors.get(t.split()[0], [0.1, 0.2, 0.3, 0.4]) for t in texts], dtype=np.float32)


def db(data_dir):
    return sqlite3.connect(data_dir / "searchart.db")


def test_each_gold_document_becomes_searchable_with_bm25_and_gets_a_vector(tmp_path):
    write_gold(tmp_path, T0, [
        gold_row("cnbc.com/a", "Nvidia shares rise after earnings", description="Chips are selling."),
        gold_row("bbc.co.uk/b", "Floods hit Valencia", names=["Valencia"]),
    ])

    load_window(T0, T1, tmp_path, FakeModel().embedder)

    con = db(tmp_path)
    hits = con.execute("SELECT d.url, d.domain, d.names FROM docs_fts f JOIN docs d ON d.id = f.rowid "
                       "WHERE docs_fts MATCH 'nvidia'").fetchall()
    assert hits == [("https://www.cnbc.com/a", "cnbc.com", "Jensen Huang")]
    assert con.execute("SELECT count(*) FROM docs_fts WHERE docs_fts MATCH 'jensen'").fetchone() == (1,)
    assert con.execute("SELECT count(*) FROM docs_fts WHERE docs_fts MATCH 'selling'").fetchone() == (1,)
    assert con.execute("SELECT published_at, first_seen_at FROM docs WHERE url_norm = 'cnbc.com/a'").fetchone() == (
        "2026-12-12T00:00:00Z", "2026-12-12T00:00:00Z")
    assert [len(v) for (v,) in con.execute("SELECT v FROM vectors")] == [4, 4]


def test_the_text_embedded_is_the_title_then_the_description(tmp_path):
    write_gold(tmp_path, T0, [
        gold_row("cnbc.com/a", "Nvidia shares rise", description="Chips are selling."),
        gold_row("bbc.co.uk/b", "Floods hit Valencia", description=None),
    ])
    model = FakeModel()

    load_window(T0, T1, tmp_path, model.embedder)

    assert model.calls == [["Nvidia shares rise. Chips are selling.", "Floods hit Valencia"]]


def test_a_document_already_loaded_is_never_rewritten(tmp_path):
    write_gold(tmp_path, T0, [gold_row("cnbc.com/a", "Nvidia shares rise")])
    write_gold(tmp_path, T1, [gold_row("cnbc.com/a", "Nvidia shares rise, updated")])

    load_window(T0, T1 + timedelta(minutes=15), tmp_path, FakeModel().embedder)

    con = db(tmp_path)
    assert con.execute("SELECT id, title FROM docs").fetchall() == [(1, "Nvidia shares rise")]
    assert con.execute("SELECT count(*) FROM vectors").fetchone() == (1,)
    assert con.execute("SELECT count(*) FROM docs_fts WHERE docs_fts MATCH 'updated'").fetchone() == (0,)


def test_a_story_keeps_the_largest_size_seen(tmp_path):
    write_gold(tmp_path, T0, [gold_row("cnbc.com/a", "Nvidia shares rise")])
    write_gold(tmp_path, T1, [
        gold_row("yahoo.com/b", "Nvidia shares rise", cluster_id="cnbc.com/a", cluster_size=2),
        gold_row("msn.com/c", "Nvidia shares rise", cluster_id="cnbc.com/a", cluster_size=3),
    ])

    load_window(T0, T1 + timedelta(minutes=15), tmp_path, FakeModel().embedder)

    con = db(tmp_path)
    assert con.execute("SELECT cluster_id, size FROM clusters").fetchall() == [("cnbc.com/a", 3)]
    assert con.execute("SELECT count(*) FROM docs WHERE cluster_id = 'cnbc.com/a'").fetchone() == (3,)


def test_vectors_are_stored_in_int8_with_the_scale_fixed_by_the_first_batch(tmp_path):
    write_gold(tmp_path, T0, [gold_row("cnbc.com/a", "first"), gold_row("bbc.co.uk/b", "second")])
    write_gold(tmp_path, T1, [gold_row("msn.com/c", "third")])
    model = FakeModel({"first": [0.5, -0.25, 0.0, 0.1], "second": [0.2, 0.2, 0.2, 0.2],
                       "third": [0.8, -1.0, 0.25, 0.0]})

    load_window(T0, T1 + timedelta(minutes=15), tmp_path, model.embedder)

    con = db(tmp_path)
    scale = float(con.execute("SELECT value FROM snapshot_meta WHERE key = 'int8_scale'").fetchone()[0])
    assert scale == pytest.approx(127 / 0.5)
    vectors = {u: np.frombuffer(v, dtype=np.int8).tolist()
               for u, v in con.execute("SELECT d.url_norm, v.v FROM vectors v JOIN docs d ON d.id = v.id")}
    assert vectors["cnbc.com/a"] == [127, -64, 0, 25]
    assert vectors["msn.com/c"] == [127, -127, 64, 0]  # beyond the scale: clipped


def test_a_second_run_loads_only_the_new_batches_and_records_the_snapshot(tmp_path):
    write_gold(tmp_path, T0, [gold_row("cnbc.com/a", "Nvidia shares rise")])
    load_window(T0, T1, tmp_path, FakeModel().embedder)
    write_gold(tmp_path, T1, [gold_row("msn.com/c", "Floods hit Valencia")])
    model = FakeModel()

    report = load_window(T0, T1 + timedelta(minutes=15), tmp_path, model.embedder)

    assert model.calls == [["Floods hit Valencia"]]
    assert report["slots"] == 2 and report["skipped"] == 1 and report["documents"] == 1
    meta = dict(db(tmp_path).execute("SELECT key, value FROM snapshot_meta"))
    assert meta["window_start"] == "2026-12-12T00:00:00Z"
    assert meta["window_end"] == "2026-12-12T00:30:00Z"
    assert (meta["embedding_model"], meta["embedding_revision"], meta["embedding_dim"]) == ("fake-model", "r1", "4")
    assert meta["source"].startswith("GDELT")


def test_a_slot_without_gold_is_left_for_a_later_run(tmp_path):
    write_gold(tmp_path, T1, [gold_row("msn.com/c", "Floods hit Valencia")])

    report = load_window(T0, T1 + timedelta(minutes=15), tmp_path, FakeModel().embedder)

    assert report["missing"] == [stamp(T0)]
    assert db(tmp_path).execute("SELECT slot FROM batches").fetchall() == [(stamp(T1),)]


def test_loading_refuses_a_database_built_with_another_model(tmp_path):
    write_gold(tmp_path, T0, [gold_row("cnbc.com/a", "Nvidia shares rise")])
    load_window(T0, T1, tmp_path, FakeModel(model="model-a").embedder)
    write_gold(tmp_path, T1, [gold_row("msn.com/c", "Floods hit Valencia")])

    with pytest.raises(SystemExit, match="model-a"):
        load_window(T0, T1 + timedelta(minutes=15), tmp_path, FakeModel(model="model-b").embedder)
