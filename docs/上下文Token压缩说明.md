# 上下文 Token 压缩

当前默认配置：

```dotenv
CHAT_INPUT_BUDGET=24000
CHAT_COMPRESSION_TRIGGER_RATIO=0.8
CHAT_RECENT_BUDGET=8000
```

达到 19,200 Token 时尝试压缩旧对话。24,000 是应用设置的输入预算，
不是模型上下文窗口的声明；模型输出另有上限，配置输入预算时应预留输出空间。
可用 `CHAT_HISTORY_THRESHOLD` 显式覆盖触发值；通常不需要配置它。

## 计数和保留规则

- DeepSeek 文本使用官方离线 tokenizer；角色和消息封装额外留安全余量。
  API 返回的 usage 仍是服务端实际用量的最终依据。
- 开始处理历史时，计入系统提示与已有摘要；检索、记忆、时间和联网资料
  准备后，再统计完整输入，必要时继续压缩历史。
- 保留当前问题及近期完整对话轮次，按 Token 预算选择，不固定保留6轮。
- 旧历史生成增量摘要，摘要最长2,000文本Token；摘要输入过长时分批处理。
  全部分批成功后才发布新的摘要游标，原始消息不删除。
- 外部证据不作为历史摘要输入。压缩失败保留原上下文，同次请求不重复尝试
  已失败的压缩；若仍超过硬预算，返回413，避免静默截断当前问题。
- 如果摘要写入数据库失败，回滚并返回503，避免在无效事务中继续生成；原始消息保留。
- 单个超长轮次可能无法通过压缩历史解决，应缩短问题或拆分材料。

## 初始化与验证

```powershell
.\.venv311\Scripts\python.exe scripts/setup_chat_tokenizer.py
.\.venv311\Scripts\python.exe -m pytest tests/test_chat_upgrade.py tests/test_context_token_budget.py -q
```

安装脚本只从 DeepSeek 官方链接下载数据，校验固定 SHA256，不执行下载的 Python。
分词器保存在忽略提交的 `.model-cache/deepseek-tokenizer/`；聊天期间不自动下载。
若文件或依赖缺失，会明确记录 `token_counter=estimated` 并使用保守估算。
其他模型应通过 `CHAT_TOKENIZER_PATH` 指定相匹配的 tokenizer.json。

日志中可查 `chat_compression`、`input_counted_tokens` 与 `llm_usage`。
修改配置或源码后，需要重启对应服务进程才能加载。
