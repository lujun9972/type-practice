# 05: 导入牌组为 Anki Material

**What to build:** 端到端主路径：家长在管理页选牌组、按卡片类型配置打字字段与可选 Caption 字段（启发式默认值预填）→ 生成一个 Anki Material：标题 = 完整牌组路径、子树展平、卡片按 Anki 加卡顺序排列。素材库可见，孩子可完整打完，Caption 与拼音 Hint 全程生效；XP 与 Daily Goal 正常计入。

**Blocked by:** 02（Caption 与拼音 Hint 支持）、03（AnkiGateway + 手动同步 + 牌组列表）、04（卡片内容转换器）

**Status:** done (superseded by ADR 0004 search-string mode — snapshot import path removed in AS-06)

- [ ] 管理页可为选中牌组配置每种卡片类型的打字字段与可选 Caption 字段，启发式默认值预填
- [ ] 导入生成一个 Material：标题为完整牌组路径，子牌组卡片展平，按加卡顺序排列
- [ ] Segment 内容经转换器清洗（无 HTML/cloze 残留），Caption 与拼音映射就位
- [ ] 孩子端素材库可见、可进入打字，Caption 显示、Hint 用自带拼音
- [ ] 打完 Segment 获得 XP、计入 Daily Goal（复用现有机制，segment-complete 事件含 correctChars）
- [ ] 重复导入同一牌组不产生第二个 Material（deck id 为稳定身份，更新式覆盖）
- [ ] API 集成测试（fake gateway）覆盖端到端导入；管理页组件测试覆盖配置表单交互
