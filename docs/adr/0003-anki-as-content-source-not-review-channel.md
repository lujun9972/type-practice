# ADR 0003: Anki Integration Is a Content Source, Not a Review Channel

## Status

Accepted

## Context

The parent maintains the child's learning content (poems, English vocabulary, bilingual reading) as Anki decks in the desktop app (profile "Geo", synced to AnkiWeb). We want the typing app to use this content as Material. Two fundamentally different integration modes were considered:

- **Content source (chosen)**: decks are static material for copy-typing. No grading, no scheduling, no write-back.
- **Review channel**: typing the answer replaces Anki's recall step; results are graded and written back to AnkiWeb scheduling.

The review-channel mode was rejected because the app's Material model is linear consumption (Progress records "segments done"), which conflicts with per-card SRS scheduling; and because grading from typing performance would create a second, mutually unaware scheduler next to the kid's existing Anki usage. The parent's intent is passive familiarization while typing, not replacing Anki review.

## Decision

**Anki Material is a content source only.** Typing practice never writes back to Anki: no review grades, no due-date awareness, no SRS semantics. The backend pulls decks from AnkiWeb via the `anki` Python library on manual trigger (scheduled sync planned later), and the parent imports selected decks as Material through the admin page.

The `anki` library is pinned to **2.1.58**, the same generation as the desktop app. AnkiWeb stores objects without schema validation, so clients of different generations silently strip each other's newer fields on bidirectional sync — the backend lib must upgrade in lockstep with the desktop app.

## Consequences

### Positive
- Model alignment: the linear Material / Progress / Unlock flow stays intact; no scheduling state leaks into the app.
- Independence: Anki's own review flow (desktop or AnkiDroid) is unaffected by typing practice, and vice versa.

### Negative
- Memory benefit from typing is passive exposure (copy-typing), not active recall.
- **Lockstep constraint**: upgrading the desktop Anki requires upgrading the backend `anki` lib to the same generation (and vice versa) — invisible in the code, easy to violate during routine desktop updates.
- AnkiWeb's old-client protocol support is best-effort with no SLA. Upstream stated (2024-12) there are no plans to block older clients, but this may change; watch official changelogs.

## 版本基准修正（2026-11）

Lockstep 决策本身不变，版本基准由 2.1.58 修正为 **26.09.4**。原因：2.1.58 是 2022-11 发布的旧代客户端，而 AnkiWeb 已迁移到 sync23 端点的新同步协议，要求请求携带新的元数据字段（original size）。实测：2.1.58 客户端同步被服务器以 400 `HttpError { code: 400, context: "missing original size" }` 拒绝；同一账号用 26.09.4 客户端（`new_endpoint: https://sync23.ankiweb.net/`）同步正常。"AnkiWeb 不校验 schema" 仍成立，但 sync 协议本身有代际门槛——旧客户端在握手层就被拒，到不了字段剥离那一步。基准策略从"锁死单一版本"修正为"跟随桌面版当前版本"（2026-11 实测 26.09.4 可同步），桌面版升级时后端 `anki` lib 随之升级，lockstep 守卫（版本不符 fail fast）不变。
