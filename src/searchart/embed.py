"""Embeddings of each article's title and description, with a small static model run locally."""

import logging
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

log = logging.getLogger("searchart.embed")


@dataclass(frozen=True)
class Embedder:
    model: str  # name on the Hugging Face Hub
    revision: str  # its commit
    dim: int
    encode: Callable[[list[str]], np.ndarray]  # texts -> float32 vectors of norm 1, one row per text


def load_embedder(model: str, revision: str) -> Embedder:
    """Download the model once (cached by Hugging Face), then load it in memory."""
    from huggingface_hub import snapshot_download
    from huggingface_hub.utils import disable_progress_bars
    from model2vec import StaticModel

    disable_progress_bars()
    static = StaticModel.from_pretrained(snapshot_download(model, revision=revision))
    log.info("model %s@%s loaded, %d dimensions", model, revision[:7], static.dim)
    return Embedder(model=model, revision=revision, dim=static.dim, encode=static.encode)


def doc_text(title: str, description: str | None) -> str:
    """The text embedded for an article: its title, then its description when it has one."""
    return f"{title}. {description}" if description else title
