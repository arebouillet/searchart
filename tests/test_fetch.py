import base64
import hashlib
import json
from datetime import UTC, datetime, timedelta

import pytest

from searchart.fetch import BASE_URL, FetchError, Response, ingest_slot, slot_urls, slots

T = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)


def ok(content: bytes) -> Response:
    md5 = base64.b64encode(hashlib.md5(content).digest()).decode()
    return Response(status=200, content=content, md5=md5)


NOT_FOUND = Response(status=404, content=b"", md5=None)


class FakeGdelt:
    """Serves a fixed set of files by URL; every other URL answers 404."""

    def __init__(self, files: dict[str, Response]):
        self.files = files
        self.calls: list[str] = []

    def __call__(self, url: str) -> Response:
        self.calls.append(url)
        return self.files.get(url, NOT_FOUND)


def test_slots_cover_the_window_every_15_minutes():
    start = datetime(2026, 12, 12, tzinfo=UTC)
    end = datetime(2026, 12, 19, tzinfo=UTC)

    got = list(slots(start, end))

    assert len(got) == 7 * 96
    assert got[0] == start
    assert got[-1] == datetime(2026, 12, 18, 23, 45, tzinfo=UTC)


def test_slot_urls_pair_the_slot_minutes_with_the_gkg_file_stamped_at_its_end():
    gal, gkg = slot_urls(T)

    assert gal[0] == f"{BASE_URL}/gdeltv3/gal/20261218120000.gal.json.gz"
    assert gal[-1] == f"{BASE_URL}/gdeltv3/gal/20261218121400.gal.json.gz"
    assert len(gal) == 15
    assert gkg == f"{BASE_URL}/gdeltv2/20261218121500.gkg.csv.zip"


def test_ingest_slot_keeps_the_files_found_and_records_the_absent_minutes(tmp_path):
    gal, gkg = slot_urls(T)
    gdelt = FakeGdelt({gal[1]: ok(b"gal-12:01"), gal[2]: ok(b"gal-12:02"), gkg: ok(b"gkg-12:15")})

    manifest = ingest_slot(T, tmp_path, get=gdelt)

    slot_dir = tmp_path / "bronze" / "20261218120000"
    assert (slot_dir / "gal" / "20261218120100.gal.json.gz").read_bytes() == b"gal-12:01"
    assert (slot_dir / "gal" / "20261218120200.gal.json.gz").read_bytes() == b"gal-12:02"
    assert (slot_dir / "gkg" / "20261218121500.gkg.csv.zip").read_bytes() == b"gkg-12:15"
    assert manifest["gal_files"] == ["20261218120100.gal.json.gz", "20261218120200.gal.json.gz"]
    assert manifest["gkg_file"] == "20261218121500.gkg.csv.zip"
    assert json.loads((slot_dir / "manifest.json").read_text()) == manifest


def test_ingest_slot_records_a_missing_gkg_file_without_failing(tmp_path):
    gal, _ = slot_urls(T)
    gdelt = FakeGdelt({gal[1]: ok(b"gal-12:01")})

    manifest = ingest_slot(T, tmp_path, get=gdelt)

    assert manifest["gkg_file"] is None
    assert manifest["gal_files"] == ["20261218120100.gal.json.gz"]


def test_ingest_slot_does_nothing_when_the_slot_is_already_complete(tmp_path):
    gal, gkg = slot_urls(T)
    gdelt = FakeGdelt({gal[1]: ok(b"gal-12:01"), gkg: ok(b"gkg-12:15")})
    first = ingest_slot(T, tmp_path, get=gdelt)
    gdelt.calls.clear()

    second = ingest_slot(T, tmp_path, get=gdelt)

    assert gdelt.calls == []
    assert second == first


def test_ingest_slot_rejects_a_file_whose_md5_does_not_match(tmp_path):
    gal, gkg = slot_urls(T)
    corrupt = Response(status=200, content=b"truncated", md5=ok(b"the real file").md5)
    gdelt = FakeGdelt({gal[1]: corrupt, gkg: ok(b"gkg-12:15")})

    with pytest.raises(FetchError, match="md5"):
        ingest_slot(T, tmp_path, get=gdelt)

    slot_dir = tmp_path / "bronze" / "20261218120000"
    assert not (slot_dir / "manifest.json").exists()
    assert not (slot_dir / "gal" / "20261218120100.gal.json.gz").exists()


def test_ingest_slot_fails_on_a_server_error_so_a_rerun_retries_the_slot(tmp_path):
    gal, gkg = slot_urls(T)
    gdelt = FakeGdelt({gal[1]: Response(status=503, content=b"", md5=None), gkg: ok(b"gkg")})

    with pytest.raises(FetchError, match="503"):
        ingest_slot(T, tmp_path, get=gdelt)

    assert not (tmp_path / "bronze" / "20261218120000" / "manifest.json").exists()


def test_fetch_window_reports_complete_failed_and_missing_gkg_slots(tmp_path):
    from searchart.fetch import fetch_window

    t1 = T
    t2 = datetime(2026, 12, 18, 12, 15, tzinfo=UTC)
    t3 = datetime(2026, 12, 18, 12, 30, tzinfo=UTC)
    gal1, gkg1 = slot_urls(t1)
    gal2, _ = slot_urls(t2)
    gal3, gkg3 = slot_urls(t3)
    gdelt = FakeGdelt({
        gal1[1]: ok(b"a"), gkg1: ok(b"b"),
        gal2[1]: ok(b"c"),  # no GKG file for t2
        gal3[1]: Response(status=503, content=b"", md5=None), gkg3: ok(b"d"),
    })

    report = fetch_window(t1, datetime(2026, 12, 18, 12, 45, tzinfo=UTC), tmp_path, get=gdelt, workers=2)

    assert report["slots"] == 3
    assert report["complete"] == 2
    assert report["missing_gkg"] == ["20261218121500"]
    assert [f["slot"] for f in report["failed"]] == ["20261218123000"]
    assert report["gal_files"] == 2
    assert report["gkg_files"] == 1


def test_fetch_window_logs_the_plan_before_downloading(tmp_path, caplog):
    import logging

    from searchart.fetch import fetch_window

    gal, gkg = slot_urls(T)
    ingest_slot(T, tmp_path, get=FakeGdelt({gal[1]: ok(b"a"), gkg: ok(b"b")}))
    caplog.set_level(logging.INFO, logger="searchart")

    fetch_window(T, T + timedelta(minutes=30), tmp_path, get=FakeGdelt({}), workers=1)

    assert "2 slots, 1 already complete, 1 to fetch" in caplog.text
