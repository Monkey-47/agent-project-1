import { executeTool } from './tools.js';

export type ChatMessage = {
  role: 'system' | 'user' | 'assistant' | 'tool';
  content: string | null;
  tool_calls?: { id: string; type: 'function'; function: { name: string; arguments: string } }[];
  tool_call_id?: string;
};

export type StatusEvent =
  | { type: 'thinking' }
  | { type: 'tool_start'; name: string; args: string }
  | { type: 'tool_result'; name: string; ok: boolean; preview: string }
  | { type: 'tool_retry'; name: string; attempt: number; error: string }
  | { type: 'done' };

// 给 LLM 的工具定义（OpenAI function calling 格式，DeepSeek / Kimi / OpenAI 通用）
const TOOLS = [
  {
    type: 'function' as const,
    function: {
      name: 'calculate',
      description: '计算数学表达式，只支持数字和 + - * / ( )',
      parameters: {
        type: 'object',
        properties: { expression: { type: 'string', description: '例如：(1200*0.85+300)/12' } },
        required: ['expression'],
      },
    },
  },
  {
    type: 'function' as const,
    function: {
      name: 'getCurrentTime',
      description: '获取指定时区的当前时间',
      parameters: {
        type: 'object',
        properties: { timezone: { type: 'string', description: '例如 Asia/Shanghai' } },
      },
    },
  },
  {
    type: 'function' as const,
    function: {
      name: 'fetchPageText',
      description: '抓取一个网页并返回纯文本正文（最多4000字）',
      parameters: {
        type: 'object',
        properties: { url: { type: 'string' } },
        required: ['url'],
      },
    },
  },
];

const SYSTEM_PROMPT = `你是一个能使用工具的助手。规则：
1. 需要计算、查时间、查网页时，必须先调用工具，不要凭空编数字和事实。
2. 工具返回失败时，先看错误原因，换个参数重试一次，不要直接放弃。
3. 拿到工具结果后，再用中文给用户一个简洁结论，并说明数据来源。`;

// 工具失败重试：最多 3 次，间隔递增。这是面试很爱问的点。
async function withRetry<T>(
  name: string,
  fn: () => Promise<T>,
  onStatus: (e: StatusEvent) => void,
): Promise<T> {
  let lastError: unknown;
  for (let attempt = 1; attempt <= 3; attempt++) {
    try {
      return await fn();
    } catch (e) {
      lastError = e;
      if (attempt < 3) {
        onStatus({ type: 'tool_retry', name, attempt, error: e instanceof Error ? e.message : String(e) });
        await new Promise((r) => setTimeout(r, 300 * attempt));
      }
    }
  }
  throw lastError;
}

async function callLLM(messages: ChatMessage[]) {
  const baseUrl = (process.env.OPENAI_BASE_URL ?? 'https://api.deepseek.com/v1').replace(/\/$/, '');
  const res = await fetch(`${baseUrl}/chat/completions`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${process.env.OPENAI_API_KEY}`,
    },
    body: JSON.stringify({
      model: process.env.MODEL ?? 'deepseek-chat',
      messages,
      tools: TOOLS,
      tool_choice: 'auto',
      temperature: 0.2,
    }),
  });
  if (!res.ok) throw new Error(`LLM 请求失败：HTTP ${res.status} ${await res.text()}`);
  const data = (await res.json()) as { choices: { message: ChatMessage }[] };
  return data.choices[0].message;
}

// 没有 Key 时的模拟：只为走通 Tool Loop，帮你先验证流程，不代表真实模型能力。
function mockLLM(messages: ChatMessage[]): ChatMessage {
  const lastUser = [...messages].reverse().find((m) => m.role === 'user')?.content ?? '';
  const lastTool = [...messages].reverse().find((m) => m.role === 'tool');
  if (lastTool) {
    return { role: 'assistant', content: `（MOCK）工具返回了：${lastTool.content}。接上 Key 后，这里会由真实模型总结。` };
  }
  const match = lastUser.match(/[\d+\-*/().\s]{3,}/);
  if (match) {
    return {
      role: 'assistant',
      content: null,
      tool_calls: [
        { id: 'mock-1', type: 'function', function: { name: 'calculate', arguments: JSON.stringify({ expression: match[0].trim() }) } },
      ],
    };
  }
  return { role: 'assistant', content: '（MOCK）请先在 .env 里填 Key，或问我一道计算题来测试工具调用。' };
}

// 核心：手写 Tool Loop。最多 5 轮，防止模型无限调用工具。
export async function runAgent(
  history: ChatMessage[],
  userInput: string,
  onStatus: (e: StatusEvent) => void,
): Promise<{ reply: string; history: ChatMessage[] }> {
  const messages: ChatMessage[] = [
    { role: 'system', content: SYSTEM_PROMPT },
    ...history,
    { role: 'user', content: userInput },
  ];
  const useMock = process.env.MOCK === 'true' || !process.env.OPENAI_API_KEY;

  for (let step = 0; step < 5; step++) {
    onStatus({ type: 'thinking' });
    const msg = useMock ? mockLLM(messages) : await callLLM(messages);
    messages.push(msg);

    if (!msg.tool_calls?.length) {
      onStatus({ type: 'done' });
      return { reply: msg.content ?? '', history: messages.slice(1) };
    }

    for (const call of msg.tool_calls) {
      const name = call.function.name;
      let args: Record<string, unknown> = {};
      try {
        args = JSON.parse(call.function.arguments || '{}');
      } catch {
        args = {};
      }
      onStatus({ type: 'tool_start', name, args: call.function.arguments });
      // 注意：这里重试的是“执行工具”本身，LLM 参数解析失败也算一次工具失败，会回传给模型。
      const result = await withRetry(name, () => executeTool(name, args), onStatus).catch((e) => ({
        ok: false as const,
        error: e instanceof Error ? e.message : String(e),
      }));
      const output = result.ok ? result.output : `ERROR: ${result.error}`;
      onStatus({
        type: 'tool_result',
        name,
        ok: result.ok,
        preview: output.slice(0, 120),
      });
      messages.push({ role: 'tool', content: output, tool_call_id: call.id });
    }
  }
  return { reply: '步骤已达上限（5轮），请把问题拆小一点再试。', history: messages.slice(1) };
}
