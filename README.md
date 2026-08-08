# 智识库

当前版本：`v2.0.0`

一个基于 FastAPI 的个人 AI 助手项目。它把聊天、知识库检索、联网搜索和图片生成放在同一个本地 Web 应用中。

## 功能

- 用户注册、bcrypt 密码哈希和 JWT 登录验证
- 会话管理：新建、加载、删除会话和消息
- DeepSeek 普通/深度聊天，支持流式输出
- Tavily 联网搜索，并把搜索结果作为回答参考
- 知识库：支持 TXT、图片 OCR、PDF、Word 文档，包含切分、Embedding、ChromaDB 混合检索和 RAG 问答
- 混合检索：同时使用语义向量检索和关键词精确检索，并通过 RRF 融合排序，改善术语、缩写和错误码的命中效果
- Rerank 精排：使用本地 GPU Cross Encoder 对混合检索候选结果再次排序，提高 RAG 引用的相关性
- 异步知识库处理：文件上传后由 Celery + Redis 在后台完成解析、OCR、向量化和图谱构建，前端展示任务进度
- Graph RAG：按需从知识图谱补充实体关系，默认关闭，避免为普通问题额外增加模型调用
- 检索缓存与性能观测：Redis 缓存重复问题的 RAG 结果；聊天日志记录上下文、检索、首字和完整流式耗时
- PDF 支持可复制文本提取；扫描 PDF 自动进入本地 OCR，最多处理 20 页
- Word 支持读取段落和表格内容；知识库文件可在前端双击预览原文件
- RAG 回答展示引用来源，标明参考文件和文本块
- 长对话上下文压缩：保留摘要和最近 8 条消息，降低 Token 消耗
- 基于阿里云百炼 Qwen Image 的文生图/参考图编辑，最多可上传 3 张图片
- 前端由 FastAPI 直接托管，浏览器访问一个地址即可使用

## 技术栈

Python 3.11、FastAPI、SQLAlchemy Async、MySQL、DeepSeek API、Tavily API、阿里云百炼、ChromaDB、FastEmbed、jieba、ONNX Runtime GPU。

## 快速开始（Windows）

### 1. 准备环境

- 安装 Python 3.11（安装时勾选 `Python Launcher`）
- 准备 MySQL，并创建数据库：

```sql
CREATE DATABASE zhishiku DEFAULT CHARACTER SET utf8mb4;
```

- 若要使用知识库向量化，需要 NVIDIA 显卡和可用的 CUDA 驱动。没有 GPU 时，可把 `requirements.txt` 中的 `onnxruntime-gpu` 改为 `onnxruntime`，并在 `services/embedding.py` 中启用 CPU provider。
- 知识库异步处理依赖 Redis。请确保 `redis-server` 已加入系统 PATH；启动脚本也兼容 `C:\Redis\redis-server.exe`。

### 2. 安装依赖

在项目根目录打开 PowerShell：

```powershell
.\scripts\setup.ps1
```

### 3. 配置密钥

复制配置模板：

```powershell
Copy-Item .env.example .env
```

编辑 `.env`，填写以下配置：

| 配置项 | 用途 | 是否必填 |
| --- | --- | --- |
| `DATABASE_URL` | MySQL 连接地址 | 是 |
| `JWT_SECRET_KEY` | JWT 签名密钥 | 是 |
| `DEEPSEEK_API_KEY` | DeepSeek 对话 | 聊天功能需要 |
| `TAVILY_API_KEY` | Tavily 联网搜索 | 联网搜索需要 |
| `QWEN_API_KEY` | 阿里云百炼图片生成 | 生图功能需要 |
| `CELERY_BROKER_URL` | Celery Redis 任务队列 | 知识库上传需要 |
| `CELERY_RESULT_BACKEND` | Celery Redis 结果存储 | 知识库上传需要 |
| `REDIS_CACHE_URL` | RAG 检索缓存 Redis 地址 | 建议填写 |
| `RAG_CACHE_TTL_SECONDS` | RAG 缓存有效期（秒） | 建议填写 |

生成 `JWT_SECRET_KEY`：

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

### 4. 启动

双击 `start.bat`，或执行：

```powershell
.\scripts\start.ps1
```

浏览器打开 `http://127.0.0.1:8002/`。首次启动会自动创建数据库表。

API 文档：`http://127.0.0.1:8002/docs`

## 项目结构

```text
config/          数据库配置
models/          SQLAlchemy 数据表模型
schemas/         请求数据校验模型
crud/            数据库读写逻辑
routers/         API 路由
services/        大模型、联网搜索、向量库、Embedding、图片生成
dependencies/    登录鉴权依赖
frontend/        智识库 Web 前端
scripts/         环境安装和启动脚本
```

## 安全说明

- `.env`、上传文件、向量数据库、模型缓存和日志均已写入 `.gitignore`，不会提交到 GitHub。
- 请不要把 API Key、数据库密码或 JWT 密钥写入代码、截图或 Issue。
- 已经泄露过的 API Key 应立即在对应平台删除并重新创建。

## 已知限制

- 单个知识库文件最大 10MB；扫描 PDF 最多 OCR 20 页。
- OCR 对复杂表格、手写文字、数学公式的识别效果有限。
- 向量模型首次加载需要下载模型文件，且当前配置面向 Windows + NVIDIA GPU。
- 这是学习项目，生产环境还需补充数据库迁移、限流、日志脱敏、文件类型安全校验和更严格的部署配置。
