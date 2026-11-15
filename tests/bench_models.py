"""对比 deepseek-r1:7b 与 qwen2.5:7b 的速度与中文回答质量。"""
import asyncio
import re
import time

from openai import AsyncOpenAI

client = AsyncOpenAI(api_key="ollama", base_url="http://127.0.0.1:11434/v1", timeout=300, max_retries=0)

RAG_MATERIAL = """《2025年公司知识库系统使用报告》摘要：
1. 全年通过知识库完成的自助查询共 41,300 次，占员工信息查询总量的 68%。
2. 平均单次查询耗时从年初的 4.2 分钟降至年底的 1.1 分钟。
3. 新员工入职培训周期由 3 周缩短至 2 周，主要得益于流程文档的集中检索。
4. 报告建议下一年度将知识库扩展至移动端，并增加权限分级。"""

QUESTIONS = [
    ("知识问答", "简要说明什么是向量数据库，以及它和传统数据库的区别。"),
    ("RAG材料理解", f"根据以下资料回答：去年通过知识库完成了多少次自助查询？占比多少？带来了什么直接改变？\n\n{RAG_MATERIAL}"),
    ("指令遵循", "用三点总结空调省电的方法，每点不超过15个字，不要加任何开场白。"),
]


def visible_stream(buf: str) -> str:
    return re.sub(r"<think>.*?</think>", "", buf, flags=re.DOTALL).strip()


async def bench(model: str) -> list[dict]:
    results = []
    # 预热一轮，排除冷启动干扰
    await client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": "你好"}],
        extra_body={"keep_alive": "2h"},
    )
    for title, q in QUESTIONS:
        t0 = time.perf_counter()
        t_first = None
        buf = ""
        stream = await client.chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": "你的名字叫小智。回答简洁、准确、利落。"},
                      {"role": "user", "content": q}],
            stream=True,
            extra_body={"keep_alive": "2h", "temperature": 0.6},
        )
        async for chunk in stream:
            c = chunk.choices[0].delta.content
            if not c:
                continue
            buf += c
            if t_first is None and visible_stream(buf):
                t_first = time.perf_counter() - t0
        total = time.perf_counter() - t0
        answer = visible_stream(buf)
        think = re.search(r"<think>(.*?)</think>", buf, flags=re.DOTALL)
        results.append({
            "title": title,
            "first": t_first if t_first is not None else total,
            "total": total,
            "think_len": len(think.group(1)) if think else 0,
            "answer": answer,
        })
    return results


async def main():
    for model in ("deepseek-r1:7b", "qwen2.5:7b"):
        print(f"\n{'='*20} {model} {'='*20}")
        for r in await bench(model):
            print(f"\n[{r['title']}] 可见首字 {r['first']:.2f}s | 总 {r['total']:.2f}s | 思考 {r['think_len']} 字")
            print(f"回答({len(r['answer'])}字): {r['answer'][:260]}")

asyncio.run(main())
