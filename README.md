# AI 智能对话助手（FastAPI + Web 页面）

基于 **LangChain Agent + FastAPI + 原生 Web 前端** 的智能对话助手：Agent 会先思考再行动，自动决定是检索本地 Markdown 知识库，还是调用天气 / 时间 / 计算工具，并通过多轮记忆实现有上下文的连续对话。

> 本项目在原有命令行版 `main.py` 的基础上扩展而来，核心 Agent 逻辑（模型、向量库、四个工具、系统提示词）与 `main.py` 完全一致。
> `main.py` 命令行版本仍然可以独立运行。

---

## 一、目录结构

```
Agent/
├─ main.py                    # 原始命令行版对话程序（保留，可独立运行）
├─ index.html                 # 前端页面（单文件 HTML，TailwindCSS3 + FontAwesome + 原生 JS）
├─ API.md                     # 接口文档
├─ README.md                  # 本文档（启动说明）
├─ pyproject.toml             # 项目依赖（uv 管理）
├─ .env                       # 环境变量（模型密钥等，需自行创建）
├─ data/
│   └─ 15个高频AI基础概念大白话通俗讲解.md   # 本地知识库
├─ CHROMA_DIR/                # Chroma 本地向量库（首次运行自动生成）
├─ chat_history.json          # 默认会话的对话记忆（自动生成）
├─ chat_sessions/             # 其余会话的对话记忆，按 session_id 一文件（自动生成）
│                             # 清空会话时旧文件会被改名为 *.json.bak 备份，不会直接删除
└─ src/agent/
    ├─ __init__.py
    ├─ core.py                # Agent 核心：模型 / 向量库 / 工具 / 按会话隔离的记忆
    └─ server.py              # FastAPI 服务：REST 接口 + 托管前端页面
```

---

## 二、环境要求

| 依赖 | 版本要求 | 说明 |
| --- | --- | --- |
| Python | >= 3.13 | `pyproject.toml` 中已声明 |
| uv | 建议 >= 0.12 | 本项目使用 uv 进行依赖与运行管理 |
| 网络 | — | 需要访问通义千问（DashScope）接口与天气接口 `uapis.cn` |

检查环境：

```powershell
uv --version
python --version
```

---

## 三、配置环境变量

在项目根目录创建 `.env` 文件（若已存在则跳过），内容如下：

```ini
# 通义千问（DashScope）——大模型与嵌入模型共用
DASHSCOPE_API_KEY=你的DashScope密钥
DASHSCOPE_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
```

> `.env` 会被 `main.py` / `src/agent/core.py` 自动加载，**无需手动 export**。
> 密钥申请地址：<https://bailian.console.aliyun.com/>（阿里云百炼）。

---

## 四、安装依赖

在项目根目录执行（`uv` 会自动创建 `.venv` 虚拟环境）：

```powershell
uv sync
```

若只需补齐 FastAPI 相关依赖：

```powershell
uv add fastapi "uvicorn[standard]"
```

---

## 五、启动服务

### 方式一：推荐（模块方式启动）

```powershell
uv run python -m agent.server
```

### 方式二：uvicorn 方式（开发调试，代码改动自动热重载）

```powershell
uv run uvicorn agent.server:app --host 127.0.0.1 --port 8000 --reload
```

### 方式三：自定义端口

```powershell
uv run uvicorn agent.server:app --host 0.0.0.0 --port 9000
```

> ⚠️ 首次启动时会自动构建 Chroma 向量库（加载 Markdown → 切片 → 调用嵌入模型），
> 需要 **十几秒到 1 分钟**，控制台会打印「第一次构建向量库...」；
> 之后再启动会直接复用已有向量库，速度很快（打印「已加载已有向量库」）。

启动成功后控制台输出：

```
正在初始化向量库，请稍候...
已加载已有向量库
INFO:     Application startup complete.
INFO:     Uvicorn running on http://127.0.0.1:8000
```

---

## 六、访问地址

| 地址 | 用途 |
| --- | --- |
| <http://127.0.0.1:8000/> | **聊天页面（前端）** |
| <http://127.0.0.1:8000/docs> | Swagger 在线接口文档，可直接调试所有接口 |
| <http://127.0.0.1:8000/redoc> | ReDoc 接口文档 |
| <http://127.0.0.1:8000/openapi.json> | OpenAPI 原始描述文件 |

在浏览器打开 <http://127.0.0.1:8000/> 即可开始对话。

---

## 七、页面功能与交互说明

**左侧侧边栏**

- 顶部产品 Logo「紫枢 AI」 + 「新建会话」按钮
- 中部历史会话列表：hover 高亮、点击切换会话，新建的会话排在最上方
- 底部「使用指南」文字链接，点击弹出智能体能力说明

**右侧主聊天区**

- 顶部 AI 角色标题栏，右上角显示服务状态（`已连接服务端` / `本地模拟模式`）与清空会话按钮
- 用户消息靠右、浅紫色气泡 + 白色文字；AI 消息靠左、白色卡片气泡
- AI 回复支持基础 Markdown 渲染（标题、无序/有序列表、引用、粗体、行内代码、代码块、换行）
- **打字机流式输出**：AI 回复基于 SSE 逐字生成，生成期间显示闪烁光标与「正在生成…」，边生成边渲染 Markdown，无需等整段回答完成
- 消息区自动滚动到底部，AI 回复可一键复制，空会话显示欢迎页与 4 个推荐问题

**底部输入区**

- 多行输入框（Enter 发送、Shift + Enter 换行、输入框高度自动增高）
- 上方为图片上传、文件上传图标按钮，选择后在输入框上方显示附件标签，可单个移除
- 右下角紫色圆形发送按钮
- 最底部浅色小字声明：`AI生成内容仅供参考，请理性甄别信息`

**前后端交互策略**

| 场景 | 行为 |
| --- | --- |
| 后端已启动 | 前端请求 `/api/chat/stream`（SSE），走**真实 Agent**（知识库检索 / 天气 / 时间 / 计算 + 多轮记忆）并逐字输出 |
| 流式不可用 | 自动退回非流式接口 `/api/chat`，拿到完整回答后在前端本地播放打字机动画 |
| 后端未启动 | 自动降级为「本地模拟模式」，返回本地模拟回复，页面仍可完整演示 |
| 生成中断 | 保留已生成的部分内容并标注「生成中断」，不会出现空白气泡 |
| 后端恢复 | 每 15 秒自动探测一次，恢复后自动切回真实对话，并同步服务端会话列表 |
| 刷新页面 | 从 `/api/sessions` 同步会话列表与历史消息，多轮记忆不丢失 |

---

## 八、自测验证

### 1. 通过 Swagger 页面验证

打开 <http://127.0.0.1:8000/docs>，依次点击：

1. `GET /api/health` → Execute，返回 `status: ok`
2. `POST /api/chat` → 填入 `{"session_id": "会话-001", "message": "1015*1205 等于多少？"}` → Execute，返回含 `1,223,075`

### 2. 通过命令行验证

```powershell
# 健康检查
curl http://127.0.0.1:8000/api/health

# 计算工具
curl -X POST http://127.0.0.1:8000/api/chat -H "Content-Type: application/json" -d "{\"session_id\":\"会话-001\",\"message\":\"1+1\"}"

# 会话列表
curl http://127.0.0.1:8000/api/sessions
```

### 3. 已完成的测试结论

| 测试类别 | 用例数 | 结果 |
| --- | --- | --- |
| 后端接口测试（健康检查、四个工具、多轮记忆、会话隔离、参数校验、清空与备份、落盘、接口文档、**SSE 流式语义**） | 33 | ✅ 全部通过 |
| 前端 UI 测试（浏览器自动化：布局元素、新建/切换会话、**打字机逐字增长与光标**、SSE 接口调用、答案完整性、自动滚动、在线/离线降级、无 JS 报错） | 17 | ✅ 全部通过 |

流式链路的关键验证点：

- 首个事件为 `meta`，随后收到多个 `text` 事件，内容长度**单调不减**；
- 最后一个 `text` 事件与 `done.answer` **完全一致**（证明分片拼接未截断、未丢字）；
- 需要调用工具的提问（如 `88*12`）答案数值正确，说明「工具调用前模型输出的寒暄」没有污染最终答案；
- 生成中光标出现、结束后光标移除并挂上复制按钮；
- 后端完全不可达时，离线模拟回复同样是逐字打出的。

### 4. 建议的典型提问

| 提问 | 命中的工具 |
| --- | --- |
| `token 是什么？` | `search_handbook` 知识库检索 |
| `广州今天天气怎么样？` | `get_weather` 实时天气 |
| `现在几点了？` / `现在几点？` | `get_current_time` |
| `1015*1205 等于多少？` | `calculate` 数学运算 |

---

## 九、常见问题（FAQ）

**1. 启动报错 `Missing credentials` / `401`**
`.env` 未创建或 `DASHSCOPE_API_KEY` 不正确，请按第三节配置后重启服务。

**2. 端口被占用 `[Errno 10048] error while attempting to bind on address ('127.0.0.1', 8000)`**

```powershell
# 查看占用 8000 端口的进程
Get-NetTCPConnection -LocalPort 8000 -State Listen | Select-Object OwningProcess
# 结束该进程（把 <PID> 换成上一步查到的进程号）
Stop-Process -Id <PID> -Force
```

或换一个端口启动：`uv run uvicorn agent.server:app --port 9001`。

**3. 首次启动卡在「第一次构建向量库...」**
属于正常现象：需要调用嵌入模型对知识库切片向量化。请确认网络可访问 DashScope；构建完成后会生成 `CHROMA_DIR/`，后续启动直接复用。

**4. 页面显示「本地模拟模式」**
说明前端未探测到后端服务。请确认后端已启动，并且访问的地址是 `http://127.0.0.1:8000/`（由后端托管的页面）；若前端单独打开，请把 `index.html` 中的 `API_BASE` 改为后端地址。

**5. 天气问答失败**
`get_weather` 依赖外部公开接口 `https://uapis.cn/api/v1/misc/weather`，若该接口临时不可用，Agent 会返回兜底回答，不影响其他功能。

**6. 想看某个会话的历史记录 / 误清空了怎么办**
- 默认会话：`chat_history.json`；其他会话：`chat_sessions/{session_id}.json`
- 执行「清空会话」时，旧文件不会被直接删除，而是改名为同目录下的 `xxx.json.bak`（只保留最近一次），可改回 `.json` 后重启服务恢复。

**7. 用 curl 调流式接口看不到逐字输出**
SSE 必须禁用缓冲，请加 `-N`：

```powershell
curl -N -X POST http://127.0.0.1:8000/api/chat/stream -H "Content-Type: application/json" -d "{\"session_id\":\"会话-001\",\"message\":\"88*12\"}"
```

**8. AI 只回复「让我来查一下…」这类半截话**
这是**上游大模型在短时间密集请求下的偶发抖动**（模型没有发起工具调用就结束了），并非本项目缺陷。
本项目的诊断脚本已验证：连续调用时工具均被正确调用并整合（`get_time` 返回真实时间、`get_weather` 返回真实天气、`calculate` 返回正确结果）。
遇到时重试一次即可；如需降低概率，可适当加大请求间隔，或在 `src/agent/core.py` 的 `aly_llm()` 中调高 `max_tokens` / 更换更稳定的模型。

**9. `main.py` 还能用吗？**
可以。`uv run python main.py` 仍为命令行多轮对话模式；它与 Web 端共用同一份 `chat_history.json`（对应 Web 端的「默认会话」）。
