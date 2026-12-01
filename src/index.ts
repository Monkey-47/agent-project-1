import 'dotenv/config';
import readline from 'node:readline';
import { runAgent, type ChatMessage } from './agent.js';

const rl = readline.createInterface({ input: process.stdin, output: process.stdout });
const history: ChatMessage[] = [];

console.log('Agent 项目1已启动（输入 exit 退出）');
console.log('试试：帮我算 (25000*0.9+2000)/12 是多少？现在武汉是几点？');
console.log('没有 Key 时先跑 MOCK：MOCK=true npm run dev\n');

function ask(): void {
  rl.question('你：', async (input) => {
    if (input.trim().toLowerCase() === 'exit') {
      rl.close();
      return;
    }
    try {
      const { reply, history: next } = await runAgent(history, input, (e) => {
        if (e.type === 'thinking') console.log('…思考中，判断是否需要调用工具');
        if (e.type === 'tool_start') console.log(`[工具] ${e.name} 参数：${e.args}`);
        if (e.type === 'tool_result') console.log(`[工具结果] ${e.name} ${e.ok ? '成功' : '失败'}：${e.preview}`);
        if (e.type === 'tool_retry') console.log(`[重试] ${e.name} 第${e.attempt}次失败：${e.error}`);
      });
      history.length = 0;
      history.push(...next);
      console.log(`\n助手：${reply}\n`);
    } catch (err) {
      console.log(`\n出错：${err instanceof Error ? err.message : String(err)}\n`);
    }
    ask();
  });
}

ask();
