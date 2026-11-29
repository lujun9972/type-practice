# 03: AnkiGateway + 手动同步 + 牌组列表

**What to build:** 新增 AnkiGateway 接口（凭据登录并同步 collection、列出牌组及卡数、按牌组取 notes 的数据契约），fake/real 双实现经现有依赖注入 helpers 注入。管理页新增 Anki 区：凭据状态、"立即同步"按钮、后台任务与可轮询状态、同步完成后展示牌组树带卡数。real 实现锁定 anki 2.1.58（ADR 0003：与桌面版同代 lockstep），并完成目标部署机 wheel 安装验证。所有测试走 fake gateway，不触碰真实 AnkiWeb。

**Blocked by:** 01（凭据配置与脱敏回显）

**Status:** ready-for-agent

- [ ] 管理页点击"立即同步"触发后台同步，页面保持响应，状态可轮询（同步中/成功/失败）
- [ ] 同步失败（密码错误、网络不可达）时，状态端点与管理页可见具体错误，已导入内容不受影响
- [ ] 同步成功后管理页展示牌组树，每个牌组带卡片数
- [ ] 未配置凭据时触发同步给出明确提示
- [ ] API 测试全部使用 fake gateway；重依赖 anki 库与网络被隔离在 gateway 之后
- [ ] real gateway 锁定 anki 2.1.58；在目标部署机（aarch64 / py3.10 / glibc 2.35）实机安装 wheel 验证通过，结果记录到本票 Comments
- [ ] 同步只拉 collection，不做 media sync

## Comments

### 2026-11-28 运维验证结果（agent 执行）

- 本机（py3.14）：临时 venv 安装 `anki==2.1.58` 成功，`anki.sync` import OK；真实 Rust sync 路径冒烟——dummy 凭据登录被 AnkiWeb 正确拒绝并转为 `AnkiGatewayError`
- 目标部署机 orangepi@192.168.31.25（aarch64 / Ubuntu 22.04 / py3.10 / glibc 2.35）：免密可达，远端临时 venv 安装 `anki==2.1.58` 成功、import 验证通过，验证后已清理
- 注意：dev 环境当前装有 anki 26.09.4（与锁定版本不同代），部署时须确保 venv 从 pyproject.lock 安装（2.1.58）；real gateway 懒 import，dev/测试无需 anki 库

### 2026-11-29 版本基准修正：2.1.58 → 26.09.4（真实同步被 AnkiWeb 拒绝）

**诊断（controller 实锤）**：AnkiWeb 已迁移到 sync23 端点新协议，要求请求携带 original size 元数据；2.1.58（2022-11 客户端）同步被服务器 400 拒绝：`HttpError { code: 400, context: "missing original size" }`。同账号 anki 26.09.4 客户端同步正常（实测 `new_endpoint: https://sync23.ankiweb.net/`）。用户桌面版为 26.x 同代，ADR 0003 lockstep 决策不变，版本基准修正为 26.09.4（"跟随桌面版当前版本"策略，见 ADR 0003 修订小节）。

**代码适配（real.py，26.09.4 与 2.1.58 实际签名差异）**：
- `sync_login(username, password, endpoint)`：endpoint 变为必传位置参数，显式传 None（运行时自动解析新端点）
- `sync_collection(auth, sync_media)`：sync_media 成为必选参数——显式传 False，正好把"只同步 collection 不做 media"落进类型签名
- `full_download` 已删除 → `full_upload_or_download(*, auth, server_usn, upload)`（keyword-only）；且必须先 `close_for_full_sync()`、完成后 `reopen(after_full_sync=True)`——对照 aqt 26.09.4 `full_download()` 的调用序列补齐。跳过 close/reopen 会报同样的 400 "missing original size"（已实测踩坑）
- `SyncOutput.required` 枚举（NO_CHANGES/NORMAL_SYNC/FULL_SYNC/FULL_DOWNLOAD/FULL_UPLOAD）不变
- 读取类 API（`decks.all_names_and_ids(include_filtered=False)`、`db.scalar/list`、`get_note`、`note.items()`、`note.mid`、`models.get`）逐一核对，全部兼容
- 版本守卫逻辑不变，期望值改为 26.09.4；测试的 drifted 值改用 2.1.58（它现在是漂移方）

**运维结果更新**：本机与目标机（orangepi，aarch64/py3.10）的 wheel 安装验证在 26.09.4 下重新通过（aarch64 有官方 wheel）；pyproject 已改 `anki==26.09.4`，真实同步验证 SYNC OK（详见后续记录）。

### 2026-11-29 真实同步验证结果（26.09.4）

- **SYNC OK**：首跑 29s（含 full download），457 个牌组，牌组树带卡数正确（子树计数），`get_notes` 返回 `noteId/modelName/fields/tags` 契约字段
- 第二次运行验证增量路径无异常（结果见追加记录）
- **关键踩坑**：full download 阶段除 close_for_full_sync/reopen 序列外，还必须把 `SyncOutput.new_endpoint`（sync23 端点）写回 `auth.endpoint` 再调 `full_upload_or_download`——否则请求仍打到旧端点，报 400 "missing original size"（与 2.1.58 被拒同源）。aqt 是把 new_endpoint 持久化到 profile，后台无 profile，需显式回写 auth
- 增量验证：第二次 `login_and_sync`（复用同一本地 collection）18s 正常完成，457 牌组，增量路径无异常
