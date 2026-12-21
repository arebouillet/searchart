import hashlib
import json
import sqlite3
from datetime import timedelta

import pytest

from searchart.load import load_window
from searchart.snapshot import download_snapshot, make_snapshot
from test_load import T0, T1, FakeModel, gold_row, write_gold

REPO, TAG = "owner/searchart", "snapshot-x"
RELEASE_URL = f"https://api.github.com/repos/{REPO}/releases/tags/{TAG}"


def built(data_dir):
    """A data dir after `make build`: two gold slots and the search database."""
    write_gold(data_dir, T0, [gold_row("cnbc.com/a", "Nvidia shares rise")])
    write_gold(data_dir, T1, [gold_row("bbc.co.uk/b", "Floods hit Valencia")])
    load_window(T0, T1 + timedelta(minutes=15), data_dir, FakeModel().embedder)
    (data_dir / "gold" / "state.db").write_bytes(b"dedup state")
    return data_dir


class FakeRelease:
    """Serves the files of data/snapshot/ the way the GitHub API serves release assets."""

    def __init__(self, snapshot_dir, tamper=None):
        self.files = {f"https://api.github.com/assets/{p.name}": p.read_bytes() for p in snapshot_dir.iterdir()}
        if tamper:
            url = f"https://api.github.com/assets/{tamper}"
            self.files[url] = self.files[url][:-1] + b"!"
        self.requested = []

    def open_url(self, url, accept):
        self.requested.append(url)
        if url == RELEASE_URL:
            body = json.dumps({"assets": [{"name": u.rsplit("/", 1)[1], "url": u, "size": len(b)}
                                          for u, b in self.files.items()]}).encode()
        else:
            body = self.files[url]
        yield from (body[i:i + 1000] for i in range(0, len(body), 1000))


def test_make_snapshot_writes_the_compressed_files_and_their_checksums(tmp_path):
    built(tmp_path)

    make_snapshot(tmp_path)

    out = tmp_path / "snapshot"
    assert sorted(p.name for p in out.iterdir()) == ["SHA256SUMS", "gold.tar.zst", "searchart.db.zst"]
    sums = dict(line.split()[::-1] for line in (out / "SHA256SUMS").read_text().splitlines())
    assert sums == {name: hashlib.sha256((out / name).read_bytes()).hexdigest()
                    for name in ("gold.tar.zst", "searchart.db.zst")}


def test_a_snapshot_downloaded_from_the_release_gives_back_the_database_and_gold(tmp_path, caplog):
    caplog.set_level("INFO", logger="searchart")
    make_snapshot(built(tmp_path / "maintainer"))
    release = FakeRelease(tmp_path / "maintainer" / "snapshot")
    reviewer = tmp_path / "reviewer"

    download_snapshot(REPO, TAG, reviewer, release.open_url)

    con = sqlite3.connect(reviewer / "searchart.db")
    assert con.execute("SELECT url_norm FROM docs ORDER BY id").fetchall() == [("cnbc.com/a",), ("bbc.co.uk/b",)]
    assert con.execute("SELECT count(*) FROM docs_fts WHERE docs_fts MATCH 'valencia'").fetchone() == (1,)
    assert sorted(p.name for p in (reviewer / "gold").iterdir()) == [
        "20261212000000.parquet", "20261212001500.parquet", "state.db"]
    assert sorted(p.name for p in reviewer.iterdir()) == ["gold", "searchart.db"]
    assert "searchart.db.zst: checksum OK, unpacked" in caplog.text


def test_a_corrupted_download_is_refused_and_leaves_nothing_behind(tmp_path):
    make_snapshot(built(tmp_path / "maintainer"))
    release = FakeRelease(tmp_path / "maintainer" / "snapshot", tamper="searchart.db.zst")
    reviewer = tmp_path / "reviewer"

    with pytest.raises(SystemExit, match="searchart.db.zst"):
        download_snapshot(REPO, TAG, reviewer, release.open_url)

    assert not (reviewer / "searchart.db").exists()
    assert not list(reviewer.glob("*.part"))


def test_data_already_there_is_not_downloaded_again(tmp_path):
    make_snapshot(built(tmp_path / "maintainer"))
    release = FakeRelease(tmp_path / "maintainer" / "snapshot")
    reviewer = tmp_path / "reviewer"
    download_snapshot(REPO, TAG, reviewer, release.open_url)
    release.requested.clear()

    report = download_snapshot(REPO, TAG, reviewer, release.open_url)

    assert release.requested == []
    assert report["downloaded"] == []
