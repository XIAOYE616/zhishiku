<div align="center">

# 智识库 · Zhishiku

**单机可跑的个人 AI 知识库助手**
聊天 · 混合检索 RAG · 知识图谱 · 笔记日程 · Web / 小程序 / ESP32 三端

[![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)](#技术栈)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.139-009688?logo=fastapi&logoColor=white)](#技术栈)
[![License](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Version](https://img.shields.io/badge/version-v2.0.0-blue.svg)](CHANGELOG.md)

</div>

> 这是一个**个人项目**：面向自己的知识库和日常使用，Windows + MySQL + Redis + NVIDIA GPU 单机部署。
> 不是开箱即用的 SaaS，也没有做完整的生产级加固，边界写在[已知限制](#已知限制)里。

## 一分钟了解

把资料（TXT / PDF / Word / 图片 / 录音 / 聊天记录）丢进知识库，后台异步完成解析、OCR、切分、向量化；
提问时同时走**语义向量**和**关键词全文**两路召回，RRF 融合、CrossEncoder 精排，再交给大模型回答，
并给出能定位到「文档 › 章节」的引用。

后端约 1.8 万行 Python（198 个文件），304 项本地回归用例，`docs/` 里保留了每轮改动的实现说明和验收记录。

## 核心能力

- **混合检索**：向量召回 + MySQL ngram 全文检索两路并发，RRF（K=60）融合 → CrossEncoder 精排
  → 同文档限流（一篇最多 2 条）。术语、缩写、错误码这类精确匹配的问题明显更稳。
- **结构感知切分**：按标题 / 段落 / 表格 / 页码切分，记录 `heading_path`、`page_no`、`char_start/char_end`；
  送 Embedding 的文本带「文档 › 章节」前缀，入库内容仍是原文，引用时不显示前缀。
- **Token 预算**：按完整问答轮次压缩历史，摘要用 `last_message_id` 做游标（摘要与历史不重叠），
  超预算返回 413 而不是静默截断；摘要保存失败时回退保留原文。
- **异步管道**：Celery + Redis 负责解析、OCR、向量化、图谱构建；Paddle 文档转换走独立的
  `document_gpu` 队列（并发固定为 1），避免与 Torch 争 DLL 和显存。
- **多端**：原生 JS 工作台、微信小程序 / 手机网页、ESP32-S3 语音硬件；手机控制支持 ADB 截图 +
  视觉模型决策 + USB HID 输入。
- **安全基线**：bcrypt + JWT（严格校验 `sub`）、参数化 SQL、上传限额与文件名规范化、
  下载路径包含校验、Markdown 经 DOMPurify 渲染。

## 架构

```mermaid
flowchart TB
    subgraph clients["客户端"]
        W["Web 工作台（原生 JS）"]
        M["微信小程序 / 手机网页"]
        H["ESP32-S3 语音硬件"]
    end

    subgraph app["FastAPI 单进程"]
        R["Routers：chat / knowledge / notes / plans / phone / speech"]
        S["Services：检索 · 上下文预算 · 记忆 · 图谱 · 工具"]
    end

    DB[("MySQL<br/>业务表 + ngram 全文索引")]
    RD[("Redis<br/>RAG 缓存 / 会话锁 / 队列")]
    CH[("ChromaDB<br/>向量库")]
    CW["Celery Worker<br/>解析 · OCR · 向量化 · 图谱"]
    GPU["document_gpu 队列<br/>PP-StructureV3"]
    LLM["DeepSeek API / 本地 Ollama"]

    W --> R
    M --> R
    H --> R
    R --> S
    S --> DB
    S --> RD
    S --> CH
    S --> LLM
    R --> CW
    CW --> CH
    CW --> DB
    CW --> GPU
```

## 几个设计取舍

**1. 关键词检索从 `LIKE %词%` 换成 ngram 全文索引，但保留 LIKE 降级**

旧实现是全表扫 + 按上传时间排序，命中"最近上传的"而不是"最相关的"。换成 `MATCH ... AGAINST` 后
按相关度排序；探测不到索引（1054 / 1191）时自动退回 LIKE，不让检索直接挂掉。
见 [crud/knowledge_search.py](crud/knowledge_search.py)。

**2. 用 RRF 融合，而不是把两路分数加权相加**

向量距离和全文相关度分数量纲不同，归一化很难调。RRF 只看排名，不需要调权重，工程上更稳。
融合后再按文档限流，避免 5 条结果全来自同一篇长文档。
见 [services/hybrid_retriever.py](services/hybrid_retriever.py)。

**3. RAG 缓存键必须带知识库版本**

早期只按"用户 + 问题"缓存，删掉文档后仍会读到旧结果——这是真实踩过的 bug。现在键里带
`kb_revision + scope + limit + 检索逻辑版本`，文档增删会推进版本号。

**4. 摘要是"游标 + 批次"，不是"最近 N 条"**

按固定条数摘要会在轮次中间切断问答。改成按完整轮次切分、用 `last_message_id` 记录已摘要到哪，
批量摘要全部成功后才推进游标；失败就回退，宁可多花 token 也不丢上下文。
见 [services/context_compressor.py](services/context_compressor.py)。

**5. 删掉关键词意图分流，联网改单轮**

多一次意图判断就多一次模型调用和首字延迟。现在统一走"单轮搜索 → 生成"，用一次调用换首字时间，
效果差异在 [单轮联网说明](docs/单轮联网与意图分流移除_20261116.md) 里有对比记录。

## 技术栈

Python 3.11 · FastAPI · SQLAlchemy Async · MySQL · Celery / Redis · ChromaDB · FastEmbed ·
ONNX Runtime GPU · CrossEncoder Rerank · PaddleOCR / PP-StructureV3 · FunASR · DeepSeek API（可选 Ollama）·
原生 JS（无框架）+ 微信小程序

## 快速开始

> 目前只支持 Windows。需要 Python 3.11、MySQL、Redis；知识库向量化 / OCR / 重排需要 NVIDIA GPU 与 CUDA。
> 没有 GPU 时可以把 `onnxruntime-gpu` 换成 `onnxruntime` 并在 `services/embedding.py` 启用 CPU provider。

```powershell
# 1. 建库
#    CREATE DATABASE zhishiku DEFAULT CHARACTER SET utf8mb4;

# 2. 安装依赖（创建 .venv311 并安装 requirements.txt）
.\scripts\setup.ps1

# 3. 配置
Copy-Item .env.example .env
#    至少填 DATABASE_URL / JWT_SECRET_KEY / DEEPSEEK_API_KEY

# 4. 启动（自动拉起 Redis、Celery、uvicorn）
.\scripts\start.ps1
```

打开 <http://127.0.0.1:8002/>，接口文档在 <http://127.0.0.1:8002/docs>。
完整环境变量说明见 [.env.example](.env.example)，逐步说明见 [改进验收与使用说明](docs/改进验收与使用说明.md)。

## 目录结构

```text
main.py           应用入口：路由注册、建表与增量迁移、静态托管
routers/          HTTP 层（chat / knowledge / notes / plans / phone / speech / device）
services/         业务逻辑（检索、切分、上下文预算、图谱、LLM、文档转换、记忆）
crud/             数据库读写
models/           SQLAlchemy 表模型
schemas/          Pydantic 请求校验
worker/           Celery 应用与任务
frontend/         Web 工作台（原生 JS）、手机页、知识图谱页
miniprogram/      微信小程序
hardware/         ESP32-S3 固件（PlatformIO）
dify/             与 Dify 的桥接与部署脚本
scripts/          安装、启动、索引、验收脚本
tests/            回归用例（304 项）
docs/             实现说明与验收记录，见 [文档索引](docs/README.md)
```

## 文档

- [文档索引](docs/README.md)
- [后端接口清单](docs/后端接口清单_20261115.md) · [后端检查与修复](docs/后端检查与修复_20261115.md)
- [知识库升级说明](docs/知识库升级说明.md) · [上下文 Token 压缩](docs/上下文Token压缩说明.md)
- [手机控制实现与验收](docs/手机控制-实现与验收.md) · [小程序说明](miniprogram/README.md)
- [更新日志](CHANGELOG.md)

## 安全说明

`.env`、上传文件、向量库、模型缓存、日志均已写入 `.gitignore`，不会提交到仓库。
请不要把 API Key、数据库密码或 JWT 密钥写进代码、截图或 Issue；已泄露的 Key 应立即在对应平台删除重建。

## 已知限制

- 单机单进程设计，没有多实例部署与数据库迁移框架（表结构在启动时做增量补齐），生产使用需自行补 Alembic、限流与审计。
- 知识库文件默认上限 50MB，PDF 转换独立限制 50MB / 50 页；OCR 对复杂表格、手写、公式效果有限。
- 依赖较重（Paddle GPU + CUDA 12.6 + ONNX Runtime GPU），首次安装和模型下载体积较大。
- 语音与手机控制面向个人设备，未做多用户并发争用的保证。
- 这是学习与自用项目，不承诺商业级像素复刻、SLA 或数据恢复能力。

## 更新记录

见 [CHANGELOG.md](CHANGELOG.md)。当前版本 `v2.0.0`。
