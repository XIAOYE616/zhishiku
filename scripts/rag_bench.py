"""检索效果基准:同一批问题跑一遍,输出命中率与耗时,支持与上一次对比。

题目文件(JSON)示例::

    [
      {"question": "检索为什么不准", "expect": ["检索", "切分"]},
      {"question": "豆包的对话怎么导入", "expect": ["导入", "聊天记录"]}
    ]

``expect`` 里任意一个词出现在 Top-K 结果(标题或正文)里就算命中。
不联网、不调用大模型判断,结果可复现。

用法:

    .\\.venv311\\Scripts\\python.exe scripts\\rag_bench.py --questions bench/kb.json --user 10086
    .\\.venv311\\Scripts\\python.exe scripts\\rag_bench.py --questions bench/kb.json --compare logs/rag-bench-*.json
"""
from __future__ import annotations

import argparse
import asyncio
import glob
import json
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.database import AsyncSessionLocal  # noqa: E402
from services.hybrid_retriever import hybrid_search  # noqa: E402


def pct(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round((len(ordered) - 1) * q))))
    return round(ordered[index], 1)


def is_hit(chunks: list[dict], expects: list[str]) -> bool:
    if not expects:
        return bool(chunks)
    for chunk in chunks:
        haystack = f"{chunk.get('filename', '')}\n{chunk.get('content', '')}"
        if any(expect and expect in haystack for expect in expects):
            return True
    return False


async def run(questions: list[dict], user_id: int, limit: int) -> dict:
    rows = []
    latencies: list[float] = []
    hits = 0

    async with AsyncSessionLocal() as db:
        for item in questions:
            question = (item.get("question") or "").strip()
            if not question:
                continue
            started = time.perf_counter()
            try:
                chunks = await hybrid_search(db, user_id, question, limit=limit)
                error = ""
            except Exception as exc:  # noqa: BLE001 - 基准要跑完
                chunks, error = [], str(exc)
            elapsed = (time.perf_counter() - started) * 1000

            hit = is_hit(chunks, item.get("expect") or [])
            hits += 1 if hit else 0
            latencies.append(elapsed)
            rows.append(
                {
                    "question": question,
                    "hit": hit,
                    "ms": round(elapsed, 1),
                    "top": [
                        {
                            "filename": chunk.get("filename", ""),
                            "heading": chunk.get("heading_path") or "",
                            "score": round(float(chunk.get("rerank_score", 0.0)), 3),
                            "preview": (chunk.get("content") or "")[:60],
                        }
                        for chunk in chunks[:3]
                    ],
                    "error": error,
                }
            )

    total = len(rows)
    return {
        "at": datetime.now().isoformat(timespec="seconds"),
        "user_id": user_id,
        "limit": limit,
        "questions": total,
        "hits": hits,
        "hit_rate": round(hits / total, 3) if total else 0.0,
        "latency_p50_ms": pct(latencies, 0.5),
        "latency_p90_ms": pct(latencies, 0.9),
        "rows": rows,
    }


def load_questions(path: str) -> list[dict]:
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if isinstance(data, dict):
        data = data.get("questions", [])
    if not isinstance(data, list) or not data:
        raise SystemExit("题目文件为空或格式不对")
    return data


def print_report(report: dict) -> None:
    print(
        f"问题 {report['questions']} 条,命中 {report['hits']} 条 "
        f"({report['hit_rate']:.1%});"
        f"P50 {report['latency_p50_ms']} ms,P90 {report['latency_p90_ms']} ms"
    )
    for row in report["rows"]:
        mark = "✓" if row["hit"] else "✗"
        top = row["top"][0]["filename"] if row["top"] else "-"
        print(f"  {mark} {row['ms']:>7.1f}ms  {row['question'][:26]:<28} → {top}")


def load_previous(pattern: str | None) -> dict | None:
    if not pattern:
        return None
    matches = sorted(glob.glob(pattern))
    if not matches:
        return None
    try:
        return json.loads(Path(matches[-1]).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def print_compare(previous: dict, current: dict) -> None:
    print()
    print(f"对比上一次 {previous.get('at')}:")
    print(
        f"  命中率 {previous.get('hit_rate', 0):.1%} → {current['hit_rate']:.1%} "
        f"({(current['hit_rate'] - previous.get('hit_rate', 0)) * 100:+.1f}pp)"
    )
    print(
        f"  P50 {previous.get('latency_p50_ms', 0)}ms → {current['latency_p50_ms']}ms "
        f"(P90 {previous.get('latency_p90_ms', 0)}ms → {current['latency_p90_ms']}ms)"
    )


async def main() -> int:
    parser = argparse.ArgumentParser(description="知识库检索基准")
    parser.add_argument("--questions", required=True, help="题目 JSON 路径")
    parser.add_argument("--user", type=int, required=True, help="用哪个账号的资料跑")
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--out", default="logs/rag-bench", help="输出文件前缀")
    parser.add_argument("--compare", help="与上一次结果对比(glob)")
    args = parser.parse_args()

    questions = load_questions(args.questions)
    report = await run(questions, args.user, args.limit)
    print_report(report)

    previous = load_previous(args.compare)
    if previous:
        print_compare(previous, report)

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    out_path = Path(f"{args.out}-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json")
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n结果已写入 {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
