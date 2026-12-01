# 动手任务：给项目 1 加第 4 个工具 countWords

## 任务

给项目 1 加一个新工具 `countWords`，统计一段文字。

## 输入

- `text`：字符串，必填

## 返回

- 总字符数（不含空格）
- 中文字符数
- 英文单词数

## 验证

1. 直接调用验证（用 `npx tsx` 直接调 `executeTool`）：
   `executeTool('countWords', {text:'Hello 你好世界'})`
   预期结果：总字符 9 / 中文 4 / 英文单词 1
2. 再跑一遍主流程，确认旧工具没坏：
   `MOCK=true npm run dev`
   问一道算术题，看 `calculate` 是不是还正常。

## 沉淀

在学习沉淀本记一条：加一个工具要改哪几处，漏掉一处会有什么症状。
