# 02: 搜索素材 CRUD + 保存前实时预览

**What to build:** 搜索素材的后端 CRUD（创建/列表/停用/删除）+ 预览端点。Material 模型 `source: "anki-search"`，字段 `{query, title(默认=query), visible, drawCount(默认20), fieldConfig}`。

**Blocked by:** 01

**Status:** done — commit c9cf90c

- [ ] POST /api/anki/search-materials `{query, title?, drawCount?, fieldConfig}` → 求值校验（命中 0 拒绝 400）、落库；PUT（改 title/drawCount/fieldConfig/visible）、DELETE、GET 列表（孩子端默认过滤 hidden，AdminPage includeHidden 同现有模式）
- [ ] GET /api/anki/search-materials/preview?query= → `{matchCount, samples: [前3张 {modelName, fields名与清洗后文本}]}`（凭据未配置/未同步 → 409 明确提示）
- [ ] 字段配置启发式预填复用 AK-05 逻辑（抽预览样本算 suggestedTypingField/suggestedCaptionField）
- [ ] 同 query 重复创建 → 更新已有（复用 id，无进度可清——动态素材无进度）
- [ ] admin 保护前缀覆盖全部新端点；API 测试覆盖 CRUD + 预览 + 0 命中拒绝 + 401
