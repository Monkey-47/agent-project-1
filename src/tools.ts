export type ToolResult = { ok: true; output: string } | { ok: false; error: string };

// 工具 1：计算。只允许数字和 +-*/()，避免直接 eval 任意代码。
export function calculate(expression: string): ToolResult {
  if (!/^[0-9+\-*/().\s]+$/.test(expression)) {
    return { ok: false, error: '表达式只允许数字和 + - * / ( )' };
  }
  try {
    const value = Function(`"use strict"; return (${expression})`)() as number;
    if (typeof value !== 'number' || !Number.isFinite(value)) {
      return { ok: false, error: '计算结果不是有效数字' };
    }
    return { ok: true, output: String(value) };
  } catch {
    return { ok: false, error: '表达式无法计算，请检查括号和运算符' };
  }
}

// 工具 2：当前时间。Agent 常需要“现在是几点”才能做下一步判断。
export function getCurrentTime(timezone = 'Asia/Shanghai'): ToolResult {
  try {
    return {
      ok: true,
      output: new Intl.DateTimeFormat('zh-CN', {
        dateStyle: 'full',
        timeStyle: 'medium',
        timeZone: timezone,
      }).format(new Date()),
    };
  } catch {
    return { ok: false, error: `不支持的时区：${timezone}` };
  }
}

// 工具 3：抓网页正文。真实 Agent 一定会遇到网络失败、超时、空页面。
export async function fetchPageText(url: string): Promise<ToolResult> {
  try {
    const res = await fetch(url, {
      headers: { 'User-Agent': 'agent-project-1/0.1' },
      signal: AbortSignal.timeout(8000),
    });
    if (!res.ok) return { ok: false, error: `HTTP ${res.status}` };
    const html = await res.text();
    const text = html
      .replace(/<script[\s\S]*?<\/script>/gi, ' ')
      .replace(/<style[\s\S]*?<\/style>/gi, ' ')
      .replace(/<[^>]+>/g, ' ')
      .replace(/\s+/g, ' ')
      .trim()
      .slice(0, 4000);
    if (!text) return { ok: false, error: '页面没有可提取的正文' };
    return { ok: true, output: text };
  } catch (e) {
    return { ok: false, error: e instanceof Error ? e.message : '抓取失败' };
  }
}

// 统一入口：名字 -> 执行。Agent 层只认这个表，新增工具只改这里 + tools schema。
export async function executeTool(
  name: string,
  args: Record<string, unknown>,
): Promise<ToolResult> {
  switch (name) {
    case 'calculate':
      return calculate(String(args.expression ?? ''));
    case 'getCurrentTime':
      return getCurrentTime(String(args.timezone ?? 'Asia/Shanghai'));
    case 'fetchPageText':
      return fetchPageText(String(args.url ?? ''));
    default:
      return { ok: false, error: `未知工具：${name}` };
  }
}
