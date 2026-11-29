# 03: 前端整洁性小项合集

**Status:** needs-triage

## 清单（均为 Wave FINAL F2 审查记录的次要项，2026-11-29）

1. **handleAuthError 4 份拷贝**：AuthGate.vue / AdminPage.vue / AnkiPanel.vue / PlayPage.vue 各有一份「Invalid token|Not authenticated」判断，SettingsPage 另有 2 处 inline。语义差异（是否重置 authenticated 状态）各有环境原因，但可提取到 api/auth.ts 共享（PlayPage 无 AuthGate 的差异用参数表达）。
2. **anki.ts fetch 样板**：10 个函数各带 ~8 行相同 fetch/err.detail 样板（约 80 行重复）——内部 `ankiFetch` helper 可显著缩表。与 codebase 其他 api 文件手写风格一致，非急迫。
3. **命名小不对称**：backend `create_search_material` 实为 upsert（前端叫 saveAnkiSearchMaterial）；`preview_search` 脱离 `*_search_material` 序列；`_SEARCH_SOURCE` 常量在 router 定义但 progress.py 硬编码 `"anki-search"` 字符串。
4. **AdminPage isHidden 注释文案**：仍说 "hidden anki materials"（现为 anki-search 语义）。

来源：Wave FINAL F2 审查 + 修复回路（2026-11-29）。
