from services.embedding import embed_query, embed_texts
from services.vector_store import add_chunks, search_chunks


TEST_USER_ID = 987654

texts = [
    "FastAPI 是一个用于开发 Python 后端接口的 Web 框架。",
    "MySQL 是一个关系型数据库，可以保存用户和文章数据。",
]

add_chunks(
    user_id=TEST_USER_ID,
    document_id=1,
    chunk_ids=[901, 902],
    texts=texts,
    embeddings=embed_texts(texts),
)

results = search_chunks(
    user_id=TEST_USER_ID,
    query_embedding=embed_query("FastAPI 可以用来做什么？"),
    limit=2,
)

for item in results:
    print("原文：", item["content"])
    print("距离：", item["distance"])
    print("文本块编号：", item["chunk_id"])
    print("-" * 30)
