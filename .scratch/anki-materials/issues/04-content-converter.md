# 04: 卡片内容转换器（纯模块）

**What to build:** 纯转换模块（照 subtitle_parser 模式）：卡片字段文本 → 剥 HTML（img/sound/样式标签）、去 cloze 标记保留全文、提取 ruby 注音为逐字拼音映射 → 走现有 splitter 切成 Segment → Caption 归卡（应用于该卡全部 Segment）、拼音映射按 Segment 字符归属分发。输入以 03 定下的 note 数据契约为准。

**Blocked by:** 03（AnkiGateway + 手动同步 + 牌组列表）

**Status:** ready-for-agent

- [ ] ruby 注音提取为逐字映射，剥离标签后正文干净（如 `<ruby>山<rt>shān</rt></ruby>` → 正文"山" + 映射 山→shān）
- [ ] cloze 标记去除、保留完整句文本（如 `{{c1::己所不欲}}，勿施于人` → 打全文）
- [ ] img/sound/样式标签全部剥离
- [ ] 长文本经现有 splitter 切分为 20–40 字 Segment，拼音映射与 Caption 正确分发到各 Segment
- [ ] 纯单元测试覆盖四类标记单独与混合出现的 fixture（prior art: subtitle parser、splitter 测试）
