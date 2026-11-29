# 07: 勾选/取消勾选（隐藏语义）

**What to build:** 取消勾选已导入牌组 → 对应 Anki Material 隐藏（孩子端素材库不可见）但 Progress 保留；重新勾选 → 恢复可见、进度完好。管理页提供勾选状态管理。

**Blocked by:** 05（导入牌组为 Anki Material）

**Status:** done (superseded by ADR 0004 search-string mode — snapshot import path removed in AS-06)

- [ ] 取消勾选后 Material 从孩子端素材库消失
- [ ] 隐藏期间 Progress 保留；重新勾选后 Material 恢复可见、进度完好
- [ ] 再勾选后的后续同步与 06 的 diff 语义兼容（隐藏期间牌组变化，恢复后下次同步正常 diff，不重建不丢进度）
- [ ] API 测试覆盖取消/恢复场景；管理页组件测试覆盖勾选交互
