"""The published snapshot: the search database and gold, compressed, with their checksums.

`searchart snapshot` writes them into data_dir/snapshot/ for a GitHub Release. `searchart download`
(run by `make build-from-snapshot`) fetches them from the Release, checks them and unpacks them into data_dir.
"""

import hashlib
import json
import logging
import os
import shutil
import sqlite3
import subprocess
import tarfile
from collections.abc import Callable, Iterator
from compression import zstd
from pathlib import Path

log = logging.getLogger("searchart.snapshot")

DB, GOLD, SUMS = "searchart.db.zst", "gold.tar.zst", "SHA256SUMS"
ZSTD: dict[int, int] = {zstd.CompressionParameter.compression_level: 9, zstd.CompressionParameter.nb_workers: 8}
API = "https://api.github.com"

OpenUrl = Callable[[str, str], Iterator[bytes]]  # (url, Accept header) -> the body, in chunks


def make_snapshot(data_dir: Path) -> dict:
    """Write data_dir/snapshot/: searchart.db compacted then compressed, gold as a tar, SHA256SUMS."""
    data_dir, out = Path(data_dir), Path(data_dir) / "snapshot"
    out.mkdir(parents=True, exist_ok=True)
    compact = out / "searchart.db"
    compact.unlink(missing_ok=True)
    con = sqlite3.connect(data_dir / "searchart.db")
    with con:
        con.execute("INSERT INTO docs_fts (docs_fts) VALUES ('optimize')")  # merge the full-text index segments
    con.execute("VACUUM INTO ?", (str(compact),))  # one compact file, no free pages, no journal
    con.close()
    with open(compact, "rb") as f, zstd.open(out / DB, "wb", options=ZSTD) as z:
        shutil.copyfileobj(f, z, 1 << 20)
    compact.unlink()
    with tarfile.open(out / GOLD, "w:zst", options=ZSTD) as tar:
        for path in sorted((data_dir / "gold").glob("*.parquet")) + [data_dir / "gold" / "state.db"]:
            tar.add(path, arcname=f"gold/{path.name}")
    sums = {name: _sha256(out / name) for name in (DB, GOLD)}
    (out / SUMS).write_text("".join(f"{digest}  {name}\n" for name, digest in sums.items()))
    return {name: (out / name).stat().st_size for name in (DB, GOLD)}


def download_snapshot(repo: str, tag: str, data_dir: Path, open_url: OpenUrl) -> dict:
    """Fetch the Release assets that data_dir lacks, check their checksums, then unpack them.
    A file that fails its checksum is deleted, and nothing of it is unpacked."""
    data_dir = Path(data_dir)
    todo = [name for name, target in ((DB, data_dir / "searchart.db"), (GOLD, data_dir / "gold"))
            if not target.exists()]
    if not todo:
        return {"downloaded": []}
    data_dir.mkdir(parents=True, exist_ok=True)
    release = json.loads(b"".join(open_url(f"{API}/repos/{repo}/releases/tags/{tag}", "application/json")))
    assets = {a["name"]: a for a in release["assets"]}
    sums_text = b"".join(open_url(assets[SUMS]["url"], "application/octet-stream")).decode()
    sums = {name: digest for digest, name in (line.split() for line in sums_text.splitlines())}
    for name in todo:
        part = data_dir / f"{name}.part"
        if _download(open_url, assets[name], part) != sums[name]:
            part.unlink()
            raise SystemExit(f"{name}: the checksum does not match {SUMS}; run `make build-from-snapshot` again")
        _unpack(part, data_dir) if name == GOLD else _decompress(part, data_dir / "searchart.db")
        part.unlink()
        log.info("%s: checksum OK, unpacked", name)
    return {"downloaded": todo}


def github_open(token: str | None) -> OpenUrl:
    """GET on the GitHub API, streamed. The token is needed only while the repo is private."""
    import requests

    session = requests.Session()
    if token:
        session.headers["Authorization"] = f"Bearer {token}"  # requests drops it on the redirect to storage

    def open_url(url: str, accept: str) -> Iterator[bytes]:
        with session.get(url, headers={"Accept": accept}, stream=True, timeout=60) as r:
            if r.status_code == 404:
                raise SystemExit(f"{url}: not found. If the repo is private, log in with `gh auth login` "
                                 "or set GITHUB_TOKEN")
            r.raise_for_status()
            yield from r.iter_content(1 << 20)

    return open_url


def github_token() -> str | None:
    """GITHUB_TOKEN, else the token of the GitHub CLI when it is installed and logged in."""
    if os.environ.get("GITHUB_TOKEN"):
        return os.environ["GITHUB_TOKEN"]
    if shutil.which("gh"):
        r = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True)
        return r.stdout.strip() or None
    return None


def _download(open_url: OpenUrl, asset: dict, part: Path) -> str:
    sha, done, step = hashlib.sha256(), 0, 10
    log.info("%s: downloading %.0f MiB", asset["name"], asset["size"] / 2**20)
    with open(part, "wb") as f:
        for chunk in open_url(asset["url"], "application/octet-stream"):
            f.write(chunk)
            sha.update(chunk)
            done += len(chunk)
            if asset["size"] and 100 * done / asset["size"] >= step and step < 100:
                log.info("%s: %d%%", asset["name"], 100 * done // asset["size"])
                step = 10 * (100 * done // asset["size"] // 10 + 1)
    return sha.hexdigest()


def _decompress(part: Path, db: Path) -> None:
    tmp = db.with_name(db.name + ".tmp")
    with zstd.open(part, "rb") as z, open(tmp, "wb") as f:
        shutil.copyfileobj(z, f, 1 << 20)
    tmp.replace(db)


def _unpack(part: Path, data_dir: Path) -> None:
    tmp = data_dir / "gold.tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    with tarfile.open(part, "r:zst") as tar:
        tar.extractall(tmp, filter="data")
    (tmp / "gold").replace(data_dir / "gold")
    tmp.rmdir()


def _sha256(path: Path) -> str:
    sha = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            sha.update(chunk)
    return sha.hexdigest()
