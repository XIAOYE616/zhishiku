"""Offline text token counting; never downloads assets during a chat request."""
import logging
import os
from functools import lru_cache
from pathlib import Path

logger = logging.getLogger("uvicorn.error")
ROOT = Path(__file__).resolve().parents[1]


@lru_cache(maxsize=1)
def _tokenizer():
    configured = os.getenv("CHAT_TOKENIZER_PATH", "").strip()
    provider = os.getenv("LLM_PROVIDER", "deepseek").strip().lower()
    if not configured and provider != "deepseek":
        logger.warning("token_counter=estimated: configure CHAT_TOKENIZER_PATH for this provider")
        return None
    path = Path(configured) if configured else ROOT / ".model-cache/deepseek-tokenizer/tokenizer.json"
    if not path.is_absolute():
        path = ROOT / path
    try:
        from tokenizers import Tokenizer
        result = Tokenizer.from_file(str(path))
        # This is a text counter: ignore padding/truncation embedded in an asset.
        result.no_truncation()
        result.no_padding()
        logger.info("token_counter=offline_tokenizer path=%s", path)
        return result
    except Exception as error:
        logger.warning("token_counter=estimated: offline tokenizer unavailable (%s)", type(error).__name__)
        return None


def count_text_tokens(text: str | None) -> int:
    if not text:
        return 0
    tokenizer = _tokenizer()
    if tokenizer is not None:
        return len(tokenizer.encode(text, add_special_tokens=False).ids)
    # Explicit degraded mode, not an exact model-token count.
    # Reserve one token per UTF-8 byte when the model tokenizer is unavailable.
    # Deliberately conservative for byte-level models; do not call this exact.
    return len(text.encode("utf-8"))


def counter_mode() -> str:
    return "offline_tokenizer" if _tokenizer() is not None else "estimated"
