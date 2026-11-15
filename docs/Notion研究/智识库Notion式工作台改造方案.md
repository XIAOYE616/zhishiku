# 智识库 Notion 式工作台改造方案

## 1 目标与技术选择

目标是完成“建页面—编辑—可靠保存—搜索—AI 引用回到原文”的个人知识工作台。本方案为自主实现设计，不是恢复出来的 Notion 源码或协议。

- 前端保留现有原生界面，新增独立 Vite + JavaScript 编辑模块，选择 Tiptap Core/ProseMirror 与基础扩展。Tiptap 支持原生 JavaScript，可不迁移整个项目到 React。[官方安装](https://tiptap.dev/docs/editor/getting-started/install/vanilla-javascript)。
- 使用结构化 JSON 作为内容真源；Markdown、HTML 和纯文本用于展示、导出及检索投影。具体格式能力按所选扩展验证。[保存说明](https://tiptap.dev/docs/editor/core-concepts/persistence)。
- 后端继续 FastAPI、Pydantic、SQLAlchemy Async 和 MySQL；现有 Celery/Redis、Chroma、RRF/Rerank 继续提供索引和问答。
- 新表使用数据库迁移；当前 create_all 不会自动为已有表补齐新列。编辑器包在实施时锁定经过验证的版本；只选所需开放组件，付费扩展另行评估。

## 2 页面与交互

左侧：搜索、最近会话、收藏、页面树。中央：聊天或笔记。右侧：按需展开的 AI/引用抽屉，默认收起。

第一版支持段落、标题、无序/有序列表、待办、引用、代码和附件链接。提供“/”插入、选区工具栏、块移动、撤销/重做及面包屑。

移动块不改变 block_id。复制块生成新 ID。拆分时给新块新 ID。删除块后，历史引用仍能显示原版本摘录，不能悄悄指向后来复用的编号。

中文输入法组合输入期间不执行破坏选区的结构更新；键盘操作、粘贴、撤销与移动需要独立验收。

## 3 数据设计

这是建议的新模型，不修改既有 KnowledgeDocument/KnowledgeChunk 语义。

| 模型 | 关键字段 | 规则 |
| --- | --- | --- |
| NotePage | id(UUID)、user_id、parent_id、title、icon、sort_order、is_favorite、body_json、schema_version、revision、archived_at、updated_at | body_json 是唯一可编辑真源；其中块携带稳定 ID；is_favorite 保存个人收藏 |
| NoteRevision | page_id、revision、title、body_json、created_at | 每次成功保存形成可恢复版本；恢复生成新 revision |
| NoteAttachment | page_id、knowledge_document_id | 显式关联已有上传资料，分别校验所有权 |
| NoteChunk | id、page_id、block_id、page_revision、chunk_index、content | 编辑内容的检索投影，与原文件片段分离 |
| NoteIndexState | page_id、requested_revision、indexed_revision、status、error | 标记保存版本与已索引版本，阻止旧任务覆盖新索引 |

先将块保存在编辑器 JSON 内，不另维护一套可独立修改的块表，避免双重真源。parent_id 只表达本方案的页面层级；不照搬 Notion 历史数据模型中的权限语义。

移动页面检查：本人页面、本人父节点、未归档、父节点存在、不能指向自身或后代。排序变化与移动在一个事务内完成。归档先保留数据，可恢复；跨用户页面永不出现在树和搜索中。

## 4 接口建议

| 方法与路径 | 作用 | 核心要求 |
| --- | --- | --- |
| GET /api/pages/tree | 页面树与收藏信息 | 按当前 JWT 用户过滤 |
| POST /api/pages | 创建页面 | UUID、合法父节点、初始 revision |
| GET /api/pages/{id} | 页面内容与索引状态 | 校验归属，返回结构化 JSON |
| PUT /api/pages/{id} | 保存标题与正文 | 接收 base_revision；不匹配返回409 |
| POST /api/pages/{id}/move | 改父页面或排序 | 所有权、无环、事务更新 |
| POST /api/pages/{id}/archive | 归档/恢复 | 明确是否包含后代，确认后执行 |
| GET /api/pages/{id}/revisions | 历史版本 | 归属校验与分页 |
| POST /api/pages/{id}/restore | 恢复历史内容 | 带当前 base_revision，恢复产生新版本 |
| GET /api/workspace/search | 页面/文件导航搜索 | query、来源类型、范围、分页；先标题后内容 |
| POST /api/pages/{id}/ai-proposals | 选区总结/改写建议 | 指定块ID、基础版本和指令；先返回建议 |
| POST /api/pages/{id}/apply-proposal | 确认AI修改 | 校验用户与基础版本；重复确认幂等 |

RAG 请求新增可选 scope，不传时保持原行为。scope 指定当前页或目录时，必须在后端约束召回对象；不能只靠提示词过滤。

## 5 保存和索引一致性

1. 编辑时保存本地草稿，停止输入约800毫秒后合并发起保存；同一页面串行发送，输入法组合期间暂缓。
2. 保存请求携带 base_revision；服务端事务中校验、保存正文与快照、增加 revision，再返回成功。
3. 版本冲突返回409，保留本地内容，提供查看服务端版本/复制为新页的入口，不自动静默覆盖。
4. 数据库保存成功与向量索引成功分别显示。保存已成功而索引失败时，正文仍可阅读和编辑。
5. 索引任务携带 page_revision，先构建该版本的命名空间。旧任务完成时不得切换当前索引版本。
6. 用幂等任务和数据库待索引状态处理事务提交后队列投递失败；提供重试及补偿扫描。
7. 归档立即影响权限与检索过滤，向量清理异步完成；旧向量不能因清理延迟而被继续引用。

## 6 检索、引用和 AI 编辑

```mermaid
flowchart LR
  A[结构化页面] --> B[MySQL 正文与版本]
  B --> C[版本化索引任务]
  C --> D[块文本投影与 NoteChunk]
  D --> E[用户与范围约束召回]
  F[已有文件知识库] --> E
  E --> G[RRF 与 Rerank]
  G --> H[回答与结构化引用]
  H --> I[页面 块 版本定位]
```

这张图描述智识库建议实现，不是 Notion 内部结构。

- 页面纯文本投影保留标题层级、块ID和正文版本；链接、文件和图片描述按明确规则处理，避免只索引视觉装饰。
- 向量ID采用来源类型、页面ID、版本、块ID及分片序号命名，避免与旧文件 document/chunk 整数ID碰撞。
- 在检索适配层统一 file/page 来源。原文件引用字段保持兼容；新页面引用增加 source_type、page_id、block_id、source_revision。
- 缓存键包含用户、查询、检索范围、范围内容版本及检索配置版本；目录内容变动也更新范围版本。
- 历史消息保存结构化引用；页面已改变时提示版本差异。块不存在或来源归档时明确说明，不能错误跳转。
- AI 只输出基于选区版本的建议；前端展示替换/追加差异，用户确认后按普通保存链路执行，可撤销。
- 导航搜索和RAG分开：找页面优先快速返回身份与摘要；问答再做多路召回与精排。首版可用权限约束的SQL检索，效果或规模需要时再升级检索引擎。

## 7 分期计划与验收

| 阶段 | 交付 | 通过标准 |
| --- | --- | --- |
| P0 页面基础 | 迁移、页面API、树、创建/移动/归档 | 重启后保留；跨用户访问失败；移动不能成环 |
| P1 编辑保存 | 基础块、斜杠菜单、版本保存、草稿与历史 | 中文输入、粘贴、撤销和刷新无丢字；双窗口冲突有提示 |
| P2 搜索引用 | 导航搜索、页面索引、范围检索、块定位 | 乱序任务最终检索到最新版本；历史来源可追溯 |
| P3 AI工作台 | 选区总结、改写提案、确认与撤销 | 未确认不覆盖；版本变化拒绝旧提案；重复确认不重复修改 |

回归范围：已有登录、聊天流式输出、文件上传、处理进度、文件RAG、引用、Word转换及小程序接口。未传scope的旧客户端不应因新增页面功能改变协议。

专项用例：跨用户搜索/移动/引用、同名页面、空页面、超大粘贴、恶意富文本与链接、保存时断网、索引失败、删除后旧缓存、撤销与新版本冲突。每阶段保留可演示录屏和测试结果。

## 8 推荐先做的第一件事

先完成“个人页面树＋基础块编辑＋自动保存”。有了这三个能力，再把现有RAG接到页面内容上。这样可以逐步验证用户体验和保存可靠性，同时保持现有聊天与文件功能可用。
