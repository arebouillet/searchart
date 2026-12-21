"""Raw ingestion: download one 15-minute GDELT slot into bronze, untouched."""

import base64
import hashlib
import json
import logging
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

# The Google Cloud Storage mirror: data.gdeltproject.org caches 404s for an hour.
BASE_URL = "https://storage.googleapis.com/data.gdeltproject.org"
SLOT = timedelta(minutes=15)

log = logging.getLogger("searchart.download")


@dataclass(frozen=True)
class Response:
    status: int
    content: bytes
    md5: str | None  # base64 md5 that the server sends in its x-goog-hash header


class FetchError(RuntimeError):
    """A file could not be fetched or verified; the slot stays incomplete."""


Get = Callable[[str], Response]


def stamp(t: datetime) -> str:
    return t.strftime("%Y%m%d%H%M%S")


def slots(start: datetime, end: datetime) -> Iterator[datetime]:
    """Slot starts in [start, end), every 15 minutes."""
    t = start
    while t < end:
        yield t
        t += SLOT


def slot_urls(t: datetime) -> tuple[list[str], str]:
    """The Article List files may sit at any minute of the slot; the slot's GKG file is
    the one stamped at its end."""
    gal = [f"{BASE_URL}/gdeltv3/gal/{stamp(t + timedelta(minutes=m))}.gal.json.gz" for m in range(15)]
    gkg = f"{BASE_URL}/gdeltv2/{stamp(t + SLOT)}.gkg.csv.zip"
    return gal, gkg


def ingest_slot(t: datetime, data_dir: Path, get: Get) -> dict:
    """Download slot `t` into data_dir/bronze/<t>/. Safe to run twice: a complete slot has a
    manifest and is skipped, and files already verified are not downloaded again."""
    slot_dir = Path(data_dir) / "bronze" / stamp(t)
    manifest_path = slot_dir / "manifest.json"
    if manifest_path.exists():
        return json.loads(manifest_path.read_text())

    gal_urls, gkg_url = slot_urls(t)
    gal_files = [name for url in gal_urls if (name := _download(url, slot_dir / "gal", get))]
    gkg_file = _download(gkg_url, slot_dir / "gkg", get)

    manifest = {"slot": stamp(t), "gal_files": gal_files, "gkg_file": gkg_file}
    _write_atomic(manifest_path, json.dumps(manifest, indent=2).encode())
    return manifest


def _download(url: str, dest_dir: Path, get: Get) -> str | None:
    """Return the file name once stored, or None when GDELT has no such file (404)."""
    name = url.rsplit("/", 1)[1]
    if (dest_dir / name).exists():
        return name
    r = get(url)
    if r.status == 404:
        return None
    if r.status != 200:
        raise FetchError(f"{url}: HTTP {r.status}")
    md5 = base64.b64encode(hashlib.md5(r.content).digest()).decode()
    if md5 != r.md5:
        raise FetchError(f"{url}: md5 mismatch (got {md5}, server says {r.md5})")
    _write_atomic(dest_dir / name, r.content)
    return name


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def fetch_window(start: datetime, end: datetime, data_dir: Path, get: Get, workers: int = 8) -> dict:
    """Ingest every slot of [start, end). A failed slot does not stop the others: it is
    reported, and the next run retries it."""

    def one(t: datetime) -> dict:
        try:
            return ingest_slot(t, data_dir, get)
        except FetchError as e:
            return {"slot": stamp(t), "error": str(e)}

    todo = list(slots(start, end))
    complete = sum((Path(data_dir) / "bronze" / stamp(t) / "manifest.json").exists() for t in todo)
    log.info("%d slots, %d already complete, %d to fetch with %d workers",
             len(todo), complete, len(todo) - complete, workers)
    results = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for t, r in zip(todo, pool.map(one, todo)):
            results.append(r)
            if "error" in r:
                log.warning("slot %s failed: %s", r["slot"], r["error"])
            if t == todo[-1] or (t + SLOT).date() != t.date():
                log.info("%s done, %d/%d slots", t.date(), len(results), len(todo))
    done = [r for r in results if "error" not in r]
    return {
        "slots": len(results),
        "complete": len(done),
        "failed": [r for r in results if "error" in r],
        "missing_gkg": [r["slot"] for r in done if r["gkg_file"] is None],
        "gal_files": sum(len(r["gal_files"]) for r in done),
        "gkg_files": sum(1 for r in done if r["gkg_file"]),
    }


def http_get(workers: int = 8) -> Get:
    """A GET on the GDELT mirror, retrying connection errors and 5xx answers a few times."""
    import requests
    from requests.adapters import HTTPAdapter
    from urllib3.util.retry import Retry

    session = requests.Session()
    retry = Retry(total=4, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504])
    session.mount("https://", HTTPAdapter(max_retries=retry, pool_maxsize=workers))

    def get(url: str) -> Response:
        try:
            r = session.get(url, timeout=60)
        except requests.RequestException as e:
            raise FetchError(f"{url}: {e}") from e
        hashes = dict(h.strip().split("=", 1) for h in r.headers.get("x-goog-hash", "").split(",") if "=" in h)
        return Response(status=r.status_code, content=r.content, md5=hashes.get("md5"))

    return get
