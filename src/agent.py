import json
import os
import time
from collections.abc import Callable
from typing import Literal, NotRequired, Required, TypedDict
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from tools import ToolResult, execute_tool


class StatusEventThinking(TypedDict):
    type: Literal["thinking"]


class StatusEventToolStart(TypedDict):
    type: Literal["tool_start"]
    name: str
    args: str


class StatusEventToolResult(TypedDict):
    type: Literal["tool_result"]
    name: str
    ok: bool
    preview: str


class StatusEventToolRetry(TypedDict):
    type: Literal["tool_retry"]
    name: str
    attempt: int
    error: str


class StatusEventDone(TypedDict):
    type: Literal["done"]


StatusEvent = (
    StatusEventThinking
    | StatusEventToolStart
    | StatusEventToolResult
    | StatusEventToolRetry
    | StatusEventDone
)


class ChatMessage(TypedDict):
    role: Required[Literal["system", "user", "assistant", "tool"]]
    content: Required[str | None]
    tool_calls: NotRequired[list[dict] | None]
    tool_call_id: NotRequired[str | None]


class AgentReply(TypedDict):
    reply: str
    history: list[ChatMessage]


SYSTEM_PROMPT = """你是一个能使用工具的助手。规则：
1. 需要计算、查时间、查网页时，必须先调用工具，不要凭空编数字和事实。
2. 工具返回失败时，先看错误原因，换个参数重试一次，不要直接放弃。
3. 拿到工具结果后，再用中文给用户一个简洁结论，并说明数据来源。
4. 如果用户问题疑似请教代码实现相关问题，请调用 searchChunks 工具。
"""

# 工具列表
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "calculate",
            "description": "计算数学表达式，只支持数字和 + - * / ( )",
            "parameters": {
                "type": "object",
                "properties": {
                    "expression": {
                        "type": "string",
                        "description": "例如：(1200*0.85+300)/12",
                    }
                },
            },
            "required": ["expression"],
        },
    },
    {
        "type": "function",
        "function": {
            "name": "getCurrentTime",
            "description": "获取指定时区的当前时间",
            "parameters": {
                "type": "object",
                "properties": {
                    "timezone": {
                        "type": "string",
                        "description": "例如 Asia/Shanghai",
                    }
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fetchPageText",
            "description": "抓取一个网页并返回纯文本正文（最多4000字）",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {
                        "type": "string",
                        "description": "要抓取的网页 URL, 例如 https://www.baidu.com",
                    }
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "countWords",
            "description": "统计文本中中文字符数、英文单词数和总字符数",
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {
                        "type": "string",
                        "description": "要统计的文本, 例如：hello 世界！。",
                    }
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "searchChunks",
            "description": "要搜索本地数据或搜索代码时使用，返回匹配的文本切片",
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {
                        "type": "string",
                        "description": "例如：帮我看下库存还有多少。",
                    }
                },
            },
        },
    },
]


# 调用 OpenAI 兼容的 /chat/completions 接口。地址、Key、模型名都从环境变量读取。
def call_model(messages: list[ChatMessage]) -> ChatMessage:
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("未配置 OPENAI_API_KEY，请填入真实 API Key 后再调用")
    base_url = os.environ.get("OPENAI_BASE_URL", "https://api.deepseek.com/v1").rstrip("/")
    model = os.environ.get("MODEL", "deepseek-chat")

    payload = {
        "model": model,
        "messages": messages,
        "tools": TOOLS,
        "tool_choice": "auto",
        "temperature": 0.2,
    }
    request = Request(
        f"{base_url}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=60) as response:
            data = json.loads(response.read().decode("utf-8"))
    except HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"LLM 请求失败：HTTP {e.code} {detail}") from e
    except URLError as e:
        raise RuntimeError(f"LLM 请求失败：{e.reason}") from e

    try:
        message = data["choices"][0]["message"]
    except (KeyError, IndexError, TypeError) as e:
        raise RuntimeError(f"LLM 返回格式异常：{data}") from e

    return {
        "role": "assistant",
        "content": message.get("content"),
        "tool_calls": message.get("tool_calls"),
    }


# 工具失败重试：最多 3 次，间隔递增。
def _with_retry(
    name: str,
    fn: Callable[[], ToolResult],
    on_status: Callable[[StatusEvent], None],
) -> ToolResult:
    last_error: Exception | None = None
    for attempt in range(1, 4):
        try:
            return fn()
        except Exception as e:
            last_error = e
            if attempt < 3:
                on_status(
                    {
                        "type": "tool_retry",
                        "name": name,
                        "attempt": attempt,
                        "error": str(e),
                    }
                )
                time.sleep(0.3 * attempt)
    assert last_error is not None
    raise last_error


# 核心：手写 Tool Loop。最多 5 轮，防止模型无限调用工具。
def run_agent(
    history: list[ChatMessage],
    user_input: str,
    on_status: Callable[[StatusEvent], None],
) -> AgentReply | None:
    """主循环，处理用户输入、调用工具、生成回复。"""
    messages: list[ChatMessage] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        *history,
        {"role": "user", "content": user_input},
    ]

    for _ in range(5):
        on_status({"type": "thinking"})
        # 调用大模型
        msg = call_model(messages)
        messages.append(msg)

        tool_calls = msg.get("tool_calls") or []
        if not tool_calls:
            on_status({"type": "done"})
            return {"reply": msg.get("content") or "", "history": messages[1:]}

        # 逐个处理工具调用，并把结果作为 tool 消息回传给模型
        for call in tool_calls:
            function = call.get("function") or {}
            name = str(function.get("name") or "")
            raw_args = str(function.get("arguments") or "{}")
            try:
                args = json.loads(raw_args)
            except json.JSONDecodeError:
                args = {}
            if not isinstance(args, dict):
                args = {}

            on_status({"type": "tool_start", "name": name, "args": raw_args})

            result: ToolResult
            try:
                result = _with_retry(name, lambda: execute_tool(name, args), on_status)
            except Exception as e:
                result = {"ok": False, "error": str(e)}

            if result["ok"]:
                output = result.get("output")
                if not isinstance(output, str):
                    output = json.dumps(output, ensure_ascii=False)
            else:
                output = f"ERROR: {result.get('error', '未知错误')}"

            on_status(
                {
                    "type": "tool_result",
                    "name": name,
                    "ok": result["ok"],
                    "preview": output[:120],
                }
            )
            messages.append(
                {"role": "tool", "content": output, "tool_call_id": call.get("id", "")}
            )

    return {
        "reply": "步骤已达上限（5轮），请把问题拆小一点再试。",
        "history": messages[1:],
    }

