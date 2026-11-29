# 02: AnkiPanel 拆分 + 轮询逻辑提取 composable

**Status:** needs-triage

## 背景

AnkiPanel.vue 重做后 984 行（重做前 584），script ~400 行达拆分阈值。另外 `/api/anki/sync/status` 轮询存在两处独立实现：

- AnkiPanel.startPolling（1s interval，等终态、出错即停——管理侧）
- PlayPage SWR watch（5s setTimeout 链 + generation 计数，观察 syncing→success 翻转、best-effort 容错——孩子侧）

语义确有差异，但「轮询 sync 状态」基建可参数化为 composable，且两处间隔/停止语义的差异目前没有共享文档说明。

## 建议

- 保存表单拆子组件（预览 + 字段配置 + drawCount 输入）
- 提取 `useSyncStatusPolling` composable（参数：间隔、终态策略、翻转观察）
- 拆分时补两处轮询语义差异的文档注释

来源：Wave FINAL F2 审查（2026-11-29）。
