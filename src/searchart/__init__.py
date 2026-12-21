"""searchart: a news search engine built on one week of GDELT."""

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from searchart.config import load_config
from searchart.fetch import fetch_window, http_get


def main() -> None:
    parser = argparse.ArgumentParser(prog="searchart")
    parser.add_argument("--config", type=Path, default=Path("searchart.toml"))
    sub = parser.add_subparsers(dest="command", required=True)
    fetch = sub.add_parser("fetch", help="download the window's GDELT files into bronze")
    fetch.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()

    cfg = load_config(args.config)
    if args.command == "fetch":
        sys.exit(_fetch(cfg.start, cfg.end, cfg.data_dir, args.workers))


def _fetch(start: datetime, end: datetime, data_dir: Path, workers: int) -> int:
    began = datetime.now(UTC)
    report = fetch_window(start, end, data_dir, get=http_get(workers), workers=workers)
    report["seconds"] = round((datetime.now(UTC) - began).total_seconds(), 1)
    path = data_dir / "reports" / f"fetch-{began:%Y%m%dT%H%M%SZ}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2))
    print(
        f"{report['complete']}/{report['slots']} slots complete, {report['gal_files']} Article List "
        f"files, {report['gkg_files']} GKG files, {len(report['missing_gkg'])} slots without GKG, "
        f"{len(report['failed'])} failed, {report['seconds']} s. Report: {path}"
    )
    return 1 if report["failed"] else 0
