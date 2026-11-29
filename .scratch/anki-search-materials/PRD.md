# Anki 搜索素材 — 保存搜索串、实时求值 PRD

Status: ready-for-agent

## Problem Statement

牌组导入模式（AK-01~07）把 Anki 内容变成静态快照：四步导入流程、服务器双份数据、diff 引擎维持一致，且「每日新卡」「到期复习卡」这类动态玩法根本无法表达——`is:new` 集合随孩子打字自然收缩，快照永远是全集。Anki 搜索语法的表达力（tag/字段/时间/状态）被牌组粒度浪费。

## Solution

家长保存一条 **Anki 搜索串**（标题默认为搜索串、可改），保存前实时预览命中数。孩子打开素材时，后端对**服务器常驻 collection 副本**实时求值，**随机抽取 N 张**（家长可配，默认 20）作为本次练习。无进度：打完即弃、无继续提示、XP 每次照常发放。数据新鲜度走 stale-while-revalidate：打开即用现有副本，后台自动增量同步。**替换**牌组导入模式。

定位仍遵循 ADR 0003：内容源、不评分、不回写。架构决策详见 ADR 0004。

## User Stories

### 家长 — 创建与管理

1. As a parent, I want to type an Anki search string and see live match count + 3 sample cards before saving, so that I know my syntax works
2. As a parent, I want quick-template buttons (某牌组新卡 / 某牌组到期 / 某牌组全部), so that common decks need no syntax knowledge
3. As a parent, I want per-model typing/Caption field config with heuristic pre-fill, so that obvious decks just work (reuses AK-05 heuristics)
4. As a parent, I want to configure how many cards are drawn per session (N, default 20), so that daily sessions fit my child's attention span
5. As a parent, I want a default title = search string that I can rename (e.g.「KET 每日新卡」), so that materials stay readable
6. As a parent, I want to disable (hide) or delete a search material, so that I control what my child sees
7. As a parent, I want the manual「立即同步」button kept, so that I control heavy first-time syncs

### 孩子 — 打字

8. As a player, I want Anki search materials in the same Material Library (mixed, with a dynamic badge), so that I find them like any other material
9. As a player, I want to click and start typing immediately (no resume/restart dialog), so that each session is a fresh round
10. As a player, I want every session to draw a random N cards from the current match set, so that repeat sessions feel fresh
11. As a player, I want Caption and ruby-pinyin hints to work exactly like before, so that tricky characters stay solvable
12. As a player, I want XP to be awarded every completed session, so that my daily goal counts this practice

### 数据流

13. As a parent, I want the collection copy to live in a persistent data dir (not /tmp), so that syncs survive restarts
14. As a system, materials should render instantly from the resident copy while an incremental sync runs in the background (stale-while-revalidate), with a light「内容已更新」notice after

## Implementation Decisions

- **数据源**：collection 副本常驻化（`backend/data/anki/collection.anki2`，替换 tempfile 一次性缓存）；gateway 新增 `search_notes(query) -> notes`（`find_notes` + 现有 note 契约），与 `get_notes` 共享转换管线
- **求值流程**（打字端点）：`search_notes(query)` → 随机抽 N → `convert_notes`（现有转换器）→ 返回临时 segments（含 caption/pinyinMap/noteId/fingerprint）；segment 集不落库
- **无进度语义**：动态素材不写 Progress；完成时走专用 awarding 端点：按 correctChars 发 XP + add_time，不存任何进度记录
- **副本刷新**：打开动态素材（或其详情）时，副本 mtime 距上次同步超过阈值则后台线程触发增量 sync；打字不等待。手动「立即同步」按钮 + 状态轮询保留现状
- **替换清单**：废弃牌组树 UI、import-preview、import、resync diff、decks/select 勾选（AK-05~07 的 UI 与 deckId 身份）；保留 sync/status 端点、gateway（login_and_sync/list_decks 不再需要对外——牌组树废弃后 list_decks 仅内部使用或移除）、converter、版本守卫
- **Material 模型**：`source: "anki-search"`，字段 `{query, title, visible, drawCount, fieldConfig}`；title 默认 = query
- **前端**：管理页 Anki 区重做（输入框 + 预览 + 模板 + 列表 + 停用/删除 + 字段配置）；素材库混排 + 「Anki 动态」徽标 + 点击直接开打（跳过继续/重新开始对话框）；打完走 awarding 流程 + 现有 xpPopup
- 命中 0 张：保存被预览拦截；打字时求值为空 → 友好空状态（「今日任务已完成或无匹配卡片」）

## Testing Decisions

- fake gateway 扩展 `search_notes`（fixture notes 可变）；求值 → 抽取 → 转换在 API seam 集成测试（prior art: test_anki_api.py）
- 随机抽取的确定性：seed 注入或多次运行断言「数量 = min(N, 命中数) + 全部来自命中集」
- awarding 端点：XP 增长断言 + 不产生 progress 记录断言
- 无进度语义：PUT progress 对动态素材 404/400
- 前端：AnkiPanel 重做后的组件测试、预览交互、素材库徽标、直接开打（prior art: AdminPage.test.ts / PlayPage.test.ts）

## Out of Scope

- 桌面 AnkiConnect 直连（未来增强）
- 定时自动同步（维持 ADR 0003 决策）
- 动态素材的进度/继续/复习间隔语义（明确不要——ADR 0004）
- 已导入静态 Anki 素材迁移（不存在此类数据，实测 source=anki 为 0）

## Further Notes

- 设计质询记录：2026-11-29 grill 会话，动机 C+D、数据源 A（服务器副本）、语义 B（动态）、无进度、替换导入——CONTEXT.md 术语与 ADR 0004 已同步
- 真实环境参考：457 牌组 / 1.9 万卡，增量同步 ~18s，必须后台化不阻塞打字
