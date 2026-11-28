# 02: Segment Caption 与自带拼音 Hint 支持

**What to build:** Segment 数据模型支持可选 Caption（显示在待打文本上方的一行上下文，如"诗题·作者"或中译）与 Segment 级自带拼音映射。打字时 Caption 显示在待打文本上方；Hint 优先使用 Segment 自带拼音，无自带时回退现有自动注音。本票是导入功能的铺路（prefactor），用 fixture 数据即可验收。

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] Segment 支持可选 Caption 字段；含 Caption 的 Segment 打字时在待打文本上方显示该行
- [ ] 无 Caption 的 Segment 渲染与现状完全一致（回归）
- [ ] Hint 优先使用 Segment 自带拼音；多音字按自带注音提示（如"还" hái/huán 各归各）
- [ ] 无自带拼音时回退现有 Hint 行为（回归）
- [ ] 前端组件/engine 测试覆盖 Caption 渲染、Hint 优先级与两个回归场景（prior art: TypingSegment、engine-hint-skip 测试）
