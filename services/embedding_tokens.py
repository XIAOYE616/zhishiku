"""Embedding-specific CPU tokenizer; independent of the chat-model tokenizer."""
import logging
import os
from pathlib import Path
from functools import lru_cache

ROOT = Path(__file__).resolve().parents[1]
TOKEN_LIMIT = 510  # bge-small-zh-v1.5: 512 including CLS/SEP


@lru_cache(maxsize=1)
def tokenizer():
    from tokenizers import Tokenizer
    configured = os.getenv('EMBEDDING_TOKENIZER_PATH', '')
    candidates = [Path(configured)] if configured else sorted((ROOT / '.model-cache').glob('models--*--bge-small-zh-v1.5/snapshots/*/tokenizer.json'))
    for candidate in candidates:
        if not candidate.is_absolute():
            candidate = ROOT / candidate
        if candidate.is_file():
            result = Tokenizer.from_file(str(candidate))
            result.no_truncation(); result.no_padding()
            return result
    logging.getLogger(__name__).warning('Embedding tokenizer missing; using conservative UTF-8 byte bounds until model setup')
    return None


def token_count(text):
    model = tokenizer()
    return len(model.encode(text, add_special_tokens=False).ids) if model else len(text.encode('utf-8'))


def fitting_prefix(text, budget):
    if budget <= 0:
        return ''
    if token_count(text) <= budget:
        return text
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if token_count(text[:middle]) <= budget:
            low = middle
        else:
            high = middle - 1
    result = text[:low]
    while result and token_count(result) > budget:
        result = result[:-1]
    return result


def context_prefix(title, heading=''):
    header = ' › '.join(part for part in (title.strip(), heading.strip()) if part)
    if not header:
        return ''
    return '《' + fitting_prefix(header, 120) + '》\n'


def text_spans(text, prefix='', max_chars=520, overlap=0):
    """Original substrings and offsets; never tokenize/decode the source text."""
    start = 0
    while start < len(text):
        while start < len(text) and text[start].isspace():
            start += 1
        if start >= len(text):
            break
        candidate = text[start:start + max_chars]
        length = len(fitting_prefix(candidate, TOKEN_LIMIT - token_count(prefix) - 8))
        if length == 0:
            raise ValueError('Embedding budget cannot fit a source character')
        end = start + length
        # Prefer a complete sentence/line without making tiny fragments.
        if end < len(text):
            import re
            boundaries = [m.end() for m in re.finditer(r'[。！？；!?;\n]', text[start:end])]
            if boundaries and boundaries[-1] >= max(1, length // 2):
                end = start + boundaries[-1]
        while end > start and text[end - 1].isspace():
            end -= 1
        if end <= start:
            start += max(1, length)
            continue
        while token_count(prefix + text[start:end]) > TOKEN_LIMIT:
            end -= 1
        if end <= start:
            raise ValueError('Embedding prefix consumes the input window')
        yield start, end
        if end >= len(text):
            break
        start = end - min(overlap, max(0, (end - start) // 4))
