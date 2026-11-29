# Type Practice

一款面向小学生的打字练习游戏。用户通过逐段解锁的方式打字阅读由 LLM 生成或从网页抓取的感兴趣内容，核心动机是「打完才能看到更多」。

## Language

**Segment**:
一段待打的文字，以句号、逗号等自然断点切分，约 20-40 字。是打字练习和内容解锁的最小单位。
_Avoid_: 行、段落、句子

**Material**:
一篇完整的打字练习素材，由多个 Segment 和可选的图片组成。来源包括素材库、URL 抓取、LLM 生成、视频字幕和 Anki 牌组。
_Avoid_: 文章、内容、题目

**Video Material**:
一种特殊的 Material，由视频文件和字幕文件组成。字幕解析为带时间戳的 Segment，用户打字驱动视频逐句播放。在 Material Library 中与文本 Material 混合展示，共享同一套 Progress、XP 和导入导出机制。
_Avoid_: 视频素材、视频模式

**Anki Material**:
一种 Material 来源：家长在管理页保存一条 Anki 搜索串创建（标题默认为搜索串、可修改）。打字时后端对服务器上的 collection 副本**实时求值**该搜索串，从命中结果**随机抽取 N 张**（家长可配，默认 20）作为本次练习的 Segment。**无进度语义**：每次打开都是一次新练习，无「继续上次」；XP 每次照常发放。打字文本与 Caption 按卡片类型从卡字段显式配置（启发式预填）；图片与音频剥离，卡片自带注音保留、供 Hint 优先使用。
_Avoid_: 导入素材、卡组素材、题库快照

**Caption（题注）**:
显示在待打文本上方的可选上下文，来自同一卡片中配置的另一字段（如唐诗的"标题·作者"、英文句的中译）。仅作展示，不构成需要回答的问题。与 Hint 无关：Hint 是打字过程中的拼音/字母辅助。
_Avoid_: 提示面、题面、Front、提示文本

**Anki 同步 (Anki Sync)**:
后端从 AnkiWeb 拉取孩子的 Anki 卡库、刷新服务器上常驻 collection 副本的过程。手动按钮触发；孩子打开 Anki Material 时若副本过期则后台自动增量同步（stale-while-revalidate，打字不阻塞、不等待）。
_Avoid_: 导入（指管理页上传文件）、复习

**Material Library**:
预置的 Material 集合，通过管理页面添加和维护。支持查看详情、编辑、URL 抓取和 AI 生成。
_Avoid_: 题库、素材库（作为技术术语时）

**Unlock**:
用户打完当前 Segment 后，下一个 Segment（或图片）变为可见状态。图片作为解锁奖励出现。在 Video Material 中，Unlock 同时触发视频播放当前字幕对应的片段。
_Avoid_: 显示、展开

**Hint**:
显示当前待打字的拼音（中文）或字母提示，帮助用户完成输入。不限制使用次数。
_Avoid_: 提示词、帮助

**Skip**:
跳过当前 Segment，标记为未完成。每篇 Material 有使用次数限制（默认 3 次）。
_Avoid_: 跳跃、忽略

**Correction Mode**:
打字判定模式——打错的字符标红，用户可退格修正，以退格后的最终结果判定对错。
_Avoid_: 纠错模式、严格模式、宽松模式

**Continuous Playback**:
Video Material 的视频播放策略——Segment 之间不 seek，始终从当前位置连续播放到下一个 Segment 的 endTimeMs 后暂停。打字与视频并行进行，用户比视频快时等待视频播到终点。恢复 Progress 时例外，允许 seek。

**Progress**:
用户在某篇 Material 上的打字进度，记录到哪个 Segment 为止，以及每个已完成 Segment 的准确率和用时。存储在后端（单用户模式）。
_Avoid_: 存档、记录

**Daily Goal (今日目标)**:
用户每天设定的练习目标。有两种度量方式互斥选择：XP 目标（累积经验值）或时间目标（累积练习分钟数）。同一天只能有一种，但可中途切换并保留已有累积。完成当日目标即计入连击。
_Avoid_: 每日任务、打卡

**XP Goal**:
以累积 XP 衡量的 Daily Goal。预设三档：轻松 80 XP / 正常 150 XP / 挑战 300 XP。
_Avoid_: 经验目标

**Time Goal**:
以累积练习时间衡量的 Daily Goal。预设三档：轻松 5 分钟 / 正常 10 分钟 / 挑战 20 分钟。时间来自已完成 Segment 的 timeMs 加总，内部存秒、显示分钟。支持自定义 5–60 分钟（步进 1）。
_Avoid_: 时长目标、时间任务

## Relationships

- 一篇 **Material** 由多个 **Segment** 和可选的图片组成，按顺序排列
- 每个 **Segment** 必须被 **Unlock**（打完）后才能看到下一个
- 图片在用户打完其前方 **Segment** 后 **Unlock**
- 用户可以随时使用 **Hint**（无限制）或 **Skip**（有限制）来应对困难
- 用户每天设定一个 **Daily Goal**，在 **XP Goal** 和 **Time Goal** 之间互斥选择，可中途切换并保留已有累积
- **Material** 有三个来源：**Material Library**、URL 抓取、LLM 话题生成
- URL 抓取和 AI 生成可在管理页预览、编辑标题/标签后保存到 Material Library
- LLM 生成时用户可指定字数范围（最少-最多），也可选"自动"让 LLM 自行决定
- 用户再次打开某篇 Material 时，提示"继续打"或"重新开始"
- 继续 Progress 时，已打 Segment 显示成绩（只读），从断点开始打
- 重新开始清空该 Material 的所有旧 Progress
- Material 内容被编辑（导致重新分段）时，关联 Progress 自动清空
- 用户在练习页和管理页均可通过**搜索标题/标签名**和**多标签 AND 过滤**缩小素材范围，搜索与标签过滤取交集
- 标签栏默认显示素材数量最多的前 8 个标签，超过可展开全部；返回素材列表后过滤状态保留

### Video Material 关系

- **Video Material** 在管理页通过上传视频文件 + 字幕文件（SRT/VTT）创建
- 字幕文件由后端解析为带时间戳的 **Segment**，并自动清洗格式标签
- 用户打完一个 **Segment** 后，视频从当前位置**连续播放**到下一个 Segment 的 endTimeMs，然后暂停等待用户打字
- 进入 Video Material 打字时，视频从 0 秒播放到第一条字幕的 startTimeMs，然后暂停
- **Continuous Playback**：视频在 Segment 之间不做 seek（不跳跃），始终从当前位置连续播放；**恢复 Progress 时例外**，允许 seek 到断点位置
- 视频 Material 与文本 Material 共享同一套 **Progress**、**XP**、**Hint**、**Skip** 机制
- 删除 Video Material 时同时删除磁盘上的视频文件
- 导出时只导出字幕元数据，不包含视频文件；导入时需重新上传视频

### Anki Material 关系

- 家长保存一条 **Anki 搜索串**（Anki 搜索语法，如 `deck:KET is:new`）创建 **Anki Material**，保存前实时预览命中数；每种卡片类型可配置打字字段与可选 **Caption** 字段（启发式预填）
- 打字时**实时求值**：随机抽 N 张（家长可配）作为本次练习；无进度、无继续提示，打完即弃
- 同一卡片内容重复打**照常发 XP**（练习生成器语义）；`is:new`/`is:due` 类集合打完即缩是特性——每日任务靠动态串，长期词库用 `deck:` 全集串
- **Anki Material** 与其他来源 Material 在素材库混排（带动态徽标）；可停用隐藏
- 打字练习**不产生评分回写**：Anki 的复习调度与本产品无关，Anki 仅作为卡片编辑器与内容源

## Example dialogue

> **Dev:** "用户输入了一个 Minecraft 的 URL，抓取下来的内容有 5000 字和 20 张图片，怎么变成 Segment？"
> **Domain expert:** "后端解析内容，按自然断点切分成 Segment，图片保留在相邻 Segment 之间。用户逐段 Unlock，图片作为奖励出现。"

> **Dev:** "用户打 Segment 时遇到不会读的字，一直卡着怎么办？"
> **Domain expert:** "可以点 Hint 看拼音，不限次数。也可以 Skip 跳过这段，但每篇 Material 只能跳过 3 次。"

> **Dev:** "用户打到第 3 段关了浏览器，下次打开同一篇 Material 怎么办？"
> **Domain expert:** "提示是继续还是重新开始。继续的话，前 2 段显示只读成绩，从第 3 段开始打。重新开始则清空旧 Progress。"

## Configuration

以下参数可在设置中配置：
- **标点模式**：是否需要在打字时输入标点符号（默认：跳过标点）
- **Skip 次数限制**：每篇 Material 允许跳过的次数（默认：3 次）
- **语言**：中文 / 英文（由用户在选素材时决定）

## Flagged ambiguities

- "打字" 同时指中文输入和英文输入——已明确：两者都支持，中文仅比对最终输出汉字，不关心输入法按键序列。
- "一行" 指视觉行还是内容段——已明确：不使用视觉行，使用 **Segment**（自然断点切分）。
- Video Material 与文本 Material 是否是不同概念——已明确：是同一概念的不同来源，统一在 Material 模型下。
- XP Goal 与 Time Goal 能否同一天并存——已明确：互斥，同一天只激活一种，但可切换并保留累积。
- 练习时间怎么算——已明确：已完成 Segment 的 timeMs 累加，非墙钟时间。
- "Anki 打字是否算复习"——已明确：不算。Anki Material 仅是照打素材，无评分、无回写、无到期概念。
- "卡片上方那行上下文叫什么"——已明确：**Caption**，与打字辅助 Hint 是两个概念。
- "Anki 内容是否需要导入生成素材"——已明确（2026-11-29）：**不导入**。改为保存搜索串、打字时对服务器副本实时求值随机抽取，无进度、XP 照发；原牌组导入模式废弃（决策记录见 ADR 0004）。
- "动态素材打一半关掉再打开怎么办"——已明确：从头来（重新求值重新抽取），无「继续上次」；这对 `is:new` 类每日集合是自然语义，大集合靠随机抽取保证每次都是新练习。
