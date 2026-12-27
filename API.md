# AI 智能对话助手 —— 接口文档

| 项目 | 说明 |
| --- | --- |
| 服务名称 | AI 智能对话助手 API |
| 版本 | v1.0.0 |
| 基础地址 | `http://127.0.0.1:8000` |
| 数据格式 | `application/json`，统一 `UTF-8` 编码 |
| 在线文档 | Swagger UI：`/docs`　ReDoc：`/redoc`　OpenAPI：`/openapi.json` |
| 跨域 | 已开启 CORS（`allow_origins=["*"]`），前端可分离部署 |

---

## 1. 接口总览

| # | 方法 | 路径 | 说明 | 是否需鉴权 |
| --- | --- | --- | --- | --- |
| 1 | GET | `/api/health` | 健康检查 / 探测服务是否可用 | 否 |
| 2 | POST | `/api/chat` | 发起对话（同步返回） | 否 |
| 3 | POST | `/api/chat/stream` | 发起对话（**SSE 流式**，前端打字机效果） | 否 |
| 4 | GET | `/api/sessions` | 获取会话列表 | 否 |
| 5 | POST | `/api/sessions` | 新建会话 | 否 |
| 6 | GET | `/api/sessions/{session_id}/messages` | 获取会话历史消息 | 否 |
| 7 | DELETE | `/api/sessions/{session_id}` | 清空会话历史 | 否 |
| 8 | GET | `/api/tools` | 获取 Agent 可用工具列表 | 否 |
| 9 | GET | `/` | 返回单文件前端页面（不在文档中展示） | 否 |

> `/api/chat` 与 `/api/chat/stream` **能力完全一致**（同一套 Agent、同一套工具、同一套多轮记忆与落盘逻辑），区别只在返回方式：
> 前者一次性返回完整 JSON，后者流式逐段推送，适合做打字机效果。

> 说明：`session_id` 直接作为路径参数，若包含中文请做 URL 编码（如 `会话-001` → `%E4%BC%9A%E8%AF%9D-001`）。

---

## 2. 数据模型

### 2.1 ChatRequest（对话请求）

| 字段 | 类型 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- | --- |
| `message` | string | 是 | — | 用户提问内容，去除首尾空白后不能为空 |
| `session_id` | string | 否 | `default` | 会话 ID，用于隔离多轮对话记忆 |

### 2.2 ChatResponse（对话响应）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `session_id` | string | 本次对话所属会话 ID |
| `answer` | string | AI 回复内容，可能包含 Markdown 语法 |
| `elapsed_ms` | integer | 本次 Agent 处理耗时（毫秒） |
| `created_at` | string | 回复生成时间，格式 `YYYY-MM-DD HH:MM:SS` |

### 2.3 SessionInfo（会话信息）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `session_id` | string | 会话 ID |
| `title` | string | 会话展示名称（`default` 显示为「默认会话」） |
| `message_count` | integer | 该会话已有消息条数 |
| `created_at` | string | 会话创建时间 |

### 2.4 MessageItem（消息项）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `role` | string | 消息角色：`user`（用户）/ `assistant`（AI） |
| `content` | string | 消息内容 |
| `session_id` | string | 消息所属会话 ID |

### 2.5 统一错误响应

| 状态码 | 场景 | 响应体示例 |
| --- | --- | --- |
| `400` | `message` 为空或仅含空白字符 | `{"detail": "message 不能为空"}` |
| `404` | 请求的路径不存在 | `{"detail": "Not Found"}` |
| `409` | 新建的 `session_id` 已存在 | `{"detail": "会话 会话-001 已存在"}` |
| `500` | Agent 执行异常（如模型/网络故障） | `{"detail": "Agent 执行失败：..."}` |

---

## 3. 接口详情

### 3.1 健康检查

```
GET /api/health
```

**响应示例**

```json
{
  "status": "ok",
  "service": "AI 智能对话助手",
  "version": "1.0.0",
  "default_session_id": "default",
  "tools": ["search_handbook", "get_weather", "get_current_time", "calculate"],
  "server_time": "2026-09-18 19:40:17"
}
```

**字段说明**：`status` 为 `ok` 表示服务正常，前端依此判断是否走真实 Agent 还是本地模拟回复。

**curl 示例**

```bash
curl http://127.0.0.1:8000/api/health
```

---

### 3.2 发起对话（核心）

```
POST /api/chat
Content-Type: application/json
```

**请求示例**

```json
{
  "session_id": "会话-001",
  "message": "广州今天天气怎么样？"
}
```

**响应示例**

```json
{
  "session_id": "会话-001",
  "answer": "广州今天晴，当前气温 29°C，湿度 78%，比较闷热。建议穿轻薄透气的衣服，注意防晒和补水哦！",
  "elapsed_ms": 2796,
  "created_at": "2026-09-18 19:40:53"
}
```

**行为说明**

1. 服务端把 `message` 追加到 `session_id` 对应的会话历史中；
2. 交由 LangChain Agent 自主决策，按需调用以下工具：

   | 工具名 | 触发场景 | 示例提问 |
   | --- | --- | --- |
   | `search_handbook` | AI 基础概念（本地 Markdown 知识库检索） | `token 是什么？` |
   | `get_weather` | 国内城市实时天气 | `广州今天天气怎么样？` |
   | `get_current_time` | 当前日期与时间 | `现在几点了？` |
   | `calculate` | 加减乘除运算（禁止心算） | `1015*1205 等于多少？` |

3. 生成回复后写入会话历史，并**自动落盘**（默认会话写 `chat_history.json`，其他会话写 `chat_sessions/{session_id}.json`）。

**curl 示例**

```bash
curl -X POST http://127.0.0.1:8000/api/chat \
  -H "Content-Type: application/json" \
  -d "{\"session_id\":\"会话-001\",\"message\":\"token 是什么\"}"
```

**JavaScript 示例**

```javascript
const res = await fetch('http://127.0.0.1:8000/api/chat', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ session_id: '会话-001', message: '1+1 等于多少？' })
});
const data = await res.json();
console.log(data.answer);
```

> 提示：该接口为同步接口，单次耗时通常在 **1～8 秒**（取决于是否需要调用工具），客户端请把超时设置为 60 秒以上。

---

### 3.3 发起对话（SSE 流式 / 打字机）

```
POST /api/chat/stream
Content-Type: application/json
Accept: text/event-stream
```

**请求体**：与 `/api/chat` 完全相同（`ChatRequest`）。

**响应头**

```
Content-Type: text/event-stream; charset=utf-8
Cache-Control: no-cache
Connection: keep-alive
X-Accel-Buffering: no
```

**事件格式**：标准 SSE，每个事件为一行 `data: {JSON}`，以空行 `\n\n` 结束。共 4 种事件：

| type | 载荷字段 | 说明 |
| --- | --- | --- |
| `meta` | `session_id` | 流开始，回传会话 ID |
| `text` | `text` | 增量内容，**携带「截至当前已生成的完整文本」**，前端直接整体替换即可，不需要自己拼接 |
| `done` | `answer` / `elapsed_ms` / `created_at` / `session_id` | 流结束，返回最终答案 |
| `error` | `message` | 执行异常（此时**不会**写入 AI 回复，用户消息会保留在历史中） |

**原始报文示例**

```
data: {"type": "meta", "session_id": "会话-001"}

data: {"type": "text", "text": "8"}

data: {"type": "text", "text": "88 ×"}

data: {"type": "text", "text": "88 × 12 ="}

data: {"type": "text", "text": "88 × 12 = **105"}

data: {"type": "text", "text": "88 × 12 = **1056**"}

data: {"type": "done", "session_id": "会话-001", "answer": "88 × 12 = **1056**", "elapsed_ms": 1827, "created_at": "2026-09-18 19:58:12"}

```

> ⚠️ `text` 事件推送的是**累计完整文本**而不是分片增量，这是刻意设计：模型服务端的流式分片粒度不可控（实测同一句话可能被切成 `'8'` + `'8 ×'` + `' 12 ='`），由服务端统一拼接后再下发，前端只替换 DOM 文本即可，避免增量拼接出错。

**前端消费示例（fetch + ReadableStream，EventSource 只支持 GET 故不使用）**

```javascript
const res = await fetch('/api/chat/stream', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ session_id: '会话-001', message: '88*12 等于多少？' })
});
const reader = res.body.getReader();
const decoder = new TextDecoder('utf-8');
let buffer = '';

while (true) {
  const { done, value } = await reader.read();
  if (done) break;
  buffer += decoder.decode(value, { stream: true });

  let idx;
  while ((idx = buffer.indexOf('\n\n')) !== -1) {
    const block = buffer.slice(0, idx);
    buffer = buffer.slice(idx + 2);
    const line = block.split('\n').find((l) => l.startsWith('data:'));
    if (!line) continue;
    const evt = JSON.parse(line.slice(5).trim());
    if (evt.type === 'text') render(evt.text);          // 全量替换即可
    else if (evt.type === 'done') finish(evt.answer);
    else if (evt.type === 'error') fail(evt.message);
  }
}
```

**curl 示例（实时查看每个事件）**

```bash
curl -N -X POST http://127.0.0.1:8000/api/chat/stream \
  -H "Content-Type: application/json" \
  -d "{\"session_id\":\"会话-001\",\"message\":\"88*12 等于多少？\"}"
```

> 注意：SSE 接口**必须加 `-N`（禁用缓冲）**，否则看不到逐段输出。

**实现要点（服务端）**

1. 整段流式过程持有该会话的锁，同一会话不会被并发写入；
2. 只推送 `langgraph_node == "model"` 的文本，工具节点（`ToolMessage`）的执行结果不下发；
3. 按 `langgraph_step` 分组累积文本，**最终答案取最后一个模型步骤的输出**——工具调用前模型的寒暄（如「正在为你生成」）不会污染最终落盘的答案；
4. 客户端提前断开时，会尽力保存已生成的部分内容，避免历史里留下一条永远没有回复的用户消息。

---

### 3.4 获取会话列表

```
GET /api/sessions
```

**响应示例**

```json
[
  { "session_id": "会话-002", "title": "会话-002", "message_count": 2, "created_at": "2026-09-18 19:41:10" },
  { "session_id": "default", "title": "默认会话", "message_count": 4, "created_at": "2026-09-18 19:41:10" }
]
```

**说明**：结果 = 内存中的会话 ∪ 磁盘上已落盘的会话，因此服务重启后仍能列出历史会话。

---

### 3.5 新建会话

```
POST /api/sessions
Content-Type: application/json
```

**请求示例**

```json
{ "session_id": "会话-003" }
```

> `session_id` 可省略，省略时由服务端自动生成 `会话-{6位随机串}`。

**响应示例**

```json
{ "session_id": "会话-003", "title": "会话-003", "message_count": 0, "created_at": "2026-09-18 19:42:00" }
```

**错误**：若 `session_id` 已存在，返回 `409`。

---

### 3.6 获取会话历史消息

```
GET /api/sessions/{session_id}/messages
```

**响应示例**

```json
{
  "session_id": "会话-001",
  "messages": [
    { "role": "user", "content": "1015*1205 等于多少？", "session_id": "会话-001" },
    { "role": "assistant", "content": "1015 × 1205 = **1,223,075**", "session_id": "会话-001" }
  ],
  "message_count": 2
}
```

**说明**：会话不存在时返回空列表（`message_count = 0`），不报错。

---

### 3.7 清空会话历史

```
DELETE /api/sessions/{session_id}
```

**响应示例**

```json
{ "success": true, "message": "会话历史已清空", "session_id": "会话-001" }
```

**语义说明**

- 清空的是**会话历史（上下文记忆）**，同时清除内存记忆与磁盘落盘文件（默认会话清空 `chat_history.json`，其他会话清空 `chat_sessions/{session_id}.json`）。
- **会话本身仍然保留**：清空后该 `session_id` 依然存在于会话列表中，只是 `message_count` 变为 `0`、可以继续发起新的对话。这与前端「清空当前会话」按钮的行为一致（聊天窗口清空，但会话条目仍可继续使用）。
- 若希望该会话彻底消失，直接删除对应的落盘文件后重启服务即可（服务重启后不会再从磁盘列出该会话）。

---

### 3.8 获取工具列表

```
GET /api/tools
```

**响应示例**

```json
{ "tools": ["search_handbook", "get_weather", "get_current_time", "calculate"], "count": 4 }
```

---

## 4. 前端约定

| 约定 | 说明 |
| --- | --- |
| 同源访问 | 前端页面由本服务在 `/` 直接托管，因此前端默认使用相对路径请求（`API_BASE = ''`），无跨域问题 |
| 分离部署 | 若前端单独部署，把 `index.html` 中的 `API_BASE` 改为后端地址（如 `http://127.0.0.1:8000`）即可，CORS 已放开 |
| 降级策略（三级） | ① 优先 `/api/chat/stream` 流式；② 流式完全拿不到数据（如旧版本后端）时退回 `/api/chat`，并在前端本地播放打字机动画；③ 非流式也失败则进入「本地模拟模式」，返回本地模拟回复 |
| 服务探测 | 前端启动时调用 `/api/health`；探测失败（2.5s 超时）直接判定为离线模式，并每 15s 重新探测，恢复后自动切回真实 Agent 并同步会话列表 |
| 会话切换 | 前端切换会话时调用 `/api/sessions/{id}/messages` 拉取该会话历史，实现跨刷新、跨重启的多轮记忆 |
| 打字机渲染 | 收到 `text` 事件后用 `requestAnimationFrame` 节流重绘 Markdown（每帧最多一次），并在末尾渲染闪烁光标；`done` 事件到达后移除光标、挂上复制按钮 |

---

## 5. 时序说明（一次对话）

### 5.1 同步接口 `/api/chat`

```
前端                      FastAPI                      Agent                    工具
 │  POST /api/chat          │                            │                       │
 ├─────────────────────────>│                            │                       │
 │                          │ 写入 session 历史           │                       │
 │                          ├───────────────────────────>│                       │
 │                          │                            │  判断是否需要工具      │
 │                          │                            ├──────────────────────>│
 │                          │                            │<──────────────────────┤
 │                          │                            │  整合结果生成回复      │
 │                          │<───────────────────────────┤                       │
 │                          │ 写入回复 + 落盘             │                       │
 │  { answer, elapsed_ms }  │                            │                       │
 │<─────────────────────────┤                            │                       │
```

### 5.2 流式接口 `/api/chat/stream`

```
前端                        FastAPI / Agent                        工具
 │ POST /api/chat/stream       │                                    │
 ├────────────────────────────>│                                    │
 │  ◄─ data: {"type":"meta"}   │                                    │
 │                             │ 模型第 1 步：决定调用工具           │
 │                             ├───────────────────────────────────>│
 │                             │  ◄────── 工具执行结果 ──────────────┤
 │                             │ 模型第 2 步：整合结果，逐字生成      │
 │  ◄─ data: {"type":"text"} × N （累计文本，前端逐帧重绘 + 光标）    │
 │  ◄─ data: {"type":"done", answer, elapsed_ms}                     │
 │                             │ 写入回复 + 落盘                    │
```

