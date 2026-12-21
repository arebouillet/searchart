"""The reranker: a small cross-encoder that reads the query and a candidate together and scores how
well the candidate answers it. Run with onnxruntime on the CPU, at a pinned revision."""

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Reranker:
    model: str  # on the Hugging Face Hub, with an ONNX export in onnx/model.onnx
    revision: str
    score: Callable[[str, list[str]], np.ndarray]  # (query, texts) -> one logit per text, higher is better


def load_reranker(model: str, revision: str, max_tokens: int = 256) -> Reranker:
    import onnxruntime
    from huggingface_hub import snapshot_download
    from huggingface_hub.utils import disable_progress_bars
    from tokenizers import Tokenizer

    disable_progress_bars()
    path = snapshot_download(model, revision=revision, allow_patterns=["onnx/model.onnx", "tokenizer.json"])
    session = onnxruntime.InferenceSession(f"{path}/onnx/model.onnx", providers=["CPUExecutionProvider"])
    tokenizer = Tokenizer.from_file(f"{path}/tokenizer.json")
    tokenizer.enable_truncation(max_tokens)
    tokenizer.enable_padding()

    def score(query: str, texts: list[str]) -> np.ndarray:
        pairs = tokenizer.encode_batch([(query, text) for text in texts])
        feed = {name: np.array([getattr(p, attr) for p in pairs], dtype=np.int64) for name, attr in
                (("input_ids", "ids"), ("attention_mask", "attention_mask"), ("token_type_ids", "type_ids"))}
        return np.asarray(session.run(None, feed)[0])[:, 0]

    score("warm up", ["warm up"])  # the first run of a session is slow: not on the first query
    return Reranker(model, revision, score)
