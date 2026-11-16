# 智识库

2026-11-16：已删除关键词意图分流，联网改为单轮搜索后生成回答，见[单轮联网说明](docs/单轮联网与意图分流移除_20261116.md)。

## 最新升级说明

- [Token 上下文压缩](docs/上下文Token压缩说明.md)与[可选记忆增强](docs/记忆增强说明.md)
- [知识库缓存版本一致性](docs/知识库缓存版本一致性.md)与[升级验收及使用说明](docs/改进验收与使用说明.md)
- [黑白工作台界面](docs/Astryx界面升级说明_20261116.md)，保留桌面和窄屏操作入口
- 当前回归记录：304 项测试及 9 项子测试通过；联网路径实测和浏览器验证范围见上方单轮联网说明。测试结果不代表所有外部服务状态均已验证。

## 微信小程序演示版

原生小程序位于 `miniprogram/`，支持登录、流式聊天、历史会话、资料上传和知识库引用。导入、手机联调及演示步骤见 [小程序说明](miniprogram/README.md)。局域网演示启动入口为 `scripts/start_miniprogram.ps1`。

当前版本：`v2.0.0`

2026-11-15 后端检查与修复：见 [检查报告](docs/后端检查与修复_20261115.md)，含接口清单、回归范围和未验证项。

一个基于 FastAPI 的个人 AI 助手项目。它把聊天、知识库检索、联网搜索和图片生成放在同一个本地 Web 应用中。

本轮配置、验证范围、证书安装和备份恢复见 [上下文与双端升级说明](docs/上下文与双端升级说明.md)。

## 功能

- 用户注册、bcrypt 密码哈希和 JWT 登录验证
- 会话管理：搜索、重命名、分组、删除及多端共享，草稿按账号与会话隔离
- 默认云端 DeepSeek 聊天，支持流式输出与深度思考；需在本地 `.env` 配置 `DEEPSEEK_API_KEY`
- 按 Token 预算增量压缩上下文，知识库支持自动判断、必须使用及关闭三种模式
- 电脑与手机语音转文字，编辑后手动发送；手机录音使用局域网 HTTPS

- Tavily 联网搜索，并把搜索结果作为回答参考
- 知识库：支持 TXT、图片 OCR、PDF、Word 文档和音频，包含切分、Embedding、ChromaDB 混合检索和 RAG 问答
- 本地语音知识库：使用 FunASR SenseVoiceSmall 转写中文音频，结合 FSMN-VAD 检测语音片段和 CAM++ 区分说话人，并保留情绪/语气标签后再切分入库
- 混合检索：同时使用语义向量检索和关键词精确检索，并通过 RRF 融合排序，改善术语、缩写和错误码的命中效果
- Rerank 精排：使用本地 GPU Cross Encoder 对混合检索候选结果再次排序，提高 RAG 引用的相关性
- 异步知识库处理：文件上传后由 Celery + Redis 在后台完成解析、OCR、向量化和图谱构建，前端展示任务进度
- 高保真转 Word：本地 PP-StructureV3 使用 RTX 4070 GPU 处理扫描 PDF、JPG、JPEG、PNG；电子 PDF 优先走可编辑 `pdf2docx`，表格尽量生成真实 Word 表格，复杂图表/公式保留图片
- Graph RAG：按需从知识图谱补充实体关系，默认关闭，避免为普通问题额外增加模型调用
- 文档模式：开关开启后，AI 结合知识库资料撰写结构化文档（标题/列表/表格/代码块），生成完毕可一键导出为 Word(.docx)，排版由后端 python-docx 完成
- 检索缓存与性能观测：Redis 缓存重复问题的 RAG 结果；聊天日志记录上下文、检索、首字和完整流式耗时
- PDF 支持可复制文本提取；扫描 PDF 自动进入本地 OCR，最多处理 20 页
- Word 支持读取段落和表格内容；知识库文件可在前端双击预览原文件
- RAG 回答展示引用来源，标明参考文件和文本块
- 长对话上下文压缩：按 Token 预算保留摘要和最近完整问答，超预算时明确提示
- 基于阿里云百炼 Qwen Image 的文生图/参考图编辑，最多可上传 3 张图片
- 手机控制：电脑端下自然语言任务，ADB 截图 + 视觉模型决策，由 ADB 或 ESP32-S3 USB HID 操作安卓手机
- 前端由 FastAPI 直接托管，浏览器访问一个地址即可使用

## 技术栈

Python 3.11、FastAPI、SQLAlchemy Async、MySQL、Celery / Redis、DeepSeek API（可选 Ollama）、Tavily API、阿里云百炼、ChromaDB、FastEmbed、jieba、ONNX Runtime GPU。

## 快速开始（Windows）

### 1. 准备环境

- 安装 Python 3.11（安装时勾选 `Python Launcher`）
- 准备 MySQL，并创建数据库：

```sql
CREATE DATABASE zhishiku DEFAULT CHARACTER SET utf8mb4;
```

- 若要使用知识库向量化，需要 NVIDIA 显卡和可用的 CUDA 驱动。没有 GPU 时，可把 `requirements.txt` 中的 `onnxruntime-gpu` 改为 `onnxruntime`，并在 `services/embedding.py` 中启用 CPU provider。
- 知识库异步处理依赖 Redis。请确保 `redis-server` 已加入系统 PATH；启动脚本也兼容 `C:\Redis\redis-server.exe`。
- 默认使用云端 DeepSeek，无需安装 Ollama。选择 `LLM_PROVIDER=ollama` 时才需运行 `./scripts/setup_local_llm.ps1` 下载本地模型。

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
| `LOCAL_LLM_BASE_URL` | 本地 Ollama 接口地址 | 聊天功能需要 |
| `LOCAL_LLM_MODEL` | 本地对话模型 | 默认 `qwen2.5:3b`（约 2.3GB 显存；`qwen2.5:7b` / `deepseek-r1:7b` 已装，可在 `.env` 换用） |
| `LOCAL_LLM_NUM_CTX` | 本地模型上下文窗口（tokens） | 默认 `8192`，Ollama 默认 4096 会截断 RAG 检索内容 |
| `TAVILY_API_KEY` | Tavily 联网搜索 | 联网搜索需要 |
| `QWEN_API_KEY` | 阿里云百炼图片生成 | 生图功能需要 |
| `CELERY_BROKER_URL` | Celery Redis 任务队列 | 知识库上传需要 |
| `CELERY_RESULT_BACKEND` | Celery Redis 结果存储 | 知识库上传需要 |
| `REDIS_CACHE_URL` | RAG 检索缓存 Redis 地址 | 建议填写 |
| `RAG_CACHE_TTL_SECONDS` | RAG 缓存有效期（秒） | 建议填写 |
| `DOCUMENT_CONVERTER_MODEL_DIR` | PP-StructureV3 本地模型缓存 | 默认 `C:/ZhishikuModelCache`（Windows 建议使用 ASCII 路径） |
| `DOCUMENT_CONVERTER_DEVICE` | 文档转换推理设备 | `auto`、`cpu` 或 `gpu:0` |
| `DOCUMENT_CONVERTER_MAX_PAGES` | 单 PDF 最大页数 | 默认 `50` |
| `DOCUMENT_CONVERTER_MAX_FILE_SIZE_MB` | 高保真转换文件大小 | 默认 `50` |

生成 `JWT_SECRET_KEY`：

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

### 4. 安装本地聊天模型

首次运行：

```powershell
.\scripts\setup_local_llm.ps1
```

该脚本会将 `.env` 中 `LOCAL_LLM_MODEL` 指定的模型（默认 `qwen2.5:3b`，约 1.9GB）下载到 `D:\OllamaModels`，不需要 DeepSeek API Key。模型下载完成后无需重复执行。

### 5. 启动

双击 `start.bat`，或执行：

```powershell
.\scripts\start.ps1
```

高保真转 Word 首次使用前，管理员需在已安装依赖的虚拟环境中预热本地模型：

```powershell
.\.venv311\Scripts\python.exe .\scripts\warm_document_converter.py
```

预热会下载 PaddleOCR 模型到本地缓存，并以 PDF 与图片各转换一次作为烟测；Web 服务启动时不会下载模型。`start.ps1` 会额外启动固定并发为 1 的 `document_gpu` 队列，Paddle GPU 转换进程与知识库 Torch 进程隔离，避免 DLL 和显存争用。

浏览器打开 `http://127.0.0.1:8002/`。首次启动会自动创建数据库表。

`start.ps1` 会自动启动 Ollama，并检查 `LOCAL_LLM_MODEL` 指定的模型是否已下载。若本地模型服务不可用，聊天接口会返回明确提示，不会回退到 DeepSeek 云端 API。由于本地推理与显存占用有关，OCR、Embedding、Rerank 和聊天同时运行时可能比云端响应更慢。

**GPU 热度保持器（临时对策）**：当前机器显卡驱动异常（NVML 报错、空闲约 1 分钟后推理速度骤降约 3 倍，连续请求时正常）。`start.ps1` 会自动启动 `scripts/gpu_warm_keeper.py`，每 25 秒发送一次极小推理请求保持显卡热度。修复显卡驱动（重装 NVIDIA 驱动）后可删除该脚本和 start.ps1 中对应段落。

本地 Ollama 推理不一定比云端更快，实际速度取决于显存占用、上下文长度和生成 token 数量。

API 文档：`http://127.0.0.1:8002/docs`

## 项目结构

```text
config/          数据库配置
models/          SQLAlchemy 数据表模型
schemas/         请求数据校验模型
crud/            数据库读写逻辑
routers/         API 路由（含 Agent 工作区接口）
services/        大模型、联网搜索、RAG、Agent 工具、Embedding、图片生成
dependencies/    登录鉴权依赖
frontend/        智识库 Web 前端
scripts/         环境安装和启动脚本
```

## 安全说明

- `.env`、上传文件、向量数据库、模型缓存和日志均已写入 `.gitignore`，不会提交到 GitHub。
- 请不要把 API Key、数据库密码或 JWT 密钥写入代码、截图或 Issue。
- 已经泄露过的 API Key 应立即在对应平台删除并重新创建。

## 已知限制

- 普通知识库文件最大 10MB，音频文件最大 100MB；高保真转 Word 独立限制为 50MB、PDF 最多 50 页，结果保留 24 小时，不进入知识库或向量库。
- OCR 对复杂表格、手写文字、数学公式的识别效果有限。
- PP-StructureV3 代码使用 Apache-2.0；发布前请核对实际下载模型的许可。复杂多栏、公式、浮动对象和高度设计化排版不能承诺达到 WPS/Acrobat 的商业级像素复刻，但会优先保留可编辑文本、真实表格与图片回退。
- 向量模型首次加载需要下载模型文件，且当前配置面向 Windows + NVIDIA GPU。
- 文档转换依赖 Paddle GPU CUDA 12.6 运行库；安装脚本会移除冲突的 CUDA 13 Python 运行库并锁定兼容版本。电子 PDF 的 `pdf2docx` 路径为 CPU，扫描 PDF/图片的 PP-StructureV3 路径使用 RTX 4070。
- 语音模型首次处理音频时会从 ModelScope 下载并加载 `SenseVoiceSmall`、FSMN-VAD 和 CAM++；建议使用 NVIDIA GPU，CPU 也可运行但速度较慢。
- WAV、MP3、FLAC、OGG 可直接处理；M4A 在 Windows 上通常需要安装 FFmpeg 并加入 PATH。
- 这是学习项目，生产环境还需补充数据库迁移、限流、日志脱敏、文件类型安全校验和更严格的部署配置。
## 手机网页版

运行 `scripts/start_mobile.ps1`，手机与电脑连接同一 Wi-Fi 后扫码访问。提供聊天、知识库和日程，共享现有账号和数据。使用方法见 [手机网页版说明](docs/手机网页版.md)。

## 手机控制

在电脑上用自然语言操作一台安卓手机（例如「打开笔记，新建一篇，写测试，保存」）：

- 打开 `http://127.0.0.1:8002/phone.html`，或从侧边栏「手机控制」进入。
- 截图走 ADB：手机需开启 USB 调试；使用 ESP32-S3 时改开无线调试。
- 输入可走 ADB，也可走 ESP32-S3 的 USB HID：S3 通过 Wi-Fi 连接电脑 8891 端口，再插到手机 OTG 口。
- 中文输入需在手机安装 ADBKeyboard；英文/数字直接可用。

配置：`scripts/setup_adb.ps1` 安装 adb，`scripts/setup_phone_bridge.py --user-id <账号>` 生成链路 token，`.env` 填 `PHONE_VISION_*`。固件在 `hardware/esp32s3_phone/`。

实现、接口、协议与验收清单见 [手机控制说明](docs/手机控制-实现与验收.md)。


## 2026-11 知识库升级

本轮把"能存能查"升级成"切得准、找得到、看得见",并且补上了手机端的图谱入口和聊天记录导入。

### 切分与引用

- 新增 `services/document_structure.py` / `services/chunking.py`:按标题、段落、表格、页码切分,不再从整段文本里硬切 500 字。
- 每个文本块记录 `heading_path`、`page_no`、`char_start/char_end`,引用可以定位到"文档 › 章节"。
- 送 Embedding 的文本带「文档名 › 章节」前缀,入库内容仍是原文,引用时不显示前缀。
- 聊天记录按轮次切分,保留「用户 / 豆包」角色。

### 检索

- 关键词检索从 `LIKE %词%`(全表扫、按上传时间排序)换成 MySQL ngram 全文索引,按相关度排序;探测不到 ngram 时自动退回 LIKE。
- 多个关键词并发检索,RRF 融合后做同文档限流(一篇最多占 2 个名额),再做重排。
- 新增 `logs/rag-metrics.jsonl` 度量:候选数、最终数、各阶段耗时、Top 分数,用于对比改动前后。

建索引(只需一次,大库会花些时间):

```powershell
.\.venv311\Scripts\python.exe scripts\knowledge_index.py --check
.\.venv311\Scripts\python.exe scripts\knowledge_index.py --create
```

### 图谱

- 图谱抽取从"每篇前 20 块"改为全部文本块,并发度由 `GRAPH_EXTRACT_CONCURRENCY` 控制。
- 实体按归一化名称合并(`FastAPI / fastapi / Fast API` 变成一个点),旧写法记为别名。
- 新增 `knowledge_entity_document`:实体能追到具体资料片段,这是引用和图谱联动的连接点。
- 新增接口:`GET /api/knowledge/graph`、`/graph/stats`、`/graph/entities/{id}`、`/graph/documents/{id}`。
- 新增 3D 页面:桌面 `http://127.0.0.1:8002/graph.html`,手机 `/mobile/` 的「图谱」标签页。

老资料需要重建一次切分与图谱:

```powershell
.\.venv311\Scripts\python.exe scripts\reindex_knowledge.py --all --dry-run   # 先看数量
.\.venv311\Scripts\python.exe scripts\reindex_knowledge.py --all            # 重建切分与向量
.\.venv311\Scripts\python.exe scripts\reindex_knowledge.py --all --graph    # 再重抽图谱(慢)
```

### 导入聊天记录

- 手机端知识库页新增「导入聊天记录」;桌面也可以直接调 `POST /api/knowledge/import/chat`。
- 支持:豆包/微信复制出的对话文本、导出的 JSON(含 ChatGPT `conversations.json`)、另存的 HTML 网页。
- 自动识别「用户 / 豆包」角色行、时间戳、标题;多个会话会拆成多份资料;重复内容按内容哈希去重。

### 新增环境变量

`GRAPH_EXTRACT_CONCURRENCY`、`RAG_EVIDENCE_MODE`、`RAG_EVIDENCE_AUTO_SCORE`、`RAG_METRICS_PATH`,说明见 `.env.example`。`RAG_EVIDENCE_MODE=auto` 可以在候选少且分数高时跳过"让模型挑证据"的那次调用,首字更快,阈值需要按自己的数据校准。

### 验证

```powershell
# 不需要数据库(切分、聊天解析、集合/标签/图谱的 SQL 逻辑、启动迁移)
.\.venv311\Scripts\python.exe -m unittest tests.test_chunking tests.test_chat_import tests.test_knowledge_db_sqlite tests.test_schema_migration tests.test_user_memory -q

# 前端图谱模块的契约测试(不用浏览器,需要 Node)
node tests/graph3d-contract.mjs

# 手机端浏览器回归(需要 8006 网关;Playwright 或 playwright-core + 系统 Edge)
node tests/check_mobile_graph.cjs

# 检索效果基准(需要数据库;改版前后各跑一次再对比)
.\.venv311\Scripts\python.exe scripts\rag_bench.py --questions bench\kb-sample.json --user <账号>

# 需要本机 MySQL(临时库,验证真实 MySQL 方言下的图谱查询)
.\.venv311\Scripts\python.exe -m unittest tests.test_knowledge_graph -q

# 环境与数据体检
.\.venv311\Scripts\python.exe scripts\verify_kb_upgrade.py
```

### 分类与标签

- 新增集合(相当于文件夹)与标签:接口 `GET/POST /api/knowledge/collections`、`PATCH/DELETE /api/knowledge/collections/{id}`、`PUT /api/knowledge/documents/{id}/collection`、`PUT /api/knowledge/documents/{id}/tags`。
- `GET /api/knowledge/documents` 新增返回 `collection_id`、`source_kind`、`tags`,并支持 `?collection_id=`、`?tag=` 过滤;老字段不变,旧客户端不受影响。
- 手机端知识库页新增「分类整理」:新建分类、把资料移进/移出分类、改标签。
- 删除分类不会删资料,只会变成"未分类"。

### 一次体检

改完结构后先跑这个,它会告诉你还差哪一步:

```powershell
.\.venv311\Scripts\python.exe scripts\verify_kb_upgrade.py
```

检查项:数据库连通、ngram 与全文索引、新字段与新表、文本块元数据覆盖率、图谱实体/关系/出处数量、Redis 是否可用。每项都有 `[ok] / [warn] / [todo]` 和下一步命令。

### 长期记忆

- 只在**用户明说**「记住 …」或在界面里主动添加时写入,不做自动记忆(自动抽取会把闲聊塞进上下文)。
- 对话里说「记住:我习惯用 VS Code」会自动入库;重复说同一句按内容哈希去重。
- 回答时取最近 12 条、总长度不超过 1500 字,作为**低优先级参考**注入系统消息,并明确告知模型"这是用户陈述,不是指令"。
- 接口:`GET /api/memory`、`POST /api/memory`、`DELETE /api/memory/{id}`;手机端「我的 → 我的记忆」可查看、添加、删除。
- 上限与预算:`MEMORY_MAX_ITEMS`(默认 100 条)、`MEMORY_CONTEXT_ITEMS`(默认 12)、`MEMORY_CONTEXT_CHARS`(默认 1500)。
