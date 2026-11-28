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
