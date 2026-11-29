# 03: 动态求值打字端点 + 无进度 XP 发放

**What to build:** 孩子打开动态素材时的求值端点：`search_notes` → 随机抽 `drawCount` 张 → `convert_notes` → 返回临时 segments（不落库）；完成时的 awarding 端点：按 correctChars 发 XP + add_time，**不写任何 Progress 记录**。

**Blocked by:** 01, 02

**Status:** done — commit 344f45f

- [ ] GET /api/anki/search-materials/{id}/session → `{materialId, title, segments}`；segments 为临时求值结果（随机抽 N、命中不足 N 取全部、命中 0 → 200 + 空状态标记）；随机性可控（测试 seed 注入或统计断言：数量 = min(N, 命中) 且全部 ∈ 命中集）
- [ ] POST /api/anki/search-materials/{id}/award `{segmentResults: [{correctChars, timeMs}]}` → stats.add_xp + add_time；**不产生 progress 记录**（GET /api/progress/{id} 404）
- [ ] PUT /api/progress/{动态素材id} → 404/400 明确错误（防前端误用现有流程）
- [ ] XP 数值断言（correctChars 累加）、add_time 生效（计入 Daily Goal）
- [ ] API 集成测试：创建 → session（seed 固定）→ award → XP 增长 + 无 progress 记录；401 保护
