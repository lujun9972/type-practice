# 01: AnkiPanel 列表命中数改用轻量 count 端点

**Status:** needs-triage

## 背景

AnkiPanel 列表的「命中规模」列当前对每个素材并发调 `GET /api/anki/search-materials/preview`（AS-04 实现，按 id 缓存）。preview 是重接口：`search_notes` 全量求值 + 3 张样卡清洗 + 对全部命中 notes 跑 `_suggest_fields` 启发式——列表行只需要 count。

真实环境（457 牌组 / 1.9 万卡）下，管理页每次加载对每行素材做一次全量计算（find_notes 索引查询本身快，但样卡清洗与启发式是 O(N×fields)）。

## 建议

新增轻量端点 `GET /api/anki/search-materials/count?query=`（仅 `len(search_notes(query))`，跳过样卡与启发式），前端列表改用它；preview 保留给保存/编辑流程。

来源：Wave FINAL F2 审查（2026-11-29，anki-search-materials 实施）。
