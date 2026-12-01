import math
import re
from datetime import datetime
from typing import TypedDict
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError


class ToolResultOk(TypedDict):
    ok: True
    output: str


class ToolResultErr(TypedDict):
    ok: False
    error: str


ToolResult = ToolResultOk | ToolResultErr


# 工具 1：计算。只允许数字和 +-*/()，避免直接 eval 任意代码。
def calculate(expression: str) -> ToolResult:
    if not re.fullmatch(r"[0-9+\-*/().\s]+", expression):
        return {"ok": False, "error": "表达式只允许数字和 + - * / ( )"}
    try:
        value = eval(expression, {"__builtins__": {}}, {})
        if not isinstance(value, (int, float)) or not math.isfinite(value):
            return {"ok": False, "error": "计算结果不是有效数字"}
        return {"ok": True, "output": str(value)}
    except Exception:
        return {"ok": False, "error": "表达式无法计算，请检查括号和运算符"}


# 工具 2：当前时间。Agent 常需要"现在是几点"才能做下一步判断。
def current_time(timezone: str = "Asia/Shanghai") -> ToolResult:
    try:
        import zoneinfo
        tz = zoneinfo.ZoneInfo(timezone)
        now = datetime.now(tz)
        return {"ok": True, "output": now.strftime("%Y年%m月%d日 %H:%M:%S")}
    except Exception:
        return {"ok": False, "error": f"不支持的时区：{timezone}"}


# 工具 3：抓网页正文。真实 Agent 一定会遇到网络失败、超时、空页面。
def fetch_page_text(url: str) -> ToolResult:
    try:
        req = Request(url, headers={"User-Agent": "agent-project-1/0.1"})
        with urlopen(req, timeout=8) as res:
            html = res.read().decode("utf-8", errors="replace")

        text = re.sub(r"<script[\s\S]*?</script>", " ", html, flags=re.IGNORECASE)
        text = re.sub(r"<style[\s\S]*?</style>", " ", text, flags=re.IGNORECASE)
        text = re.sub(r"<[^>]+>", " ", text)
        text = re.sub(r"\s+", " ", text).strip()[:4000]

        if not text:
            return {"ok": False, "error": "页面没有可提取的正文"}
        return {"ok": True, "output": text}
    except HTTPError as e:
        return {"ok": False, "error": f"HTTP {e.code}"}
    except (URLError, TimeoutError, OSError) as e:
        return {"ok": False, "error": str(e)}
    except Exception as e:
        return {"ok": False, "error": str(e)}

# 统一入口：名字 -> 执行。Agent 层只认这个表，新增工具只改这里 + tools schema。
def execute_tool(name: str, args: dict[str, object]) -> ToolResult:
    match name:
        case "calculate":
            return calculate(str(args.get("expression", "")))
        case "getCurrentTime":
            return current_time(str(args.get("timezone", "Asia/Shanghai")))
        case "fetchPageText":
            return fetch_page_text(str(args.get("url", "")))
        case _:
            return {"ok": False, "error": f"未知工具：{name}"}