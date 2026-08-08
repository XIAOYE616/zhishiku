# 更新日志

## v2.0.0 - 2026-08-07

### 新增

- 知识库上传改为 Celery + Redis 异步任务：上传接口快速返回，后台完成 TXT、PDF、DOCX、图片 OCR、文本切分、Embedding 和向量入库。
- 新增任务进度查询接口：`GET /api/knowledge/tasks/{task_id}`，前端可展示排队、解析、向量化、图谱构建、完成或失败状态。
- 新增本地 GPU Rerank：使用 `BAAI/bge-reranker-base` 对混合检索候选内容精排，提高 RAG 引用的相关性。
- 新增 Graph RAG：从知识库构建实体和关系，并在聊天时按需注入图谱上下文。
- 新增 Redis RAG 检索缓存：相同用户的重复问题直接复用检索结果，默认缓存 300 秒。
- 聊天界面增加深度思考、联网搜索、图谱增强开关，以及知识库任务进度和回答耗时展示。

### 改进

- 服务启动时预热 Embedding 与 Rerank 模型，减少首次知识库问答的模型加载等待。
- Graph RAG 默认关闭，避免普通聊天额外调用大模型；需要关系推理时由用户按需开启。
- 流式聊天增加分段耗时日志，记录上下文构建、知识库检索、图谱/联网、首字、保存和总耗时，便于定位慢请求。
- 知识库处理中的 Embedding 继续按批执行，并将进度限制在 40%-70%，避免进入图谱阶段时进度倒退。
- 知识库文档新增或删除后会清除该用户的 RAG 缓存，避免读取到旧检索结果。
- 启动脚本优先从系统 PATH 查找 Redis，同时兼容 `C:\Redis\redis-server.exe`。

### 升级说明

- 新增依赖 `celery` 和 `redis`，升级后请重新执行 `pip install -r requirements.txt`。
- 需要运行 Redis 服务；数据库会在启动时自动创建 `knowledge_task`、`knowledge_entity` 和 `knowledge_relation` 表。
- RAG 缓存使用 Redis 的数据库 2；如与已有 Redis 用途冲突，可通过 `.env` 中的 `REDIS_CACHE_URL` 调整。

## v1.8.0 - 2026-07-29

### 新增

- 知识库增加混合检索：同时执行向量语义检索与关键词精确检索。
- 新增关键词检索接口：`GET /api/knowledge/search`，仅返回当前登录用户自己的知识块。

### 改进

- 使用 RRF（Reciprocal Rank Fusion）融合两类检索结果并去重；术语、缩写、错误码等精确问题更容易命中。
- 修复多个关键词并发使用同一个 SQLAlchemy `AsyncSession` 导致的查询异常。关键词查询现在顺序执行，向量检索仍可并行处理。

### 升级说明

- 新增依赖 `jieba`；升级后请重新执行 `pip install -r requirements.txt`。

## v1.5.0 - 2026-07-29

### 新增

- 本地 OCR：使用 EasyOCR 识别中文、英文图片文字，并自动使用可用 GPU。
- 知识库支持上传 `PNG`、`JPG`、`JPEG`、`PDF` 和 `DOCX`，不再只支持 TXT。
- 普通 PDF 使用 `pypdf` 提取文字；扫描 PDF 自动渲染页面后交给 OCR 识别。
- Word 文档使用 `python-docx` 读取段落和表格内容。
- 知识库文件支持双击预览原文件，PDF、TXT 和图片可在浏览器中打开。
- 聊天回答新增 RAG 引用来源展示，标明被检索的文件和文本块。
- 长对话新增上下文压缩：保留摘要和最近 8 条消息，降低 Token 消耗。

### 改进

- 大文件向量化改为分批处理，降低本地 GPU 显存峰值。
- 启动脚本优先使用 Python 3.11 虚拟环境，适配 OCR 和 GPU 依赖。
- 知识库上传限制为 10MB，并增加文件类型、解析失败和空内容校验。

### 升级说明

- 需要在 Python 3.11 环境重新安装 `requirements.txt` 中新增的 OCR 和文档解析依赖。
- 扫描 PDF 的 OCR 默认最多处理 20 页；复杂表格、手写文字和公式的识别效果有限。
- 首次使用 OCR 或 Embedding 时会加载本地模型，第一次请求耗时会更长。
- v1.5.0 新增 `conversation_summary` 表。重启服务后会自动创建该表，已有聊天记录不会丢失。
