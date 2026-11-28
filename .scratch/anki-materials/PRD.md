# Anki Material — 把 Anki 牌组接入打字练习 PRD

Status: ready-for-agent

## Problem Statement

孩子在 app 里打的内容来自 LLM 生成或网页抓取，与学业脱节。家长在 Anki 里精心维护着孩子的学习内容（唐诗三百首、笠翁对韵、Love or Money? 英汉对照、KET 单词拼写……约 1.9 万张卡），但这些内容无法变成打字素材——打字时间被随机内容占用，真正要熟悉的内容反而要靠单独的工具去复习。

## Solution

家长在管理页配置 AnkiWeb 账号（凭据脱敏显示），一键同步孩子的卡库，浏览牌组树（带卡数）并勾选导入。每张卡的指定字段经清洗后走现有切分逻辑变成 Segment，可选的 Caption（诗题·作者、中译文）显示在待打文本上方，卡里自带的 ruby 注音优先喂给 Hint。重新同步按卡片身份做最小 diff——家长加几张新卡不会清掉孩子打了一半的进度。孩子端零学习成本：Anki Material 就在素材库里，和其他 Material 一样打、一样得 XP。

定位遵循 ADR 0003：**内容源，不是复习通道**——无评分、无回写、无到期语义。

## User Stories

### 凭据与同步

1. As a parent, I want to configure my AnkiWeb account username and password in the admin settings, so that the server can pull my child's card collection without manual file exports
2. As a parent, I want the password shown masked (e.g. `••••••`) in the config display, so that it is not exposed to anyone who opens the admin page
3. As a parent, I want saving other config fields while the password shows masked to keep the stored password, so that the placeholder never overwrites my real credential
4. As a parent, I want a manual "立即同步" button in the admin page, so that I control when the (potentially slow, first-time several minutes) AnkiWeb sync runs
5. As a parent, I want the sync to run as a background task with a pollable status, so that the admin page stays responsive during a long sync
6. As a parent, I want sync errors surfaced in the admin page (wrong password, network unreachable, protocol mismatch), so that I know why a sync failed
7. As a parent, I want a failed sync to leave already-imported materials untouched, so that a bad sync never destroys my child's content

### 牌组浏览与导入

8. As a parent, I want to see all decks of the synced collection as a tree with card counts, so that I can decide what to import
9. As a parent, I want to select a deck (sub-decks flattened into one Material) and import it, so that I control the granularity my child types — the deck hierarchy I built in Anki already encodes granularity
10. As a parent, I want to configure, per card type within a deck, which field is typed and which field (if any) shows as the Caption above the text, so that my child types poem bodies and English sentences instead of annotations and mnemonics
11. As a parent, I want sensible defaults pre-filled in the field configuration (longest plain-text field for typing; a title/translation field for Caption when present), so that obvious decks import without hand-picking
12. As a parent, I want the imported Material titled with the full deck path, so that I can always tell where it came from
13. As a parent, I want `<img>` and `[sound:]` tags stripped from card content, so that my child gets clean text (images/audio come later)
14. As a parent, I want cloze markers removed with the full text shown, so that my child types complete sentences
15. As a parent, I want ruby annotations (`<ruby>山<rt>shān</rt></ruby>`) extracted into per-character pinyin hints, so that Hint is accurate for polyphonic and rare characters that automatic annotation gets wrong
16. As a parent, I want long card texts split into segments at natural breakpoints (existing splitter), so that segments stay in the 20–40 char range my child can handle
17. As a parent, I want a deck's cards ordered by when they were added in Anki, so that content appears in teaching order
18. As a parent, I want quiz-style decks to import as plain text (no special interaction), so that I can simply choose not to import them if typing them is pointless

### 重新同步与更新

19. As a parent, I want re-syncs to refresh only the decks I have selected, so that unselected decks never affect the app
20. As a parent, I want new cards in a selected deck to appear as new segments after re-sync, so that fresh content arrives without any rebuild on my side
21. As a parent, I want my child's progress preserved across re-syncs for every card whose text did not change, so that weekly card additions don't wipe weeks of typing
22. As a parent, I want progress reset only for the specific cards whose text actually changed, so that corrections have a small blast radius
23. As a parent, I want cards deleted in Anki removed from the imported Material on re-sync, so that the Material matches the deck
24. As a parent, I want deselecting a deck to hide its Material while keeping progress, so that I can temporarily pull content away without destruction
25. As a parent, I want re-selecting a hidden deck to restore it with progress intact, so that a toggle never restarts my child from zero

### 孩子端体验

26. As a player, I want Anki Materials to appear in the same Material Library as other materials, so that I find and type them exactly the same way
27. As a player, I want to see the Caption (poem title·author, Chinese translation) above the text I am typing, so that I know what I am reading
28. As a player, I want typing Anki segments to earn XP and count toward my daily goal, so that this practice counts the same as everything else
29. As a player, I want pinyin hints to come from the card's own annotations when available, so that hints are correct for tricky characters
30. As a player, I want my progress in a long Anki Material (500+ segments) saved for next time, so that I can continue where I stopped

## Implementation Decisions

- **定位**：遵循 ADR 0003 —— 内容源模式，不评分不回写；`anki` Python 库锁定 2.1.58，与桌面版同代（AnkiWeb 不校验 schema，跨代客户端互剥字段，必须 lockstep 升级）
- **AnkiGateway（唯一新 seam）**：薄接口包装 anki 库（凭据登录并同步 collection、列出牌组及卡数、按牌组取 notes），经现有依赖注入 helpers 注入，API 层只依赖该接口；所有测试 fake 它，无测试触碰真实 AnkiWeb
- **新后端 router**（照 router-per-concern 布局）：触发同步、查询同步状态、列牌组、导入牌组（带字段配置）、勾选/取消勾选；全部纳入现有 admin 保护前缀
- **凭据**：进现有 AppConfig—— username + password 字段；GET 返回脱敏哨兵值，PUT 收到哨兵/空值时保留已存密码。注意已知的三处同步约束：后端 ConfigUpdate model、CONFIG_DEFAULTS、前端 AppConfig interface 必须同步修改
- **同步执行**：后台任务 + 可轮询的状态端点；collection 文件存到后端数据目录（路径注入，同 video dir 模式）；只同步 collection，不做 media sync（桌面端 4.4 万个 media 文件不进服务器）
- **导入生成**：deck id 为稳定身份；子树展平；卡片按 Anki 加卡顺序排列；标题 = 完整牌组路径；每种卡片类型配置 {打字字段, 可选 Caption 字段}，启发式预填默认值
- **内容转换（纯模块，仿 subtitle_parser）**：剥 HTML（img/sound/样式标签）、去 cloze 标记保留全文、提取 ruby 注音为逐字拼音映射；然后走现有 splitter 切成 Segment（20–40 字）；一张卡的 Caption 应用于其全部 Segment，拼音映射按 Segment 归属分发
- **同步 diff**（仅已勾选牌组，按 note 身份）：新增卡追加 Segment；内容指纹变化的卡替换其 Segment 并仅重置这部分进度；Anki 侧删除的卡移除对应 Segment；未变动卡的进度不动
- **XP 防重复计分**：同一卡片内容的完成只发一次 XP（进度记录以卡片内容身份去重），避免 diff 重置后重打刷 XP
- **隐藏语义**：取消勾选 → Material 置为不可见（保留 Progress），重新勾选恢复
- **前端**：管理页新增 Anki 区（凭据状态、同步按钮与状态、牌组树、导入配置流程、勾选管理）；孩子端 Segment 渲染支持可选 Caption 行，engine 的 Hint 优先使用 Segment 自带拼音
- **术语**：遵循 CONTEXT.md —— Anki Material / Anki Sync / Caption

## Testing Decisions

- 好测试只测外部行为，不测实现细节
- **HTTP API seam**（主 seam）：TestClient + fake AnkiGateway + tmp_path stores。Prior art：`test_video_api.py` 的 fixture 与断言风格。fake 返回内存中的牌组/笔记结构，字段里带上 ruby/cloze/img/sound 等 HTML 标记
- **纯转换模块单元测试**：Prior art：`test_subtitle_parser.py`、`test_splitter.py`。覆盖 ruby 提取、cloze 清洗、img/sound 剥离、长文切分、拼音映射按 Segment 分发
- **Diff 场景在 API seam 做集成测试**：新增/变更/删除/取消勾选再勾选四个场景 + 进度保留断言
- **凭据行为**：GET 脱敏、PUT 哨兵保留、密码错误时同步状态可见报错
- **前端组件测试**：管理区 Anki 组件、Segment Caption 渲染、Hint 拼音优先级。Prior art：`AdminPage.test.ts`、`TypingSegment.test.ts`、`engine-hint-skip.test.ts`
- 运维验证（非测试）：第一张票里实机验证 `anki==2.1.58` wheel 在目标部署机（py3.10 / glibc 2.35）安装成功

## Out of Scope

- 定时自动同步（MVP 仅手动按钮，定时为后续增强；同步失败通知机制一并后置）
- 图片导入（单词卡配图 → 解锁奖励位，二期）；音频播放与听写玩法（远期）
- 复习语义：评分、回写、到期感知（ADR 0003 明确不做）
- 选择题特殊交互（题面照打没意义，靠家长不导入规避）；cloze 挖空填空玩法（标记直接剥掉打全文）
- 多 AnkiWeb 账号 / 多 profile 支持（只接 Geo 账号）
- 桌面端 Anki 的任何改动

## Further Notes

- 孩子的卡库是桌面机上的 Geo profile（约 1.9 万卡、457 牌组）；后端必须配置 Geo 的 AnkiWeb 账号，不能用家长成人库（DarkSun profile）的账号
- 运维约束：桌面版 Anki 将来升级时，后端 anki lib 必须同代跟升（ADR 0003）
- AnkiWeb 约 6 个月不活跃会删 collection——正常使用天然规避
- 部署目标机 orangepi@192.168.31.25 已核验：aarch64 / Ubuntu 22.04 / py3.10 / glibc 2.35，满足 2.1.58 wheel；项目放 `~/github`（/mnt/sd 独立挂载，余 15G）
