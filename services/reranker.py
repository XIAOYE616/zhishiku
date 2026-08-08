from fastembed.rerank.cross_encoder import TextCrossEncoder

from services.embedding import _configure_windows_cuda_dlls


RERANK_MODEL = "BAAI/bge-reranker-base"

_reranker = None


def get_reranker():
    global _reranker

    if _reranker is None:
        # 让 Windows 找到 CUDA、cuDNN 的 DLL，和 Embedding 保持一致。
        _configure_windows_cuda_dlls()

        _reranker = TextCrossEncoder(
            model_name=RERANK_MODEL,
            cache_dir=".model-cache",
            providers=[
                "CUDAExecutionProvider",
                "CPUExecutionProvider"
            ]
        )

    return _reranker


def rerank_chunks(
    question: str,
    chunks: list[dict],
    limit: int = 5
) -> list[dict]:
    if not chunks:
        return []

    reranker = get_reranker()

    # 模型对每一组「问题 + 文本块」分别计算相关性分数。
    scores = list(
        reranker.rerank(
            question,
            [chunk["content"] for chunk in chunks],
            batch_size=8
        )
    )

    results = []

    for chunk, score in zip(chunks, scores):
        results.append(
            {
                **chunk,
                "rerank_score": float(score)
            }
        )

    results.sort(
        key=lambda item: item["rerank_score"],
        reverse=True
    )

    return results[:limit]