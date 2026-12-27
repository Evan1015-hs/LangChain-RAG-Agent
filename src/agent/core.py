# -*- coding: utf-8 -*-
"""
Agent 核心逻辑模块（从 main.py 抽取，逻辑保持一致）

职责：
1. 构建大模型 / 嵌入模型
2. 加载或首次构建 Chroma 本地向量库，并暴露检索器
3. 定义四个工具：search_handbook / get_weather / get_current_time / calculate
4. 创建 Agent（LangChain create_agent）
5. 提供【按 session_id 隔离】的多轮记忆管理 SessionStore

注意：所有路径均以项目根目录为基准，因此无论从哪个工作目录启动服务都能正确加载知识库。
"""

import os
import json
import threading
from datetime import datetime
from pathlib import Path

import requests
from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain_chroma import Chroma
from langchain.tools import tool
from langchain_core.chat_history import InMemoryChatMessageHistory
from langchain_core.messages import messages_to_dict, messages_from_dict
from langchain_openai import OpenAIEmbeddings
from langchain_openai import ChatOpenAI
from langchain_community.document_loaders import TextLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter

# 加载环境
load_dotenv()

###############配置###############
# 项目根目录：src/agent/core.py -> src/agent -> src -> 项目根
BASE_DIR = Path(__file__).resolve().parents[2]

DATA_PATH = BASE_DIR / "data" / "15个高频AI基础概念大白话通俗讲解.md"
CHROMA_DIR = BASE_DIR / "CHROMA_DIR"
# 默认会话的落盘文件（与 main.py 完全兼容，可被 main.py 直接读取）
HISTORY_FILE = BASE_DIR / "chat_history.json"
# 其余会话的落盘目录（按 session_id 一文件）
SESSIONS_DIR = BASE_DIR / "chat_sessions"

# 默认会话 ID：网页端不传 session_id 时使用，行为与 main.py 一致
DEFAULT_SESSION_ID = "default"


# 配置大模型
def aly_llm():
    llm = ChatOpenAI(
        api_key=os.getenv("DASHSCOPE_API_KEY"),
        base_url=os.getenv("DASHSCOPE_BASE_URL"),
        model="qwen3.8-flash",
        temperature=0.9,
        max_tokens=1024,
        extra_body={"enable_thinking": False},
    )
    return llm


# 嵌入模型
def embedding_model():
    embedding = OpenAIEmbeddings(
        api_key=os.getenv("DASHSCOPE_API_KEY"),
        base_url=os.getenv("DASHSCOPE_BASE_URL"),
        model="qwen3.7-text-embedding",
        check_embedding_ctx_length=False,
    )
    return embedding


###############加载知识库###############
def load_vectorstore():
    # 存在则加载本地向量库
    embeddings = embedding_model()
    if CHROMA_DIR.exists() and any(CHROMA_DIR.iterdir()):
        print("已加载已有向量库")
        return Chroma(persist_directory=str(CHROMA_DIR), embedding_function=embeddings)
    # 不存在则构建本地向量库
    print("第一次构建向量库...")
    pages = TextLoader(str(DATA_PATH), encoding="utf-8").load()
    print(f"共加载{len(pages)}个文档块")
    # 加载分割策略
    text_splitter = RecursiveCharacterTextSplitter(
        separators=["\n\n", "\n", " ", "，", "。", "！", "？", "；", ""],
        chunk_size=500,
        chunk_overlap=100,
    )
    chunks = text_splitter.split_documents(pages)
    print(f"共切割{len(chunks)}个片段")
    vs = Chroma.from_documents(
        documents=chunks, embedding=embeddings, persist_directory=str(CHROMA_DIR)
    )
    print("向量库构建完成")
    return vs


print("正在初始化向量库，请稍候...")
vectorstore = load_vectorstore()
retriever = vectorstore.as_retriever(search_kwargs={"k": 4})


###############定义工具函数###############
# 工具一：知识库检索
@tool
def search_handbook(query: str) -> str:
    """
    在《15个高频AI基础概念大白话通俗讲解》中检索查询与用户所提问题相关的知识概念，在用户询问与AI相关知
    识的基础概念时调用该工具。
    参数query：用户关于AI基础知识概念的提问。如：token是什么？
    """
    # 容错设计：嵌入模型或向量库异常时返回兜底提示，不让整个 Agent 失败
    try:
        docs = retriever.invoke(query)
    except Exception as e:
        print("知识库检索异常：", e)
        return "知识库检索暂时不可用，请稍后再试。"
    if not docs:
        return "未检索到相关内容"
    parts = []
    for i, d in enumerate(docs, 1):
        src = os.path.basename(d.metadata.get("source", "知识库"))
        parts.append(f"[片段{i}|{src}]\n{d.page_content}")
    return "\n\n".join(parts)


# 工具二：查询天气
@tool
def get_weather(city: str) -> str:
    """
    在用户询问某个城市的天气时调用该工具
    参数city：城市名称。如：上海，长沙。
    """
    api_url = "https://uapis.cn/api/v1/misc/weather"
    params = {"city": city}
    # 容错设计（对应《产品文档》非功能需求 4）：
    # 工具永远返回字符串而不是抛异常，避免外部接口故障导致整个 Agent 执行失败。
    try:
        resp = requests.get(api_url, params=params, timeout=10)
        resp.raise_for_status()
        data = resp.json()
    except requests.Timeout:
        return f"查询 {city} 的天气超时了，请稍后再试。"
    except requests.HTTPError as e:
        # 城市名不存在时接口返回 404，这里转成友好的兜底提示
        return f"查不到「{city}」的天气。请确认城市名称是否正确（目前仅支持国内城市）。接口状态：{e.response.status_code}"
    except requests.RequestException as e:
        return f"天气服务暂时不可用，请稍后再试。（{type(e).__name__}）"
    except ValueError:
        return "天气服务返回的数据格式异常，请稍后再试。"

    city_name = data.get("city", city)
    temp = data.get("temperature", "未知")
    weather = data.get("weather", "未知")
    humidity = data.get("humidity")

    if humidity is not None:
        return f"{city_name}当前温度：{temp}°C，天气：{weather}，湿度：{humidity}%"
    return f"{city_name}当前温度：{temp}°C，天气：{weather}"


# 工具三：查询时间
@tool
def get_current_time() -> str:
    """
    获取当前日期和时间，在用户询问日期和时间时调用该工具。
    """
    now = datetime.now()
    week_map = {"0": "日", "1": "一", "2": "二", "3": "三", "4": "四", "5": "五", "6": "六"}
    week = week_map[now.strftime("%w")]
    return f"当前时间：{now.strftime('%Y-%m-%d %H:%M:%S')}，星期{week}"


# 工具四：数学运算
@tool
def calculate(operation: str) -> str:
    """
    执行数学运算，所有加减乘除运算都必须使用本工具，禁止自行心算。
    参数operation:数学表达式。如：'1205*1015'、'1+1'、'123+456'、'100-25'、'10/4'。
    """
    try:
        return str(eval(operation))
    except Exception as e:
        print("请求异常：", e)
        return f"参数格式有误"


###############创建 Agent###############
TOOLS = [search_handbook, get_weather, get_current_time, calculate]

SYSTEM_PROMPT = """
    你是一个AI对话小助手，可以帮用户解决问题，回复不长篇大论。
    可用工具：
    1.search_handbook:严格基于文档《15个高频AI基础概念大白话通俗讲解》的内容进行回答，若用户所问问题不在文档中则直接回答“该问题不在文档中”。
    2.get_weather：可以查询国内某个城市的实时天气。如：广州今天天气怎么样？
    3.get_current_time：可以获取当前的日期和时间。如：现在几点？
    4.calculate：可以进行数学运算（加减乘除都行）。如："1015*1205"、"1+1"、"100-25"、"10/4"。无论多简单的数学问题都必须调用本工具，禁止自己心算。
    根据用户所提问题思考应该调用哪一个工具，如需必要，还可同时调用多个工具，最后整合所有内容给出最终回答。
    """

agent = create_agent(
    model=aly_llm(),
    tools=TOOLS,
    system_prompt=SYSTEM_PROMPT,
)


###############对话记忆（按 session_id 隔离）###############
def _history_to_dict(history: InMemoryChatMessageHistory) -> list:
    """把历史消息序列化成可 JSON 落盘的字典列表"""
    return messages_to_dict(history.messages)


def _dict_to_history(message_dict: list) -> InMemoryChatMessageHistory:
    """把落盘的字典列表反序列化成历史消息对象"""
    return InMemoryChatMessageHistory(messages=messages_from_dict(message_dict))


def _read_json(path: Path):
    if not path.exists():
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"会话文件损坏，开启全新对话：{e}")
        return None


def session_file(session_id: str) -> Path:
    """会话落盘文件路径：默认会话沿用 chat_history.json，其余放到 chat_sessions/ 下"""
    if session_id == DEFAULT_SESSION_ID:
        return HISTORY_FILE
    safe_id = "".join(ch for ch in session_id if ch.isalnum() or ch in "-_") or "session"
    return SESSIONS_DIR / f"{safe_id}.json"


class SessionStore:
    """
    内存字典维护多个会话历史，每个 session_id 互不干扰：
    - get(session_id)：取出（或首次从磁盘加载）该会话历史
    - clear(session_id)：清空该会话历史
    - delete(session_id)：删除该会话（内存 + 磁盘）
    - list_sessions()：列出当前所有会话

    每个会话带独立的可重入锁，避免同一会话并发写入导致历史错乱。
    """

    def __init__(self):
        self._lock = threading.RLock()
        self._sessions: dict[str, InMemoryChatMessageHistory] = {}
        self._session_locks: dict[str, threading.RLock] = {}

    # ---------- 内部 ----------
    def _lock_for(self, session_id: str) -> threading.RLock:
        with self._lock:
            if session_id not in self._session_locks:
                self._session_locks[session_id] = threading.RLock()
            return self._session_locks[session_id]

    def _load_from_disk(self, session_id: str) -> InMemoryChatMessageHistory:
        message_dict = _read_json(session_file(session_id))
        if isinstance(message_dict, list):
            try:
                return _dict_to_history(message_dict)
            except Exception as e:
                print(f"会话 {session_id} 反序列化失败，开启全新对话：{e}")
        return InMemoryChatMessageHistory()

    # ---------- 对外 ----------
    def get(self, session_id: str) -> InMemoryChatMessageHistory:
        """获取会话历史（不存在则创建）；首次访问时尝试从磁盘恢复（实现重启后记忆不丢失）"""
        with self._lock:
            if session_id not in self._sessions:
                self._sessions[session_id] = self._load_from_disk(session_id)
            return self._sessions[session_id]

    def peek(self, session_id: str) -> InMemoryChatMessageHistory | None:
        """
        只读方式查询会话，不存在则返回 None。

        与 get() 的区别：不会凭空创建会话。用于「查询/列举」场景，
        避免查询一个已删除的会话后，它又被写回内存导致列表里出现幽灵会话。
        """
        with self._lock:
            if session_id in self._sessions:
                return self._sessions[session_id]
        if not session_file(session_id).exists():
            return None
        history = self._load_from_disk(session_id)
        with self._lock:
            self._sessions[session_id] = history
        return history

    def lock(self, session_id: str) -> threading.RLock:
        return self._lock_for(session_id)

    def save(self, session_id: str) -> None:
        """把会话历史落盘"""
        history = self._sessions.get(session_id)
        if history is None:
            return
        path = session_file(session_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = _history_to_dict(history)
        with open(path, "w", encoding="utf-8") as f:
            f.write(json.dumps(data, ensure_ascii=False, indent=2))

    def clear(self, session_id: str) -> None:
        """
        清空会话历史（内存 + 磁盘）。

        安全设计：不直接删除落盘文件，而是先改名成 `xxx.json.bak` 留一份备份，
        避免误操作导致历史对话被静默删除、无法找回。
        备份后缀是 `.bak` 而不是 `.json`，因此不会被 list_sessions() 当成会话列出来。
        """
        with self._lock:
            self._sessions[session_id] = InMemoryChatMessageHistory()
        path = session_file(session_id)
        if path.exists():
            backup = path.with_name(path.name + ".bak")
            try:
                if backup.exists():
                    backup.unlink()
                path.replace(backup)
            except OSError as e:
                print(f"会话备份失败，改为直接删除：{e}")
                path.unlink(missing_ok=True)

    def delete(self, session_id: str) -> bool:
        """删除会话（同样保留一份 .bak 备份），返回该会话此前是否存在"""
        with self._lock:
            existed = session_id in self._sessions
            self._sessions.pop(session_id, None)
            self._session_locks.pop(session_id, None)
        path = session_file(session_id)
        if path.exists():
            existed = True
            backup = path.with_name(path.name + ".bak")
            try:
                if backup.exists():
                    backup.unlink()
                path.replace(backup)
            except OSError as e:
                print(f"会话备份失败，改为直接删除：{e}")
                path.unlink(missing_ok=True)
        return existed

    def exists(self, session_id: str) -> bool:
        with self._lock:
            if session_id in self._sessions:
                return True
        return session_file(session_id).exists()

    def list_sessions(self) -> list:
        """列出所有会话的基本信息"""
        with self._lock:
            session_ids = set(self._sessions.keys())
        # 磁盘上已有的会话也一并列出（支持重启后恢复）
        if SESSIONS_DIR.exists():
            session_ids.update(p.stem for p in SESSIONS_DIR.glob("*.json"))
        if HISTORY_FILE.exists():
            session_ids.add(DEFAULT_SESSION_ID)
        result = []
        for sid in sorted(session_ids):
            messages = self.serialize(sid)
            result.append(
                {
                    "session_id": sid,
                    "message_count": len(messages),
                    "messages": messages,
                }
            )
        return result

    def serialize(self, session_id: str) -> list:
        """把会话历史转换成前端友好的 [{role, content, type, session_id}] 结构；会话不存在时返回空列表"""
        history = self.peek(session_id)
        if history is None:
            return []
        result = []
        for msg in history.messages:
            role = "user" if msg.type == "human" else "assistant"
            result.append(
                {
                    "role": role,
                    "content": _content_to_text(msg.content),
                    "type": msg.type,
                    "session_id": session_id,
                }
            )
        return result


def _content_to_text(content) -> str:
    """模型返回的 content 可能是字符串或多段列表，统一压成字符串"""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                parts.append(str(item.get("text", "")))
            else:
                parts.append(str(item))
        return "".join(parts)
    return str(content) if content is not None else ""


store = SessionStore()


def chat(session_id: str, user_message: str) -> dict:
    """
    执行一次对话：写入用户消息 -> 调用 Agent -> 写入模型回复 -> 落盘
    返回 {answer, elapsed_ms}
    """
    start = datetime.now()
    history = store.get(session_id)

    with store.lock(session_id):
        history.add_user_message(user_message)
        res = agent.invoke({"messages": history.messages})
        ai_answer = _content_to_text(res["messages"][-1].content)
        history.add_ai_message(ai_answer)
        # 对话落盘
        store.save(session_id)

    elapsed_ms = int((datetime.now() - start).total_seconds() * 1000)
    return {"answer": ai_answer, "elapsed_ms": elapsed_ms}


def _merge_stream_text(previous: str, incoming: str) -> str:
    """
    拼接流式增量分片。

    说明：DashScope（通义千问）的 OpenAI 兼容接口返回的是**标准增量分片**，
    例如 '8' + '8 × 1' + '2 = **1' + '056**。' 拼成 '88 × 12 = **1056**。'。
    因此这里直接拼接即可，不能使用「以旧文本开头则视为累计全文」之类的启发式判断——
    实测该判断会误命中（第二片 '8 × 1' 恰好以第一片 '8' 开头），导致字符被吞掉。
    """
    if not incoming:
        return previous
    return previous + incoming


def chat_stream(session_id: str, user_message: str):
    """
    流式对话：以生成器逐步产出事件字典，由 FastAPI 包装成 SSE 推送给前端。

    事件类型：
    - {"type": "meta", "session_id": ...}                     开始
    - {"type": "text", "text": "截至目前生成的完整内容"}        增量推送（传完整文本，前端直接替换即可）
    - {"type": "done", "answer", "elapsed_ms", "created_at"}  结束
    - {"type": "error", "message": ...}                       异常

    说明：整段流式过程持有该会话的锁，保证同一会话不会被并发写入；
    文本按「模型节点 + 超步」分组，最终答案取最后一个模型节点的输出，
    这样工具调用前的寒暄（如「正在为你计算」）不会污染最终落盘的答案。
    """
    start = datetime.now()
    with store.lock(session_id):
        history = store.get(session_id)
        history.add_user_message(user_message)

        step_text: dict = {}          # langgraph_step -> 该步已生成的文本
        fallback_step = 0             # 元数据缺少 step 时的兜底分组
        saved = False

        try:
            yield {"type": "meta", "session_id": session_id}

            for chunk, metadata in agent.stream(
                {"messages": history.messages}, stream_mode="messages"
            ):
                # 只推送模型节点生成的文本，忽略工具节点（ToolMessage）的返回
                if metadata.get("langgraph_node") != "model":
                    continue
                text = _content_to_text(getattr(chunk, "content", ""))
                if not text:
                    continue
                step = metadata.get("langgraph_step")
                if not isinstance(step, int):
                    fallback_step += 1
                    step = 1_000_000 + fallback_step
                step_text[step] = _merge_stream_text(step_text.get(step, ""), text)
                yield {"type": "text", "text": step_text[step]}

            ai_answer = step_text[max(step_text)] if step_text else ""
            history.add_ai_message(ai_answer)
            store.save(session_id)
            saved = True

            elapsed_ms = int((datetime.now() - start).total_seconds() * 1000)
            yield {
                "type": "done",
                "session_id": session_id,
                "answer": ai_answer,
                "elapsed_ms": elapsed_ms,
                "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
        except Exception as e:
            print("流式对话异常：", e)
            # 保留用户消息、不写入 AI 回复，避免脏数据影响后续多轮对话
            store.save(session_id)
            saved = True
            yield {"type": "error", "message": f"Agent 执行失败：{e}"}
        finally:
            # 客户端提前断开（GeneratorExit）等情况下，尽量保存已生成内容，
            # 避免历史里留下一条永远没有回复的用户消息
            if not saved:
                partial = step_text[max(step_text)] if step_text else "（本次回答被中断）"
                history.add_ai_message(partial)
                store.save(session_id)


def tool_names() -> list:
    """返回可用工具名，供前端/接口文档展示"""
    return [t.name for t in TOOLS]
