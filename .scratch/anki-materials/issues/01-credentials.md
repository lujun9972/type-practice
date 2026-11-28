# 01: 凭据配置与脱敏回显

**What to build:** 家长在管理页设置里配置 AnkiWeb 账号（用户名 + 密码）。配置读取时密码以脱敏哨兵值返回；提交哨兵值或空密码时保留已存密码，提交新明文则更新；修改其他配置字段不破坏密码。

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] 管理设置页可输入并保存 AnkiWeb 用户名与密码
- [ ] 读取配置时密码以脱敏哨兵值返回，明文不出现在任何 API 响应中
- [ ] 提交携带哨兵值或空密码时，已存密码保持不变；提交新明文则覆盖
- [ ] 修改其他配置字段并保存后，已存密码不丢失
- [ ] 后端 ConfigUpdate model、CONFIG_DEFAULTS、前端 AppConfig interface 三处同步新增字段（已有踩坑记录：遗漏 ConfigUpdate 会静默丢字段）
- [ ] API 测试覆盖脱敏返回与哨兵保留行为；前端组件测试覆盖表单交互
