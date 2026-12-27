# -*- coding: utf-8 -*-
"""
FastAPI 服务入口

职责（对应《产品文档》功能需求第 5 条：FastAPI 接收 Web 网页发来的请求，执行 Agent 逻辑）：
1. 暴露对话相关 REST 接口（HTTP + JSON）
2. 按 session_id 隔离多轮对话记忆
3. 直接托管前端 index.html，实现同源访问（无需处理跨域）

启动方式：
    uv run python -m agent.server          # 推荐
    uv run uvicorn agent.server:app --reload
"""

import json
import uuid
from datetime import datetime

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from agent.core import (
    BASE_DIR,
    DEFAULT_SESSION_ID,
    chat,
    chat_stream,
    store,
    tool_names,
)

INDEX_FILE = BASE_DIR / "index.html"

app = FastAPI(
    title="AI 智能对话助手 API",
    description=(
        "基于 FastAPI + LangChain Agent 的智能对话服务。\n\n"
        "能力：本地 Markdown 知识库检索、实时天气查询、当前时间查询、数学运算，"
        "并支持按 session_id 隔离的多轮对话记忆。"
    ),
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

# 允许跨域，方便把 index.html 单独用别的静态服务器打开时也能联调
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


###############请求/响应模型###############
class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, description="用户提问内容", examples=["token 是什么？"])
    session_id: str = Field(
        default=DEFAULT_SESSION_ID,
        description="会话 ID，用于隔离多轮对话记忆；不传则使用默认会话 default",
        examples=["会话-001"],
    )


class ChatResponse(BaseModel):
    session_id: str = Field(..., description="本次对话所属会话 ID")
    answer: str = Field(..., description="AI 回复内容")
    elapsed_ms: int = Field(..., description="本次 Agent 处理耗时（毫秒）")
    created_at: str = Field(..., description="回复生成时间")


class SessionInfo(BaseModel):
    session_id: str = Field(..., description="会话 ID")
    title: str = Field(..., description="会话展示名称（前端使用）")
    message_count: int = Field(..., description="该会话已有消息条数")
    created_at: str = Field(..., description="会话创建时间")


class MessageItem(BaseModel):
    role: str = Field(..., description="消息角色：user 或 assistant")
    content: str = Field(..., description="消息内容")
    session_id: str = Field(..., description="消息所属会话 ID")


class MessageListResponse(BaseModel):
    session_id: str = Field(..., description="会话 ID")
    messages: list[MessageItem] = Field(default_factory=list, description="历史消息列表")
    message_count: int = Field(0, description="消息条数")


class NewSessionRequest(BaseModel):
    session_id: str | None = Field(
        default=None, description="自定义会话 ID；不传则自动生成"
    )


class OperationResponse(BaseModel):
    success: bool = Field(..., description="操作是否成功")
    message: str = Field(..., description="提示信息")
    session_id: str | None = Field(default=None, description="相关会话 ID")


class HealthResponse(BaseModel):
    status: str = Field(..., description="服务状态，ok 表示正常")
    service: str = Field(..., description="服务名称")
    version: str = Field(..., description="服务版本")
    default_session_id: str = Field(..., description="默认会话 ID")
    tools: list[str] = Field(default_factory=list, description="已加载的工具列表")
    server_time: str = Field(..., description="服务器当前时间")


###############辅助函数###############
def _session_title(session_id: str) -> str:
    """默认会话名为「默认会话」，其余直接用 session_id"""
    return "默认会话" if session_id == DEFAULT_SESSION_ID else session_id


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


###############接口路由###############
@app.get("/api/health", response_model=HealthResponse, summary="健康检查", tags=["系统"])
def health():
    """探活接口。前端也用它判断后端是否可用，进而决定走真实 Agent 还是本地模拟回复。"""
    return HealthResponse(
        status="ok",
        service="AI 智能对话助手",
        version=app.version,
        default_session_id=DEFAULT_SESSION_ID,
        tools=tool_names(),
        server_time=_now(),
    )


@app.post("/api/chat", response_model=ChatResponse, summary="发起对话", tags=["对话"])
def do_chat(req: ChatRequest):
    """
    发送一条用户消息，交由 Agent 决策（知识库检索 / 天气 / 时间 / 计算）后返回回复。

    - 同一个 `session_id` 的多轮对话共享上下文记忆
    - 每次对话后会自动把会话历史落盘，服务重启后仍可恢复
    """
    message = req.message.strip()
    if not message:
        raise HTTPException(status_code=400, detail="message 不能为空")
    try:
        result = chat(req.session_id, message)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Agent 执行失败：{e}")
    return ChatResponse(
        session_id=req.session_id,
        answer=result["answer"],
        elapsed_ms=result["elapsed_ms"],
        created_at=_now(),
    )


@app.post("/api/chat/stream", summary="发起对话（SSE 流式，打字机）", tags=["对话"])
def do_chat_stream(req: ChatRequest):
    """
    与 `/api/chat` 能力完全一致，但以 **SSE 流式**返回，用于前端「打字机」逐字输出。

    - `Content-Type: text/event-stream`
    - 每个事件形如 `data: {"type": "...", ...}\\n\\n`

    事件类型：

    | type | 载荷 | 说明 |
    | --- | --- | --- |
    | `meta` | `session_id` | 流开始，回传会话 ID |
    | `text` | `text` | 增量内容，**携带截至当前已生成的完整文本**，前端直接整体替换即可 |
    | `done` | `answer` / `elapsed_ms` / `created_at` | 流结束，返回最终答案 |
    | `error` | `message` | 执行异常（此时不会写入 AI 回复） |

    多轮记忆、会话落盘等行为与 `/api/chat` 完全一致。
    """
    message = req.message.strip()
    if not message:
        raise HTTPException(status_code=400, detail="message 不能为空")

    def event_source():
        for event in chat_stream(req.session_id, message):
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",   # 关闭 Nginx 等反向代理的缓冲，保证逐字到达
        },
    )


@app.get("/api/sessions", response_model=list[SessionInfo], summary="获取会话列表", tags=["会话"])
def list_sessions():
    """列出当前存在的所有会话（含消息条数），用于前端渲染左侧历史会话列表。"""
    return [
        SessionInfo(
            session_id=item["session_id"],
            title=_session_title(item["session_id"]),
            message_count=item["message_count"],
            created_at=_now(),
        )
        for item in store.list_sessions()
    ]


@app.post("/api/sessions", response_model=SessionInfo, summary="新建会话", tags=["会话"])
def create_session(req: NewSessionRequest | None = None):
    """新建一个空会话并返回会话信息。会话 ID 可由前端指定（如「会话-004」）。"""
    session_id = (req.session_id if req and req.session_id else None) or f"会话-{uuid.uuid4().hex[:6]}"
    if store.exists(session_id):
        raise HTTPException(status_code=409, detail=f"会话 {session_id} 已存在")
    store.get(session_id)
    store.save(session_id)
    return SessionInfo(
        session_id=session_id, title=_session_title(session_id), message_count=0, created_at=_now()
    )


@app.get(
    "/api/sessions/{session_id}/messages",
    response_model=MessageListResponse,
    summary="获取会话历史消息",
    tags=["会话"],
)
def get_messages(session_id: str):
    """获取指定会话的完整历史消息（服务重启后也能从磁盘恢复）。"""
    messages = store.serialize(session_id)
    return MessageListResponse(
        session_id=session_id, messages=messages, message_count=len(messages)
    )


@app.delete(
    "/api/sessions/{session_id}",
    response_model=OperationResponse,
    summary="清空会话历史",
    tags=["会话"],
)
def clear_session(session_id: str):
    """清空指定会话的上下文记忆，等同于前端点击「新建会话」后丢弃旧上下文。"""
    store.clear(session_id)
    return OperationResponse(success=True, message="会话历史已清空", session_id=session_id)


@app.get("/api/tools", summary="获取工具列表", tags=["系统"])
def get_tools():
    """查看 Agent 当前挂载的工具，用于调试与前端展示。"""
    return {"tools": tool_names(), "count": len(tool_names())}


###############前端页面托管###############
@app.get("/", include_in_schema=False)
def index():
    """返回单文件前端页面"""
    if not INDEX_FILE.exists():
        raise HTTPException(status_code=404, detail="index.html 不存在")
    return FileResponse(str(INDEX_FILE), media_type="text/html; charset=utf-8")


def run(host: str = "127.0.0.1", port: int = 8020, reload: bool = False) -> None:
    """命令行启动入口：uv run python -m agent.server"""
    import uvicorn

    uvicorn.run("agent.server:app" if reload else app, host=host, port=port, reload=reload)


if __name__ == "__main__":
    run()
