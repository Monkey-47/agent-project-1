import os
from pathlib import Path

from agent import ChatMessage, StatusEvent, run_agent


def load_env() -> None:
    """读取项目根目录下的 .env，已存在的环境变量优先。"""
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def print_status(event: StatusEvent) -> None:
    match event:
        case {"type": "thinking"}:
            print("…思考中，判断是否需要调用工具")
        case {"type": "tool_start", "name": name, "args": args}:
            print(f"[工具] {name} 参数：{args}")
        case {"type": "tool_result", "name": name, "ok": ok, "preview": preview}:
            status = "成功" if ok else "失败"
            print(f"[工具结果] {name} {status}：{preview}")
        case {"type": "tool_retry", "name": name, "attempt": attempt, "error": error}:
            print(f"[重试] {name} 第{attempt}次失败：{error}")
        case {"type": "done"}:
            print("…完成")


def main() -> None:
    load_env()
    history: list[ChatMessage] = []

    print("Agent 项目1已启动（输入 exit 退出）")
    print("试试：帮我算 (25000*0.9+2000)/12 是多少？现在武汉是几点？\n")

    while True:
        try:
            user_input = input("你：")
        except (EOFError, KeyboardInterrupt):
            print()
            break

        if user_input.strip().lower() == "exit":
            break

        try:
            result = run_agent(history, user_input, print_status)
            if result is None:
                print("\n出错：没有拿到模型回复\n")
                continue
            history = list(result["history"])
            print(f"\n助手：{result['reply']}\n")
        except Exception as err:
            print(f"\n出错：{err}\n")


if __name__ == "__main__":
    main()
