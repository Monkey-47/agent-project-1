# 项目1：能调用工具的聊天助手

目标不是做个聊天框，而是跑通 Agent 最核心的一环：**手写 Tool Loop**。

## 架构（面试就按这个讲）

```
用户输入 -> LLM 判断要不要调用工具
  ├─ 不调用 -> 直接回答
  └─ 调用工具 -> 执行工具（失败重试最多3次）
        -> 把工具结果追加进对话历史
        -> 再交给 LLM，直到它不再调用工具，或达到 5 轮上限
```

为什么手写，不直接用框架？
框架会把上面这段藏起来。面试官对 5 年经验的人，常问"不用 LangChain 你自己怎么实现一遍"，这份代码就是答案。

## 工具清单

| 工具 | 作用 | 故意留下的坑 |
|---|---|---|
| calculate | AST 白名单安全计算，只允许数字和 +-*/() | 参数非法、除零、括号错误要回传给模型 |
| getCurrentTime | 查指定时区时间 | 时区写错要报错，不要编时间 |
| fetchPageText | 抓网页正文，8 秒超时，截断 4000 字 | 网络失败、空页面、HTTP 非 200 都要处理 |
| countWords | 统计中文、英文、总字符数 | — |

## 快速启动

Python 3.12+，零外部依赖（除了 `.env` 加载和 Windows 时区库）。

```bash
cd agent-project-1

# 建虚拟环境（推荐）
python -m venv .venv
# PowerShell 激活
.\.venv\Scripts\Activate.ps1

# 装依赖
pip install -r requirements.txt

# 方式一：没有 Key，先走通流程（推荐先跑这个）
MOCK=true python src/index.py
# 试试：帮我算 (25000*0.9+2000)/12 是多少？

# 方式二：接真实模型
cp .env.example .env
# 填入 OPENAI_API_KEY，默认是 DeepSeek 兼容接口，也可换成其他 OpenAI 兼容服务
python src/index.py
# 试试：现在武汉是几点？再帮我算 (25000*0.9+2000)/12
# 再试试：帮我抓 https://example.com 的正文并总结
```

## 你要动手改的 3 个地方（这就是学习点）

1. **在 `src/tools.py` 加一个工具**：比如 `searchJobs(keyword, city)`，先返回模拟数据，跑通后再接真实接口。记住：Agent 层只认 `execute_tool` 这张表。
2. **在 `src/agent.py` 调 `SYSTEM_PROMPT`**：把"工具失败先重试一次"改成你的措辞，观察模型行为变化。
3. **故意制造失败**：给 `calculate` 传 `1/0` 或非法表达式，给 `fetchPageText` 传一个打不开的 URL，看重试和回传逻辑是不是按预期走。

## 下一步（项目1的第二步）

- 把命令行版改成 Web 版：前端用你熟悉的 React/Vue 展示"思考中 → 调用了哪个工具 → 工具结果 → 最终回答"的中间状态
- 把最终回答改成流式输出（SSE），这是前端的优势项
- 再往后就是项目2：RAG + MCP + LangGraph 多步编排

## 面试话术模板

> "这个项目我没有直接用框架封装，而是自己实现了 Tool Loop：LLM 返回 tool_calls 后，我按名字分发到工具表，工具失败会重试 3 次并把错误回传给模型，最多循环 5 轮防死循环。历史消息会把 system、user、assistant、tool 四种角色都保留，这样模型下一轮才能基于工具结果做判断。"
