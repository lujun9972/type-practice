# 06: 清理快照导入遗留

**What to build:** 删除被替换的快照导入路径（端点、UI、测试、契约方法），保留仍有用的资产。

**Blocked by:** 04, 05

**Status:** done — commit ca29b9b

- [ ] 删除：import-preview / import / resync / decks/select 端点及其测试；resync diff 引擎（_group_by_note/_resync_material）；deckId 身份与 fieldConfig 的快照语义残留；前端 AnkiPanel 牌组树/导入表单/勾选 UI 残留代码
- [ ] 删除或内部化：gateway.list_decks（牌组树废弃后若无消费者则移除）；get_notes 若仅 search_notes 可替代则合并
- [ ] 删除：awardedFingerprints 防刷机制（仅快照 diff 需要，动态语义下 XP 照发；快照素材已不存在）——连同 progress.py 的 setdefault 透传
- [ ] 保留：sync/status 端点、converter、Caption/拼音 Hint、转换测试、凭据脱敏
- [ ] 全量测试通过 + vue-tsc 0 error + 文档同步（README 若提及导入模式则更新）
