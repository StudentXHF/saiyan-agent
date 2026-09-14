# v1.2 Agent 收尾与搜索预算修复

本补丁针对真实模式中“模型不断继续搜索/读取，达到 MAX_AGENT_STEPS 后仍未调用 submit_results”的问题。

## 修复内容

1. 倒数第二个模型决策开始，不再向模型暴露 `search_competitions`，避免继续扩展检索。
2. 最后一个模型决策只暴露 `submit_results`，要求模型基于已有证据交付当前最佳结构化结果。
3. 最后两步注入明确的执行预算提醒：缺失字段写入 `unconfirmed`，来源冲突写入 `conflicts`，不再为了补齐信息无限搜索。
4. 新增 `MAX_SEARCH_REQUESTS`，默认每个任务最多 4 次真实搜索请求。
5. 保留 v1.1 的长上下文截断、关闭思考参数支持和运行中调用统计持久化。

## 建议 .env

```env
REQUEST_TIMEOUT_SECONDS=180
MODEL_MAX_TOKENS=1536
MODEL_DISABLE_THINKING=true
MAX_PAGE_EXCERPT_CHARS=6000
MAX_TOOL_MESSAGE_CHARS=8000
MAX_SEARCH_REQUESTS=4
MAX_AGENT_STEPS=8
MAX_MODEL_REQUESTS=8
```

不建议仅通过不断增大 `MAX_AGENT_STEPS` 解决循环搜索问题，因为这会增加模型与搜索调用成本，且不能保证模型最终提交。
