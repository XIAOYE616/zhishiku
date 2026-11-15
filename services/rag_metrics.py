"""知识库检索的轻量度量:只写 JSONL,不参与业务,失败绝不影响请求。

用它的目的很单纯 —— 改完切分和检索之后,能用同一批问题对比"命中"和"耗时",
而不是凭感觉说"好像快了"。

用法::

    from services import rag_metrics
    trace = rag_metrics.start("hybrid")
    ...
    trace.done(candidates=18, final=5, sources=[1, 4])
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from datetime import datetime
from pathlib import Path

METRICS_PATH = Path(os.getenv("RAG_METRICS_PATH", "logs/rag-metrics.jsonl"))
MAX_BYTES = int(os.getenv("RAG_METRICS_MAX_BYTES", str(5 * 1024 * 1024)))

_lock = threading.Lock()


def question_hash(text: str) -> str:
    normalized = " ".join((text or "").split()).lower()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]


def _write(payload: dict) -> None:
    try:
        line = json.dumps(payload, ensure_ascii=False) + "\n"
        with _lock:
            METRICS_PATH.parent.mkdir(parents=True, exist_ok=True)
            if METRICS_PATH.exists() and METRICS_PATH.stat().st_size > MAX_BYTES:
                backup = METRICS_PATH.with_suffix(".1")
                try:
                    if backup.exists():
                        backup.unlink()
                    METRICS_PATH.rename(backup)
                except OSError:
                    pass
            with METRICS_PATH.open("a", encoding="utf-8") as handle:
                handle.write(line)
    except Exception:
        # 度量永远不能让检索失败。
        return


def record(event: str, **fields) -> None:
    payload = {
        "ts": datetime.now().isoformat(timespec="milliseconds"),
        "event": event,
    }
    payload.update(fields)
    _write(payload)


class Trace:
    """一次检索的计时器,可以分阶段打点。"""

    def __init__(self, name: str, **fields):
        self.name = name
        self.started = time.perf_counter()
        self.fields = dict(fields)
        self.marks: dict[str, float] = {}

    def mark(self, stage: str) -> None:
        self.marks[stage] = round((time.perf_counter() - self.started) * 1000, 1)

    def done(self, **fields) -> None:
        payload = dict(self.fields)
        payload.update(fields)
        payload["total_ms"] = round((time.perf_counter() - self.started) * 1000, 1)
        if self.marks:
            payload["marks_ms"] = self.marks
        record(self.name, **payload)


def start(name: str, **fields) -> Trace:
    return Trace(name, **fields)


def summarize(path: str | Path | None = None) -> dict:
    """把 JSONL 汇总成可比对的数字,给验收脚本用。"""
    target = Path(path) if path else METRICS_PATH
    totals: dict[str, list[float]] = {}
    hits: dict[str, int] = {}
    if not target.exists():
        return {}
    with target.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            event = row.get("event", "?")
            if isinstance(row.get("total_ms"), (int, float)):
                totals.setdefault(event, []).append(float(row["total_ms"]))
            hits[event] = hits.get(event, 0) + 1

    def pct(values: list[float], q: float) -> float:
        if not values:
            return 0.0
        ordered = sorted(values)
        index = min(len(ordered) - 1, max(0, int(round((len(ordered) - 1) * q))))
        return round(ordered[index], 1)

    return {
        event: {
            "count": hits.get(event, 0),
            "p50_ms": pct(values, 0.5),
            "p90_ms": pct(values, 0.9),
        }
        for event, values in totals.items()
    }
