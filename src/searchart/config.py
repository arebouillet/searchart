"""The build settings, read from searchart.toml at the repo root."""

import tomllib
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from searchart.search import Settings


@dataclass(frozen=True)
class Config:
    start: datetime  # first slot start, UTC
    end: datetime  # slots start before this time
    data_dir: Path
    model: str  # embedding model on the Hugging Face Hub
    revision: str  # its commit, so that the API embeds queries with the same model
    repo: str  # the GitHub repo whose Release holds the snapshot
    tag: str  # the Release
    search: Settings = field(default_factory=Settings)  # retrieval and ranking knobs
    rerank: tuple[str, str] | None = None  # the reranker's model and revision; None: no re-ranking


def load_config(path: Path = Path("searchart.toml")) -> Config:
    raw = tomllib.loads(path.read_text())
    return Config(
        start=raw["window"]["start"],
        end=raw["window"]["end"],
        data_dir=Path(raw["paths"]["data"]),
        model=raw["embedding"]["model"],
        revision=raw["embedding"]["revision"],
        repo=raw["snapshot"]["repo"],
        tag=raw["snapshot"]["tag"],
        search=Settings(**raw.get("search", {})),
        rerank=(raw["rerank"]["model"], raw["rerank"]["revision"]) if "rerank" in raw else None,
    )
