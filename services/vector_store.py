import chromadb
#Embedding：用于判断文字意思是否相近
#document：保存原文，之后交给 AI 阅读
#metadata：保存归属、来源、编号等管理信

#创建 ChromaDB 的“集合
client = chromadb.PersistentClient(  #PersistentClient数据存磁盘  创建一个把数据存到磁盘的向量数据库客户端
    path="chroma_data"  #路径
)

collection = client.get_or_create_collection(  #获取已存在的集合，没有就创建一个
    name="knowledge_chunks",
    metadata={"hnsw:space": "cosine"}  #余弦相似度”比较两个向量的方向。两个向量越相似，代表两段文字语义越接近
)

#保存“文本块 + 向量
def add_chunks(
    user_id: int,
    document_id: int,
    chunk_ids: list[int],
    texts: list[str],
    embeddings: list[list[float]]
) -> None:
    collection.upsert(
        ids=[f"chunk-{chunk_id}" for chunk_id in chunk_ids],
        documents=texts,
        embeddings=embeddings,
        metadatas=[
            {
                "user_id": user_id,
                "document_id": document_id,
                "chunk_id": chunk_id
            }
            for chunk_id in chunk_ids
        ]
    )


#拿问题向量去 ChromaDB 找最相似的文本块
def search_chunks(
    user_id: int,
    query_embedding: list[float],
    limit: int = 3
) -> list[dict]:
    result = collection.query(
        query_embeddings=[query_embedding],  #外面必须再套一层 []。因为 ChromaDB 支持“一次查询多个问题”：
        n_results=limit,  #最多返回几段最相近的资料
        where={"user_id": user_id}, #只在当前登录用户自己的知识库里搜索
        include=["documents", "metadatas", "distances"]
    )

    return [
        {
            "content": document,
            "document_id": metadata["document_id"],
            "chunk_id": metadata["chunk_id"],
            "distance": distance
        }
        for document, metadata, distance in zip(
            result["documents"][0],
            result["metadatas"][0], #[0]表示第一个问题
            result["distances"][0]
        )
    ]

#删除
def delete_document_vectors(document_id: int) -> None:
    collection.delete(
        where={"document_id": document_id}
    )