import ast
import json
import math
import operator
import re
from datetime import datetime
from pathlib import Path
from typing import Literal, TypedDict
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from rag import call_embedding_model, cosine_similarity


class ToolResultOk(TypedDict):
    ok: Literal[True]
    output: str | dict


class ToolResultErr(TypedDict):
    ok: Literal[False]
    error: str


ToolResult = ToolResultOk | ToolResultErr


# 工具 1：计算。用 AST 白名单求值，只允许数字和 + - * / ( )，彻底杜绝任意代码执行。
_ALLOWED_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.USub: operator.neg,  # 一元负号，例如 -3
    ast.UAdd: operator.pos,
}


def _safe_eval(node: ast.AST) -> int | float:
    """递归求值一个 AST 节点，只接受数字、二元四则运算和括号分组。"""
    if isinstance(node, ast.Expression):
        return _safe_eval(node.body)
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        assert isinstance(node.value, (int, float))
        return node.value
    if isinstance(node, ast.BinOp):
        op = _ALLOWED_OPS.get(type(node.op))
        if op is None:
            raise ValueError(f"不支持的运算符：{type(node.op).__name__}")
        left = _safe_eval(node.left)
        right = _safe_eval(node.right)
        return op(left, right)
    if isinstance(node, ast.UnaryOp):
        op = _ALLOWED_OPS.get(type(node.op))
        if op is None:
            raise ValueError(f"不支持的运算符：{type(node.op).__name__}")
        return op(_safe_eval(node.operand))
    raise ValueError(f"不支持的语法：{type(node).__name__}")


def calculate(expression: str) -> ToolResult:
    # 字符白名单 只允许数字、+ - * / ( )、小数点、空白
    if not re.fullmatch(r"[0-9+\-*/().\s]+", expression):
        return {"ok": False, "error": "表达式只允许数字和 + - * / ( )"}
    try:
        tree = ast.parse(expression, mode="eval")
        value = _safe_eval(tree)
        if not isinstance(value, (int, float)) or not math.isfinite(value):
            return {"ok": False, "error": "计算结果不是有效数字"}
        return {"ok": True, "output": str(value)}
    except ZeroDivisionError:
        return {"ok": False, "error": "除数不能为 0"}
    except Exception:
        return {"ok": False, "error": "表达式无法计算，请检查括号和运算符"}


# 工具 2：当前时间。Agent 常需要"现在是几点"才能做下一步判断。
def get_current_time(timezone: str = "Asia/Shanghai") -> ToolResult:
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


# 工具 4：统计文本。Agent 常需要"这个段落有多少字"才能做下一步判断。
def count_words(text: str) -> ToolResult:
    # 总字符数（不计空白）
    total_char_count = len(re.sub(r"\s+", "", text))
    # 中文字符数
    chinese_char_count = len(re.findall(r"[\u4e00-\u9fff]", text))
    # 英文单词数
    english_word_count = len(re.findall(r"[A-Za-z]+", text))
    return {
        "ok": True,
        "output": {
            "chinese_char_count": chinese_char_count,
            "english_word_count": english_word_count,
            "total_char_count": total_char_count,
        },
    }


def search_chunks(text: str) -> ToolResult:
    """搜索代码块，返回匹配的代码块。"""
    embedding_text = call_embedding_model(text)
    # 读取 rag_res.txt 索引文件
    index_path = Path(__file__).with_name("rag_res.txt")
    if not index_path.exists():
        return {
            "ok": False,
            "error": "索引文件 rag_res.txt 不存在，请先运行 python src/rag.py 生成",
        }
    with index_path.open("r", encoding="utf-8") as f:
        function_chunks = json.load(f)

    # 计算每个代码块的余弦相似度
    similarities = [
        cosine_similarity(embedding_text, chunk["embedding"])
        for chunk in function_chunks
    ]
    # 按相似度排序 —— 必须用 key=lambda p: p[0]，
    # 否则两个相似度相等时 Python 会比较后面的 dict，直接 TypeError
    ranked = sorted(
        zip(similarities, function_chunks), key=lambda p: p[0], reverse=True
    )
    # 取前 5 个，并去掉完整向量（1024 维 ≈ 68KB JSON，白白烧 token）
    top_chunks = []
    for sim, chunk in ranked[:5]:
        slim = {k: v for k, v in chunk.items() if k != "embedding"}
        slim["similarity"] = round(sim, 4)
        top_chunks.append(slim)

    return {
        "ok": True,
        "output": {
            "search_chunks": top_chunks,
        },
    }


# 统一入口：名字 -> 执行。Agent 层只认这个表，新增工具只改这里 + tools schema。
def execute_tool(name: str, args: dict[str, object]) -> ToolResult:
    match name:
        case "calculate":
            return calculate(str(args.get("expression", "")))
        case "getCurrentTime":
            return get_current_time(str(args.get("timezone", "Asia/Shanghai")))
        case "fetchPageText":
            return fetch_page_text(str(args.get("url", "")))
        case "countWords":
            return count_words(str(args.get("text", "")))
        case "searchChunks":
            return search_chunks(str(args.get("text", "")))
        case _:
            return {"ok": False, "error": f"未知工具：{name}"}
