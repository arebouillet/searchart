from datetime import UTC, datetime, timedelta

import polars as pl

from searchart.fetch import stamp
from searchart.gold import gold_slot
from searchart.silver import SCHEMA

T0 = datetime(2026, 12, 12, 0, 0, tzinfo=UTC)
TITLE = "micron earnings test tech fueled stock market rally"


def write_silver(data_dir, t, articles):
    """articles: (url_norm, title_key) pairs, all seen in slot t."""
    rows = [
        {"url_norm": u, "url": f"https://{u}", "domain": u.split("/")[0], "outlet_name": "", "title": k,
         "title_key": k, "description": "", "published_at": t, "names": [], "persons": [],
         "organizations": [], "locations": [], "first_seen_at": t}
        for u, k in articles
    ]
    path = data_dir / "silver" / f"{stamp(t)}.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(rows, schema=SCHEMA).write_parquet(path)


def gold_rows(data_dir, t):
    return {r["url_norm"]: r for r in pl.read_parquet(data_dir / "gold" / f"{stamp(t)}.parquet").to_dicts()}


def test_copies_of_the_same_dispatch_share_the_first_copy_as_story(tmp_path):
    t1 = T0 + timedelta(minutes=15)
    write_silver(tmp_path, T0, [("cnbc.com/a", TITLE)])
    write_silver(tmp_path, t1, [("yahoo.com/b", TITLE), ("msn.com/c", TITLE)])

    gold_slot(T0, tmp_path)
    stats = gold_slot(t1, tmp_path)

    first, later = gold_rows(tmp_path, T0), gold_rows(tmp_path, t1)
    assert first["cnbc.com/a"]["cluster_id"] == "cnbc.com/a"
    assert first["cnbc.com/a"]["cluster_size"] == 1
    assert later["yahoo.com/b"]["cluster_id"] == "cnbc.com/a"
    assert later["msn.com/c"]["cluster_size"] == 3
    assert stats["copies"] == 2


def test_a_copy_seen_more_than_72_hours_after_the_first_one_opens_a_new_story(tmp_path):
    late = T0 + timedelta(hours=72, minutes=15)
    write_silver(tmp_path, T0, [("cnbc.com/a", TITLE)])
    write_silver(tmp_path, late, [("yahoo.com/b", TITLE)])

    gold_slot(T0, tmp_path)
    gold_slot(late, tmp_path)

    row = gold_rows(tmp_path, late)["yahoo.com/b"]
    assert row["cluster_id"] == "yahoo.com/b"
    assert row["cluster_size"] == 1


def test_short_titles_are_never_grouped(tmp_path):
    write_silver(tmp_path, T0, [("a.com/1", "live updates"), ("b.com/2", "live updates")])

    gold_slot(T0, tmp_path)

    rows = gold_rows(tmp_path, T0)
    assert rows["a.com/1"]["cluster_id"] == "a.com/1"
    assert rows["b.com/2"]["cluster_id"] == "b.com/2"


def test_a_url_seen_again_in_a_later_slot_is_ignored(tmp_path):
    t1 = T0 + timedelta(minutes=15)
    write_silver(tmp_path, T0, [("cnbc.com/a", TITLE)])
    write_silver(tmp_path, t1, [("cnbc.com/a", TITLE), ("yahoo.com/b", "another story entirely, long enough")])

    gold_slot(T0, tmp_path)
    stats = gold_slot(t1, tmp_path)

    assert set(gold_rows(tmp_path, t1)) == {"yahoo.com/b"}
    assert stats["seen_again"] == 1


def test_rerunning_a_processed_slot_changes_nothing(tmp_path):
    t1 = T0 + timedelta(minutes=15)
    write_silver(tmp_path, T0, [("cnbc.com/a", TITLE)])
    write_silver(tmp_path, t1, [("yahoo.com/b", TITLE)])
    gold_slot(T0, tmp_path)
    gold_slot(t1, tmp_path)

    again = gold_slot(t1, tmp_path)

    assert again["skipped"] is True
    assert gold_rows(tmp_path, t1)["yahoo.com/b"]["cluster_size"] == 2
