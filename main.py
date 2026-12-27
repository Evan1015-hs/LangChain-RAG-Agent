# 导包
import os
import json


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
from datetime import datetime

# 加载环境
load_dotenv()

###############配置###############
DATA_PATH = "data/15个高频AI基础概念大白话通俗讲解.md"
# 配置大模型
def aly_llm():
    llm = ChatOpenAI(
        api_key=os.getenv("DASHSCOPE_API_KEY"),
        base_url=os.getenv("DASHSCOPE_BASE_URL"),
        model="qwen3.8-flash",
        temperature=0.9,
        max_tokens=1024,
        extra_body={"enable_thinking":False}
    )
    return llm

# 嵌入模型
def embedding_model():
    embedding = OpenAIEmbeddings(
        api_key=os.getenv("DASHSCOPE_API_KEY"),
        base_url=os.getenv("DASHSCOPE_BASE_URL"),
        model="qwen3.7-text-embedding",
        check_embedding_ctx_length=False
    )
    return embedding

###############加载知识库###############
def load_vectorstore():
    # 存在则加载本地向量库
    embeddings = embedding_model()
    if os.path.exists("CHROMA_DIR") and os.listdir("CHROMA_DIR"):
        print("已加载已有向量库")
        return Chroma(persist_directory="CHROMA_DIR",embedding_function=embeddings)
    # 不存在则构建本地向量库
    print("第一次构建向量库...")
    pages = TextLoader(DATA_PATH,encoding="utf-8").load()
    print(f"共加载{len(pages)}个文档块")
    # 加载分割策略
    text_splitter = RecursiveCharacterTextSplitter(
        separators=["\n\n","\n"," ","，","。","！","？","；",""],
        chunk_size=500,
        chunk_overlap=100
    )
    chunks = text_splitter.split_documents(pages)
    print(f"共切割{len(chunks)}个片段")
    vs = Chroma.from_documents(documents=chunks,embedding=embeddings,persist_directory="CHROMA_DIR")
    print("向量库构建完成")
    return vs
vectorstore = load_vectorstore()
retriever = vectorstore.as_retriever(search_kwargs={"k":4})

###############定义工具函数###############
# 工具一：知识库检索
@tool
def search_handbook(query:str) -> str:
    """
    在《15个高频AI基础概念大白话通俗讲解》中检索查询与用户所提问题相关的知识概念，在用户询问与AI相关知
    识的基础概念时调用该工具。
    参数query：用户关于AI基础知识概念的提问。如：token是什么？
    """
    docs = retriever.invoke(query)
    if not docs:
        return "未检索到相关内容"
    parts = []
    for i,d in enumerate(docs,1):
        src = os.path.basename(d.metadata.get("source","知识库"))
        parts.append(f"[片段{i}|{src}]\n{d.page_content}")
    return "\n\n".join(parts)
# 工具二：查询天气
@tool
def get_weather(city:str) -> str:
    """
    在用户询问某个城市的天气时调用该工具
    参数city：城市名称。如：上海，长沙。
    """
    api_url = "https://uapis.cn/api/v1/misc/weather"
    params = {"city":city}
    resp = requests.get(api_url, params=params,timeout=10)
    resp.raise_for_status()
    data = resp.json()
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
    week_map = {"0":"日","1":"一","2":"二","3":"三","4":"四","5":"五","6":"六"}
    week = week_map[now.strftime("%w")]
    return f"当前时间：{now.strftime('%Y-%m-%d %H:%M:%S')}，星期{week}"
# 工具四：数学运算
@tool
def calculate(operation:str) -> str:
    """
    执行数学运算，所有加减乘除运算都必须使用本工具，禁止自行心算。
    参数operation:数学表达式。如：'1205*1015'、'1+1'、'123+456'、'100-25'、'10/4'。
    """
    try:
        return str(eval(operation))
    except Exception as e:
        print("请求异常：",e)
        return f"参数格式有误"

###############对话记忆###############
# 用 InMemoryChatMessageHistory 管理历史，messages_to_dict / messages_from_dict 做序列化和反序列化
# 每轮对话后落盘到 HISTORY_FILE，下次启动自动读取，实现持久化记忆。

chat_history = InMemoryChatMessageHistory()
# 序列化
def save_session(chat_history:InMemoryChatMessageHistory):
    message_dict = messages_to_dict(chat_history.messages)
    json_str = json.dumps(message_dict,ensure_ascii=False,indent=2)
    with open("chat_history.json","w",encoding="utf-8") as f:
        f.write(json_str)

# 反序列化
def load_session() -> InMemoryChatMessageHistory:
    if os.path.exists("chat_history.json"):
        try:
            with open("chat_history.json","r",encoding="utf-8") as f:
                message_dict = json.load(f)
            messages = messages_from_dict(message_dict)
            return InMemoryChatMessageHistory(messages=messages)
        except Exception as e:
            print(f"会话文件损坏，开启全新对话：{e}")
    return InMemoryChatMessageHistory()

# 优化RAG召回策略，降低幻觉
# 创建Agent
tools = [search_handbook,get_weather,get_current_time,calculate]

agent = create_agent(
    model=aly_llm(),
    tools=tools,
    system_prompt="""
    你是一个AI对话小助手，可以帮用户解决问题，回复不长篇大论。
    可用工具：
    1.search_handbook:严格基于文档《15个高频AI基础概念大白话通俗讲解》的内容进行回答，若用户所问问题不在文档中则直接回答“该问题不在文档中”。
    2.get_weather：可以查询国内某个城市的实时天气。如：广州今天天气怎么样？
    3.get_current_time：可以获取当前的日期和时间。如：现在几点？
    4.calculate：可以进行数学运算（加减乘除都行）。如："1015*1205"、"1+1"、"100-25"、"10/4"。无论多简单的数学问题都必须调用本工具，禁止自己心算。
    根据用户所提问题思考应该调用哪一个工具，如需必要，还可同时调用多个工具，最后整合所有内容给出最终回答。
    """
)
###############多轮对话实现###############
if __name__ == "__main__":
    chat_history = load_session()
    print("会话已开启，已加载历史对话")
    while True:
        user_message = input("\n你：")
        if user_message.strip().lower() == "exit":
            save_session(chat_history)
            print("会话已保存，下次再聊")
            break

        chat_history.add_user_message(user_message)
        res = agent.invoke({"messages": chat_history.messages})
        ai_answer = res["messages"][-1].content
        chat_history.add_ai_message(ai_answer)
        #对话落盘
        save_session(chat_history)
        print(f"AI：{ai_answer}")
