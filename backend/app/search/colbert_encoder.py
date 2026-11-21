"""Token-level vectors for ColBERT-style late interaction.

Every token of a text becomes one unit-length vector (the encoder's contextual hidden state for that token). The model
is configurable (COLBERT_MODEL, loaded through `transformers` from the local cache, no remote code). When the model's
hidden size is larger than COLBERT_DIM the vectors are shrunk with a fixed orthogonal projection (same seed every time,
so documents and questions always agree), which keeps storage small.

The default model is the same multilingual-e5 used for dense search. It was not trained for late interaction, so a
purpose-trained ColBERT checkpoint will usually rank better: set COLBERT_MODEL (and the prefixes) to switch.
"""
from typing import List, Optional

import numpy as np

from app.search import config


def orthogonal_projection(hidden: int, dim: int, seed: int) -> Optional[np.ndarray]:
    """hidden x dim matrix with orthonormal columns (None when no shrinking is needed)."""
    if dim >= hidden:
        return None
    random = np.random.default_rng(seed).standard_normal((hidden, hidden))
    basis, _ = np.linalg.qr(random)
    return basis[:, :dim].astype(np.float32)


def unit_rows(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    return (matrix / np.maximum(norms, 1e-12)).astype(np.float32)


def select_token_rows(hidden: np.ndarray, attention: np.ndarray, special: np.ndarray, skip_first: int) -> np.ndarray:
    """The real tokens of one text: not padding, not special tokens, and not the first `skip_first` (the prefix words)."""
    keep = np.flatnonzero((attention == 1) & (special == 0))
    return hidden[keep[skip_first:]]


class ColbertEncoder:
    def __init__(self) -> None:
        self.model_name = config.colbert_model()
        self.dim = config.colbert_dim()
        self._tokenizer = None
        self._model = None
        self._projection: Optional[np.ndarray] = None

    def _load(self) -> None:
        if self._model is not None:
            return
        import os

        import torch
        from transformers import AutoModel, AutoTokenizer

        torch.set_num_threads(int(os.environ.get("TORCH_THREADS", "4")))
        self._tokenizer = AutoTokenizer.from_pretrained(self.model_name)
        self._model = AutoModel.from_pretrained(self.model_name).eval()
        hidden = self._model.config.hidden_size
        if self.dim > hidden:
            raise config.SearchConfigError(f"COLBERT_DIM {self.dim} is larger than the model's size {hidden}")
        self._projection = orthogonal_projection(hidden, self.dim, config.colbert_projection_seed())

    def _prefix_tokens(self, prefix: str) -> int:
        return len(self._tokenizer(prefix, add_special_tokens=False)["input_ids"]) if prefix else 0

    def encode(self, texts: List[str], prefix: str) -> List[np.ndarray]:
        """One (tokens x dim) array of unit vectors per text. The prefix words are read by the model but not stored."""
        import torch

        self._load()
        skip = self._prefix_tokens(prefix)
        batch = self._tokenizer([prefix + t for t in texts], padding=True, truncation=True,
                                max_length=config.colbert_max_tokens(), return_tensors="pt",
                                return_special_tokens_mask=True)
        with torch.inference_mode():
            hidden = self._model(input_ids=batch["input_ids"], attention_mask=batch["attention_mask"]).last_hidden_state
        hidden, attention, special = hidden.numpy(), batch["attention_mask"].numpy(), batch["special_tokens_mask"].numpy()
        result = []
        for row in range(len(texts)):
            rows = select_token_rows(hidden[row], attention[row], special[row], skip)
            if self._projection is not None:
                rows = rows @ self._projection
            result.append(unit_rows(rows))
        return result

    def encode_query(self, question: str) -> np.ndarray:
        return self.encode([question.strip()], config.colbert_query_prefix())[0]

    def encode_documents(self, texts: List[str]) -> List[np.ndarray]:
        return self.encode(texts, config.colbert_doc_prefix())


_encoder: Optional[ColbertEncoder] = None


def get_encoder() -> ColbertEncoder:
    """One encoder per process, created on first use (the model loads then, not at start-up)."""
    global _encoder
    if _encoder is None or _encoder.model_name != config.colbert_model() or _encoder.dim != config.colbert_dim():
        _encoder = ColbertEncoder()
    return _encoder
