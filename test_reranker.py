from services.reranker import get_reranker, rerank_chunks


QUESTION = "JWT Token 的作用是什么？"

CHUNKS = [
    {
        "chunk_id": 1,
        "content": (
            "JWT Token 用于用户登录后的身份认证。客户端每次请求携带 Token，"
            "后端验证 Token 后确认当前用户身份。"
        ),
    },
    {
        "chunk_id": 2,
        "content": "MySQL 是关系型数据库，可以使用 SQL 语句存储和查询数据。",
    },
    {
        "chunk_id": 3,
        "content": "Embedding 会把文本转换为向量，用于计算语义相似度。",
    },
]


def main() -> None:
    reranker = get_reranker()
    print("实际运行提供者：", reranker.model.model.get_providers())

    results = rerank_chunks(QUESTION, CHUNKS, limit=3)

    print("\n重排序结果：")
    for item in results:
        print(
            f"chunk_id={item['chunk_id']} | "
            f"score={item['rerank_score']:.4f} | "
            f"content={item['content']}"
        )

    if results[0]["chunk_id"] != 1:
        raise AssertionError("最相关的 JWT 文本没有排在第一位")

    print("\n测试通过：JWT 文本被重排序到第一位。")


if __name__ == "__main__":
    main()
