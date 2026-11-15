"""实体名归一化。

图谱里最常见的噪音是"同一个东西三种写法":``FastAPI`` / ``fastapi`` / ``Fast API``。
这里只做**无歧义**的归一(全角转半角、去空白、统一大小写、去首尾标点),
不做"去尾缀"这类有合并风险的猜测 —— 误合并比不合并更难修。
"""
from __future__ import annotations

import re
import unicodedata

_PUNCT = " \t\r\n:：,，.。;；、()（）[]【】<>《》\"'“”‘’*#-—_/\\|"


def normalize_entity_name(name: str) -> str:
    if not name:
        return ""
    text = unicodedata.normalize("NFKC", str(name)).strip()
    text = text.strip(_PUNCT)
    text = re.sub(r"\s+", " ", text)
    return text.lower()


def display_name(name: str) -> str:
    """入库时展示用的名字:保留原始大小写,只清掉多余空白。"""
    if not name:
        return ""
    text = unicodedata.normalize("NFKC", str(name)).strip()
    return re.sub(r"\s+", " ", text)
