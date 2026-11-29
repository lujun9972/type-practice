# 06: 重新同步最小 diff

**What to build:** 对已勾选牌组重新同步时按 note 身份做最小 diff：新增卡追加 Segment、内容指纹变化的卡替换其 Segment 并仅重置该卡进度、Anki 侧删除的卡移除 Segment、未变动卡的进度完全保留。XP 以卡片内容身份只发一次，防止 diff 重置后重打刷 XP。

**Blocked by:** 05（导入牌组为 Anki Material）

**Status:** done (superseded by ADR 0004 search-string mode — snapshot import path removed in AS-06)

- [ ] 新增卡：再同步后追加为新 Segment，已有进度不受影响
- [ ] 变更卡：仅该卡的 Segment 被替换、仅该部分进度重置；其他卡进度保留
- [ ] 删除卡：对应 Segment 移除
- [ ] 未变动卡：进度完全保留（场景：家长每周加 5 张卡，孩子打到 300/546 的进度不掉）
- [ ] XP 防重复：内容被重置后重打同一卡片内容不再发第二次 XP
- [ ] API 集成测试覆盖 新增/变更/删除/不变 四场景 + 进度断言（fake gateway 改动 fixture 数据模拟两次同步）
