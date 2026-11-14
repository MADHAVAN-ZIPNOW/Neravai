from typing import Optional

from app.core.config import settings

_tokenizer: Optional[object] = None


def count_tokens(text: str) -> int:
    """Token count using the embedding model's own tokenizer (what the model actually reads)."""
    global _tokenizer
    if _tokenizer is None:
        from transformers import AutoTokenizer

        _tokenizer = AutoTokenizer.from_pretrained(settings.embedding_model, model_max_length=10 ** 6)
    ids = _tokenizer(text, add_special_tokens=False, return_attention_mask=False,
                     return_token_type_ids=False)["input_ids"]
    return len(ids)
