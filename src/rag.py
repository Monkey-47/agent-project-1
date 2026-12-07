import ast
import math
from pathlib import Path
from typing import TypedDict

from dotenv import load_dotenv

load_dotenv()  # 自动找 .env，把 DASHSCOPE_API_KEY 等注入环境变量

import dashscope  # noqa: E402 — dotenv 必须在 import dashscope 之前执行


class CodeChunk(TypedDict):
    text: str  # 代码块文本
    source: str  # 代码文件路径
    symbol: str  # 函数名或类名
    start_line: int  # 代码块开始行号
    end_line: int | None  # 代码块结束行号
    embedding: list[float]  # 嵌入向量


# 项目根目录
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def read_source(path: str | Path) -> tuple[str, str]:
    input_path = Path(path).expanduser()

    if input_path.is_absolute():
        file_path = input_path.resolve()
    else:
        file_path = PROJECT_ROOT / input_path

    if not file_path.exists():
        raise FileNotFoundError(f"文件不存在：{file_path}")
    if not file_path.is_file():
        raise ValueError(f"路径不是文件：{file_path}")

    # 读取源码文件
    source_content = file_path.read_text(encoding="utf-8")
    # 转换为相对路径
    source = file_path.relative_to(PROJECT_ROOT).as_posix()

    return source_content, source


def call_embedding_model(input_texts: str) -> list[float]:
    """调用嵌入模型，返回向量。"""
    dashscope.base_http_api_url = (
        "https://llm-2q088kgzfhbm6zfp.cn-beijing.maas.aliyuncs.com/api/v1"
    )

    resp = dashscope.TextEmbedding.call(
        model="qwen3.7-text-embedding", input=input_texts
    )
    # resp.output 是 dict：{"embeddings": [{"embedding": [...], "text_index": 0}]}
    if resp.status_code != 200 or not resp.output or "embeddings" not in resp.output:
        raise RuntimeError(
            f"嵌入模型调用失败：status={resp.status_code}, output={resp.output}"
        )
    return list(resp.output["embeddings"][0]["embedding"])


def load_code_chunks(source_path: str | Path) -> list[CodeChunk]:
    """
    从指定路径加载代码块
    """
    source_content, source = read_source(source_path)

    # 函数块
    function_chunks: list[CodeChunk] = []
    tree = ast.parse(source_content, filename=source, mode="exec")
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)):
            code_segment = ast.get_source_segment(source_content, node) or ""
            code_embedding = call_embedding_model(code_segment)

            function_chunks.append(
                {
                    "text": code_segment,
                    "source": source,
                    "symbol": node.name,
                    "start_line": node.lineno,
                    "end_line": node.end_lineno,
                    "embedding": code_embedding,
                }
            )

    return function_chunks


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """计算两个向量的余弦相似度。"""
    # 计算向量的点积
    dot_product = sum(x * y for x, y in zip(a, b))
    # 计算向量的模长
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))

    if norm_a == 0 or norm_b == 0:
        return 0.0

    return dot_product / (norm_a * norm_b)


if __name__ == "__main__":
    import json

    chunks = load_code_chunks("src/tools.py")
    out_path = Path(__file__).with_name("rag_res.txt")
    out_path.write_text(
        json.dumps(chunks, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"已保存 {len(chunks)} 个块到 {out_path}")
