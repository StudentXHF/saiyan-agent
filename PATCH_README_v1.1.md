# 赛研智办 v1.1 本地模型长上下文超时修复

本补丁针对真实模式在完成多次 `read_public_url` 后，下一轮模型规划请求长时间超时的问题。

## 修改内容

1. 网页内容注入模型的默认上限由 16000 字符降为 6000 字符。
2. 单次工具结果注入模型的默认上限由 30000 字符降为 8000 字符。
3. 新增 `MODEL_MAX_TOKENS`，默认 1536。
4. 新增 `MODEL_DISABLE_THINKING`，仅当服务端直接支持 `disable_thinking` 字段时开启。
5. 新增 `MODEL_EXTRA_BODY_JSON`，可透传服务端专用 JSON 参数。
6. 模型请求和工具调用统计在执行中实时写入 SQLite；即使任务中途超时，也不再错误显示 0 次调用。
7. 成功模型响应会追加 `ok` 事件，便于区分“正在等待”和“已返回”。

## 推荐 .env（Qwen 本地接口）

```env
REQUEST_TIMEOUT_SECONDS=180
MODEL_MAX_TOKENS=1536
MAX_PAGE_EXCERPT_CHARS=6000
MAX_TOOL_MESSAGE_CHARS=8000
```

如果您的服务端**直接支持**请求体字段 `disable_thinking: true`，再加入：

```env
MODEL_DISABLE_THINKING=true
```

否则保持：

```env
MODEL_DISABLE_THINKING=false
```

并可按服务端实际规范使用 `MODEL_EXTRA_BODY_JSON`。例如某些 Qwen/vLLM 接口使用：

```env
MODEL_EXTRA_BODY_JSON={"chat_template_kwargs":{"enable_thinking":false}}
```

不要同时随意开启两种关闭思考方式；优先采用您模型网关实际支持的一种。

## 应用补丁后

1. 保留您现有 `.env`，不要把真实 API Key 放入任何共享压缩包。
2. `Ctrl+C` 停止当前服务器。
3. 重新运行 `start.bat`。
4. 新建一个“真实模式”任务再测试；不要继续使用旧任务判断新补丁是否生效。
