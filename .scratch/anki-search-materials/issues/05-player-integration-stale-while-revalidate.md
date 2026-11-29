# 05: 孩子端集成 — 混排徽标、直接开打、stale-while-revalidate

**What to build:** 素材库混排动态素材（「Anki 动态」徽标）；点击直接进入打字（无继续/重新开始对话框）；打开时副本过期后台自动增量同步；打完走 awarding + 现有 xpPopup。

**Blocked by:** 03

**Status:** done — commit a85b10f

- [ ] MaterialBrowser/PlayPage：动态素材渲染徽标；点击跳过 continue/restart 逻辑直接开打（session 端点拿 segments）
- [ ] 打完（全部 segment complete）→ 调 award 端点 → xpPopup 显示 +N XP；无「保存进度」调用
- [ ] 打开动态素材时：若副本超阈值（如 >1h 未同步）后台触发增量 sync（fire-and-forget），完成 toast「内容已更新」；打字不等待
- [ ] 空命中状态页（「今日任务已完成或无匹配卡片」+ 返回按钮）
- [ ] 组件/集成测试：徽标渲染、直接开打路径、award 调用参数、xpPopup 触发、空状态
