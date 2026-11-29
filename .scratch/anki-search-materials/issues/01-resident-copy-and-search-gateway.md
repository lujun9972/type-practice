# 01: collection 副本常驻化 + search_notes gateway 方法

**What to build:** collection 缓存从 tempfile 一次性目录迁到 `backend/data/anki/collection.anki2`（常驻，重启存活）；AnkiGateway 契约新增 `search_notes(query) -> notes`（`find_notes` 完整 Anki 搜索语法），fake/real 双实现同步；手动「立即同步」+ 状态轮询保留现状。

**Blocked by:** None

**Status:** done — commit 6b0bbde

- [ ] real.py collection 默认路径改为 `backend/data/anki/collection.anki2`（数据目录注入模式，同 video dir；目录不存在自动创建）
- [ ] gateway 契约新增 `search_notes(query: str) -> list[note dict]`（契约同 get_notes 元素：noteId/modelName/fields/tags）；未同步过时 raise AnkiGatewayError
- [ ] real 实现用 `col.find_notes(query)` + 现有 note 读取逻辑；fake 实现 fixture 可变
- [ ] AnkiWeb 搜索语法非法时（find_notes 抛异常）→ AnkiGatewayError 带原始错误信息
- [ ] 26.09.4 下真实验证一次 search_notes（如 `deck:00.古诗词` 命中数与 list_decks 卡数一致）
- [ ] 测试：fake 注入 + 非法 query 错误路径；全量无回归
