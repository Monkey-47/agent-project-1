import json
import textwrap
from pathlib import Path

from dotenv import load_dotenv

from agent import ChatMessage, StatusEvent, run_agent


def load_env() -> None:
    """读取项目根目录下的 .env，已存在的环境变量优先。"""
    env_path = Path(__file__).resolve().parent.parent / ".env"
    load_dotenv(dotenv_path=env_path, override=False)


def _format_payload(value: str) -> str:
    """尽量把 JSON 参数或结果格式化成易读文本。"""
    try:
        value = json.dumps(json.loads(value), ensure_ascii=False, indent=2)
    except (json.JSONDecodeError, TypeError):
        pass
    return textwrap.indent(value, "    ")


def print_status(event: StatusEvent) -> None:
    match event:
        case {"type": "thinking"}:
            print("\n🤔 正在分析问题…")
        case {"type": "tool_start", "name": name, "args": args}:
            print(f"\n🛠️  调用工具：{name}")
            print(f"📥 参数：\n{_format_payload(args)}")
        case {"type": "tool_result", "name": name, "ok": ok, "preview": preview}:
            icon = "✅" if ok else "❌"
            label = "执行成功" if ok else "执行失败"
            print(f"{icon} 工具结果：{name}｜{label}")
            print(_format_payload(preview))
        case {"type": "tool_retry", "name": name, "attempt": attempt, "error": error}:
            print(f"🔄 {name} 第 {attempt} 次调用失败，准备重试：{error}")
        case {"type": "done"}:
            print("🏁 推理完成")


def main() -> None:
    load_env()
    history: list[ChatMessage] = []

    print("✨ Agent 项目已启动")
    print("输入 exit 退出。可以试试：帮我算 (25000*0.9+2000)/12 是多少？\n")

    while True:
        try:
            user_input = input("👤 你：")
        except (EOFError, KeyboardInterrupt):
            print("\n👋 已退出")
            break

        if user_input.strip().lower() == "exit":
            print("👋 已退出")
            break

        try:
            result = run_agent(history, user_input, print_status)
            if result is None:
                print("\n⚠️ 没有收到模型回复\n")
                continue
            history = list(result["history"])
            print(f"\n🤖 助手：\n{result['reply']}\n")
        except Exception as err:
            print(f"\n💥 运行出错：{err}\n")


if __name__ == "__main__":
    main()
