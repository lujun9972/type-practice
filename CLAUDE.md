## 实施 gate

大 feature 实施前，先对 PRD 的核心架构假设做一轮 grill（`~/.claude/skills/grilling`）——本仓库已发生过 PRD 假设错误导致 AK-05~07 大半废弃的返工（ADR 0004）。统一验证入口：`./check.sh`（pytest + vitest + vue-tsc 三合一），完成标准 = check.sh 全绿。

## Agent skills

### Issue tracker

Issues live as local markdown files under `.scratch/`. See `docs/agents/issue-tracker.md`.

### Triage labels

Default vocabulary: needs-triage, needs-info, ready-for-agent, ready-for-human, wontfix. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context layout: CONTEXT.md + docs/adr/ at repo root. See `docs/agents/domain.md`.

## Architecture notes

### Frontend ↔ Backend 配置同步

- `backend/app/materials.py` 的 `ConfigUpdate` Pydantic model 和 `backend/app/deps.py` 的 `CONFIG_DEFAULTS` 必须与前端 `AppConfig` 接口保持一致
- 新增配置字段时三处都要改：`ConfigUpdate` model、`CONFIG_DEFAULTS`、前端 `AppConfig` interface
- 遗漏 `ConfigUpdate` 会导致 Pydantic 静默丢弃字段，前端配置丢失但不报错

### 认证 (Auth)

- Token 存储在服务端内存 (`_valid_tokens` set)，重启后清空——**凡建议重启服务（dev.sh stop/start），先提示用户浏览器需重新登录**（已踩坑：重启验证后孩子端全部 401）
- 前端用 `sessionStorage` 存 token，标签页关闭即失效
- **所有调用受保护端点的 API 函数都必须带 `...authHeader()`**（`PUT /api/config` 是已踩过的坑）
- **`PUT /api/config` 是合并语义（stored config 为底）**——整体 `model_dump()` 覆盖会丢 `adminPasswordHash/adminPasswordSalt`，管理员保存配置即被锁死（已踩坑）
- 前端收到 "Invalid token" 错误时必须清除 token 并重置认证状态，引导用户重新登录
- 受保护端点列表：`_PROTECTED_PREFIXES` 元组，新增写端点时记得同步；**重构它之前先看 `auth.py` 的 `_CHILD_EXEMPT`**——孩子端 session/award/sync-status 靠它豁免（宽前缀 `("GET","/api/anki")` 会重新拦住孩子端）

### Anki 集成

- anki 锁定基准 = **桌面版同代（当前 `anki==26.09.4`，ADR 0003）**；AnkiWeb sync23 协议拒绝旧客户端（400 "missing original size"）
- full sync 前必须把 `SyncOutput.new_endpoint` 回写 `auth.endpoint`，否则同样 400
- 改依赖：先改 `backend/pyproject.toml`，再重装 `backend/.venv`（`dev.sh` 优先用 venv 的 uvicorn）——系统 python 里的包不算数
- AdminPage 素材列表 = **MaterialBrowser 组件**（搜索/过滤/card-actions slot 全在组件内部）——页面级 grep 不到过滤状态不代表未实现
- collection 副本常驻 `backend/data/anki/`（重启存活）：`RealAnkiGateway` 在 `_col` 为 None 且副本文件存在时**惰性重开**供只读——`exists()` 前置检查不可删（anki 26.09.4 的 `Collection(path)` 对缺失路径会静默创建空库）
- 动态素材 session 端点的放行条件是 `_require_readable_collection()` **复合条件**（副本 mtime OR 进程内 sync flag），不是 `_require_synced()`——家长侧 CRUD 保持 409 语义，勿统一
- 涉及进程生命周期/持久化状态的改动（重启恢复、缓存重开），必须有跨重启边界的测试——fake 注入「已初始化」实例会把重启路径对整个测试套件隐藏（已踩坑：306 测试全绿但重启即 409）

### IME 输入处理 (TypingSegment)

- `onKeydown` 中必须检查 `composing` 状态，IME 组合期间的按键（含退格）应交给 IME 处理
- `compositionstart` → 中间 `input` 事件忽略 → `compositionend` 处理提交的文字
- 拼音模式下 `compositionend` 直接清空输入，不处理 IME 结果

### PinyinEngine 设计要点

- 标点/符号：`matchPinyin === ""`，status 为 `"correct"`（绿色），不需要用户输入
- **判断是否需要用户输入用 `matchPinyin !== ""`，不要用 status**（status 会被 input 改变，matchPinyin 不会）
- `_currentTarget()` 和 `_advanceToNext()` 用 `matchPinyin` 过滤，跳过标点
- 退格(backspace)支持跨字回退：当前字 `typedCount === 0` 时回退到上一个已完成的字
- 汉字：`matchPinyin` 为无声调拼音（如 `"ni"`），`pinyin` 为带声调拼音（如 `"nǐ"`，仅显示用）

### 游戏化数据流 (XP)

- Segment 结果 contract 由 `backend/app/payout.py`（`SegmentResultModel` + `award()`）和 `frontend/src/api/types.ts` 的 `SegmentResult` 拥有——形状与发放规则单点定义，两端点（PUT progress / anki award）共用
- XP 按 **新增** segment 的 `correctChars` 发放：PUT progress 传旧 index 集合去重，anki award 全量（无进度基线）；缺 payout 字段（index/correctChars/timeMs）→ **422**，不再静默按 0 计（历史坑已结构性修复）
- 每段完成后通过 `xpPopup` 显示 "+N XP" 浮动提示（1.5s 自动消失），全部完成时在完成界面汇总

### 开发服务器管理

- **必须通过 `./dev.sh start/stop/status` 管理服务器，禁止直接运行 `npm run dev` 或 `uvicorn`**
- `dev.sh` 通过 PID 文件 (`run/dev.pid`) 追踪进程，直接启动的进程不受管理
- 直接启动的进程会占用端口，导致 `dev.sh start` 启动失败或行为异常
- 如果怀疑有残留进程，先 `./dev.sh stop`，再 `ss -tlnp | grep -E '8000|5173'` 检查，手动 `kill -9` 残留进程

### 前后端事件字段同步

- `segment-complete` 的 payload 类型是 `types.ts.SegmentResult`——emit 声明、`onSegmentComplete` 参数、award 调用全部引用它，**不要手写内联形状**（历史坑：五份手写副本各自漂移，TS 结构化类型不报错）
- 指标推导在 `TypingSegment.getResult()/getProgress()` 内部（引擎对象已撤离 expose），TypingSession 只做跨段聚合
- 后端经 `payout.py` 的 Pydantic 校验读取，缺 required 字段直接 422——不再有静默默认值
