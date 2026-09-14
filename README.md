# 赛研智办——大学生竞赛全流程自主执行智能体

> 参赛方向：2026 AI杭州·码动未来——AI模型智能体创新大赛 / 高校组 / AI＋超级智能体赛道  
> 当前版本：本地可运行 MVP，默认只监听 `127.0.0.1`，不需要 GPU，也不要求 Node.js。

## 1. 项目能做什么

赛研智办面向大学生与研究生的“参赛事务管理”场景，将原本分散的比赛检索、资格核验、信息比对、计划制定、材料检查和结果导出串成一条可验收流程：

**输入个人条件和目标 → 生成执行计划 → 获取/读取赛事来源 → 核验字段与冲突 → 硬性资格筛选 → 解释性排序 → 生成倒排计划和材料草稿 → 本地任务管理 → 导出成果。**

当前版本明确不做：自动报名、自动缴费、自动发邮件、自动代做具体竞赛解题。

## 2. 两种运行模式

### A. 离线示例模式

- 不需要任何 API 密钥。
- 读取 `sample_data/competitions.json` 中**明确标注为模拟数据**的赛事。
- 使用本地确定性规则执行资格筛选、适配排序、计划生成和导出。
- 页面始终显示“**离线示例，非实时检索**”。
- 不会把本地规则伪装成大模型调用。

适合：首次安装、评委快速体验、无网络/无密钥演示。

### B. 真实模式

- 需要配置支持 OpenAI 兼容 `chat/completions` 且支持 `tool_calls` 的模型接口。
- 可选配置 Tavily 搜索服务。
- 未配置搜索服务时，自动降级为“**用户提供官方网址或上传通知**”模式，不会伪造联网检索。
- 模型提出工具调用 → FastAPI 后端执行真实工具 → 工具结果返回模型 → 模型继续决策 → 最后通过 `submit_results` 工具交付结构化结果。
- 模型接口不支持工具调用、密钥无效、超时等情况都会明确报错，不会静默切换到假结果。

## 3. 最短启动步骤

### Windows 推荐

1. 安装 Python 3.11 或更高版本。
2. 解压项目 ZIP。
3. 双击 `start.bat`。
4. 浏览器打开：`http://127.0.0.1:8000`
5. 第一次建议先用“离线示例”验证完整流程。

> `start.bat` 已在 Windows 实机验证：双击后会复用现有虚拟环境、跳过已满足的依赖安装，并打开本地页面；若 8000 端口上的赛研智办已运行，则直接打开现有服务。

### Windows 手动启动

```bat
cd 项目目录
py -3 -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### macOS / Linux

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## 4. 真实模式配置

复制：

```text
.env.example → .env
```

填写：

```env
API_BASE_URL=https://api.openai.com/v1
API_KEY=你的密钥
MODEL=支持tool_calls的模型名
```

如需要自动搜索赛事，再填写：

```env
SEARCH_PROVIDER=tavily
SEARCH_API_KEY=你的Tavily密钥
```

### 安全说明

- `.env` 已加入 `.gitignore`。
- API 密钥只在 FastAPI 服务端读取。
- 前端源码不包含 API 密钥。
- 服务端日志不会主动输出密钥。
- 默认监听 `127.0.0.1`，不会自动暴露到公网。

## 5. 成本与执行限制

`.env` 可配置：

- `MAX_AGENT_STEPS`：最大智能体循环步数。
- `MAX_MODEL_REQUESTS`：单任务最大模型请求数。
- `MAX_SEARCH_REQUESTS`：单任务真实搜索请求上限。
- `MAX_PAGE_REQUESTS`：单任务公开网页读取上限。
- `REQUEST_TIMEOUT_SECONDS`：模型/搜索/网页读取超时。
- `MODEL_MAX_TOKENS`：Agent 探索轮最大输出 Token。
- `FINALIZATION_MAX_TOKENS`：严格 JSON 收尾轮最大输出 Token。
- `FINALIZATION_MAX_ATTEMPTS`：收尾输出被截断或 JSON 非法时的有限重试次数。
- `MAX_PAGE_EXCERPT_CHARS` / `MAX_TOOL_MESSAGE_CHARS` / `MAX_FINALIZATION_EVIDENCE_CHARS`：注入模型上下文的证据上限。
- `MAX_UPLOAD_MB`：上传文件大小限制。
- `MAX_WEB_BYTES`：单次网页读取最大字节数。
- `MAX_REDIRECTS`：网页重定向上限。

页面显示本任务真实观测到的：模型请求次数、工具调用次数、Token 统计（仅当模型服务商返回 usage 时）。**模型账户剩余额度和单价如果未知，不会编造。**

## 6. 支持的输入来源

真实模式可使用：

- 可配置搜索服务发现候选赛事。
- 用户提供的公开 HTTP/HTTPS 官方网址。
- 文本型 PDF。
- TXT。
- Markdown。

当前不做 OCR。若 PDF 可提取文本很少，会提示“可能为扫描件，需要人工核验或提供文本版”。

## 7. 核验与推荐原则

每个赛事尽量保留：

- 名称、主办方、官网。
- 参赛身份限制。
- 团队人数。
- 指导教师要求。
- 报名截止和作品截止（分开）。
- 线上/线下要求。
- 报名费。
- 奖励拆分：现金 / 算力 / 代金券 / 实物。
- 获奖席位。
- 作品与附件要求。
- 来源、查询时间、短证据。
- 未确认事项和来源冲突。

推荐先做硬筛选，再排序。结果状态包括：`推荐`、`有条件推荐`、`不符合`、`信息不足`。适配分只表示条件匹配，不表示获奖概率。

## 8. 导出文件

页面“生成导出文件”会在 `exports/` 实际生成：

- Markdown 调研报告。
- CSV 赛事对比表（UTF-8 BOM，且做公式注入防护）。
- JSON 结构化结果。
- 参赛计划与材料草稿 Markdown。
- ZIP 参赛准备包（包含以上成果）。

## 9. 自动化测试

```bash
pytest
```

本交付实际运行结果记录见：`实际测试记录.md`。

覆盖：

- 离线模式无密钥完整执行。
- API 缺失、无效、超时明确提示。
- 搜索不可用明确降级。
- 过期赛事不再推荐。
- 身份/团队/导师等硬条件识别。
- 奖金不明、来源冲突保持不确定。
- 私网/localhost/云元数据地址阻断。
- 不支持文件类型提示。
- 历史任务保存读取。
- Markdown/CSV/JSON/ZIP 导出。
- CSV 公式注入防护。
- 前端无密钥字面量泄露。

## 10. 目录结构

```text
saiyan_agent/
├─ app/                      FastAPI 后端、Agent、工具、安全、导出
├─ static/                   原生 HTML/CSS/JS 工作台
├─ sample_data/              明确标注的模拟赛事数据
├─ tests/                    自动化测试
├─ data/                     SQLite 数据目录（运行后生成数据库）
├─ uploads/                  本地上传文件目录
├─ exports/                  导出成果目录
├─ docs/                     补充设计资料
├─ requirements.txt
├─ .env.example
├─ start.bat
├─ README.md
├─ 项目说明书.md
├─ 架构与关键流程说明.md
├─ 3-5分钟演示视频讲解稿.md
├─ 参赛材料清单.md
├─ 已知限制与未完成功能.md
├─ 依赖和引用来源说明.md
└─ 实际测试记录.md
```

## 11. 常见问题

### Q1：为什么真实模式提示“未配置搜索服务”？
这不是故障。没有 `SEARCH_API_KEY` 时系统会降级为“用户提供官方网址/上传通知”，仍可使用模型做真实工具调用和结构化核验。

### Q2：为什么真实模式提示模型不支持 `tool_calls`？

如果第一轮没有任何 `tool_calls`，且尚未执行真实取证工具，项目会明确停止，不会把普通聊天结果伪装成联网调研。若前面已经完成真实搜索/网页读取/上传解析，后续某轮改为普通文本，项目会只依据本任务工具证据执行无工具严格 JSON 收尾，并再次校验来源和本地硬规则。

部分 Qwen/vLLM 网关虽然接受 `disable_thinking`，但仍会把输出预算全部用于 `reasoning_content`。此时可按网关支持情况配置：

```env
MODEL_DISABLE_THINKING=false
MODEL_EXTRA_BODY_JSON={"chat_template_kwargs":{"enable_thinking":false}}
```

事件日志会显示 `finish_reason` 和正文/推理字符数等安全诊断信息，不记录响应正文、Authorization 或 API Key。

### Q3：为什么扫描 PDF 读不出来？
当前 MVP 只处理文本型 PDF，不做 OCR。扫描件应先转成可搜索文本或提供 TXT/Markdown 版本。

### Q4：能否直接部署公网？
可以自行部署，但当前版本首先按本地竞赛演示设计。正式公网部署前请补充登录鉴权、CSRF/限流、生产级反向代理、HTTPS、持久化备份和更严格的内容安全策略。

### Q5：能否自动报名？
当前版本有意不实现。项目定位是参赛事务管理与成果准备，不代替用户做报名、缴费和外部发送动作。
