<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from "vue";
import { getConfig } from "@/api/progress";
import {
  triggerAnkiSync,
  getAnkiSyncStatus,
  getAnkiDecks,
  getImportPreview,
  importDeck,
  resyncAnki,
  selectAnkiDeck,
  type AnkiSyncStatus,
  type AnkiDeck,
  type AnkiImportPreviewModel,
} from "@/api/anki";
import { clearToken } from "@/api/auth";
import { MASKED_PASSWORD, type AnkiFieldConfigItem, type Material } from "@/api/types";

// Materials list (incl. hidden) from AdminPage — used to render each
// imported deck's visibility checkbox (AK-07).
const props = withDefaults(
  defineProps<{ materials?: Material[] }>(),
  { materials: () => [] },
);

const emit = defineEmits<{
  error: [msg: string];
  imported: [];
  /** Material list changed (resync applied / visibility toggled). */
  changed: [];
}>();

// ── Credential status ──
const credentialsSet = ref(false);
const credentialsUsername = ref("");
const credentialsLoaded = ref(false);

onMounted(async () => {
  try {
    const config = await getConfig();
    credentialsUsername.value = config.anki.username;
    credentialsSet.value = Boolean(config.anki.username) && Boolean(config.anki.password);
    credentialsLoaded.value = true;
  } catch (e) {
    emit("error", "读取凭据配置失败：" + handleAuthError(e));
  }
});

// ── Sync state & polling ──
const syncState = ref<AnkiSyncStatus["state"]>("idle");
const syncError = ref<string | null>(null);
const decks = ref<AnkiDeck[] | null>(null);
const starting = ref(false);
let pollTimer: number | null = null;

const stateLabel = computed(() => {
  switch (syncState.value) {
    case "syncing": return "同步中...";
    case "success": return "同步成功";
    case "error": return "同步失败";
    default: return "";
  }
});

function stopPolling() {
  if (pollTimer !== null) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
}

function startPolling() {
  stopPolling();
  pollTimer = window.setInterval(async () => {
    try {
      const status = await getAnkiSyncStatus();
      if (status.state !== "syncing") {
        stopPolling();
        syncState.value = status.state;
        syncError.value = status.error;
        if (status.state === "success") {
          await loadDecks();
        }
      }
    } catch (e) {
      stopPolling();
      syncState.value = "error";
      syncError.value = handleAuthError(e);
    }
  }, 1000);
}

onUnmounted(stopPolling);

async function onSync() {
  starting.value = true;
  try {
    await triggerAnkiSync();
    syncState.value = "syncing";
    syncError.value = null;
    decks.value = null;
    startPolling();
  } catch (e) {
    emit("error", "触发同步失败：" + handleAuthError(e));
  } finally {
    starting.value = false;
  }
}

async function loadDecks() {
  try {
    decks.value = await getAnkiDecks();
  } catch (e) {
    emit("error", "加载牌组失败：" + handleAuthError(e));
  }
}

// Same known-pitfall handling as AdminPage/SettingsPage: a stale token
// must reset auth state so the user is prompted to log in again.
function handleAuthError(e: unknown): string {
  const msg = e instanceof Error ? e.message : String(e);
  if (msg.includes("Invalid token") || msg.includes("Not authenticated")) {
    clearToken();
  }
  return msg;
}

// ── Deck tree rendering ("A::B" → indented) ──
interface DeckRow {
  name: string;
  leaf: string;
  depth: number;
  cardCount: number;
}

const deckRows = computed<DeckRow[]>(() => {
  return (decks.value ?? []).map((d) => {
    const parts = d.name.split("::");
    return {
      name: d.name,
      leaf: parts[parts.length - 1],
      depth: parts.length - 1,
      cardCount: d.cardCount,
    };
  });
});

// ── Deck visibility (AK-07) ──
const selecting = ref(false);

function deckMaterial(deckName: string): Material | undefined {
  return props.materials.find(
    (m) => m.source === "anki" && m.title === deckName,
  );
}

async function onSelectToggle(deckName: string, event: Event) {
  const input = event.target as HTMLInputElement;
  const checked = input.checked;
  selecting.value = true;
  try {
    await selectAnkiDeck(deckName, checked);
    emit("changed");
  } catch (e) {
    input.checked = !checked; // revert the checkbox on failure
    emit("error", "更新素材可见性失败：" + handleAuthError(e));
  } finally {
    selecting.value = false;
  }
}

// ── Resync (AK-06) ──
const resyncing = ref(false);
const resyncSummary = ref<string | null>(null);
const resyncError = ref<string | null>(null);

async function onResync() {
  resyncing.value = true;
  resyncSummary.value = null;
  resyncError.value = null;
  try {
    const s = await resyncAnki();
    const parts: string[] = [];
    if (s.added > 0) parts.push(`新增 ${s.added}`);
    if (s.changed > 0) parts.push(`更新 ${s.changed}`);
    if (s.removed > 0) parts.push(`删除 ${s.removed}`);
    resyncSummary.value =
      (parts.length > 0 ? parts.join(" · ") : "内容无变化") +
      (s.skipped.length > 0
        ? `（牌组已在 Anki 侧删除，已跳过：${s.skipped.join("、")}）`
        : "");
    emit("changed");
  } catch (e) {
    resyncError.value = handleAuthError(e);
  } finally {
    resyncing.value = false;
  }
}

// ── Import flow (independent of the sync flow) ──
interface ImportFormRow {
  modelName: string;
  fieldNames: string[];
  typingField: string;
  captionField: string; // "" = no caption
}

const importDeckName = ref<string | null>(null);
const importRows = ref<ImportFormRow[]>([]);
const importLoading = ref(false);
const importing = ref(false);
const importError = ref<string | null>(null);
const importSuccess = ref<string | null>(null);

async function onOpenImport(deckName: string) {
  importDeckName.value = null;
  importRows.value = [];
  importError.value = null;
  importSuccess.value = null;
  importLoading.value = true;
  try {
    const preview = await getImportPreview(deckName);
    importRows.value = preview.models.map((m: AnkiImportPreviewModel) => ({
      modelName: m.modelName,
      fieldNames: m.fieldNames,
      typingField: m.suggestedTypingField ?? m.fieldNames[0] ?? "",
      captionField: m.suggestedCaptionField ?? "",
    }));
    importDeckName.value = deckName;
  } catch (e) {
    emit("error", "加载导入配置失败：" + handleAuthError(e));
  } finally {
    importLoading.value = false;
  }
}

function onCloseImport() {
  importDeckName.value = null;
  importRows.value = [];
  importError.value = null;
  importSuccess.value = null;
}

async function onSubmitImport() {
  if (!importDeckName.value) return;
  const fieldConfig: Record<string, AnkiFieldConfigItem> = {};
  for (const row of importRows.value) {
    fieldConfig[row.modelName] = {
      typingField: row.typingField,
      captionField: row.captionField === "" ? null : row.captionField,
    };
  }
  importing.value = true;
  importError.value = null;
  importSuccess.value = null;
  try {
    const material = await importDeck(importDeckName.value, fieldConfig);
    importSuccess.value = `已导入「${material.title}」（${material.segments.length} 段）`;
    importDeckName.value = null;
    importRows.value = [];
    emit("imported");
  } catch (e) {
    importError.value = handleAuthError(e);
  } finally {
    importing.value = false;
  }
}

</script>

<template>
  <div class="anki-panel" data-testid="anki-panel">
    <h2>Anki 同步</h2>

    <div class="anki-credentials" data-testid="anki-credentials">
      <template v-if="credentialsLoaded">
        <span v-if="credentialsSet" class="credential-ok">
          凭据已配置（{{ credentialsUsername }}）
        </span>
        <span v-else class="credential-missing">
          未配置 AnkiWeb 凭据，请先在设置页填写用户名和密码
        </span>
      </template>
      <span v-else>凭据状态加载中...</span>
    </div>

    <button
      class="btn-anki-sync"
      data-testid="anki-sync-btn"
      :disabled="starting || syncState === 'syncing'"
      @click="onSync"
    >
      {{ syncState === "syncing" ? "同步中..." : "立即同步" }}
    </button>

    <div v-if="stateLabel" class="anki-sync-state" :data-testid="`anki-state-${syncState}`">
      {{ stateLabel }}
      <span v-if="syncError" class="anki-sync-error" data-testid="anki-sync-error">{{ syncError }}</span>
    </div>

    <button
      v-if="deckRows.length > 0"
      class="btn-anki-resync"
      data-testid="anki-resync-btn"
      :disabled="resyncing"
      @click="onResync"
    >
      {{ resyncing ? "应用中..." : "应用同步更新" }}
    </button>

    <div v-if="resyncSummary" class="anki-resync-summary" data-testid="anki-resync-summary">
      {{ resyncSummary }}
    </div>

    <div v-if="resyncError" class="anki-resync-error" data-testid="anki-resync-error">
      {{ resyncError }}
    </div>

    <div v-if="deckRows.length > 0" class="anki-deck-tree" data-testid="anki-deck-tree">
      <div
        v-for="row in deckRows"
        :key="row.name"
        class="anki-deck-row"
        :style="{ paddingLeft: row.depth * 1.5 + 'rem' }"
      >
        <span class="anki-deck-name">{{ row.leaf }}</span>
        <span class="anki-deck-count">{{ row.cardCount }}</span>
        <input
          v-if="deckMaterial(row.name)"
          type="checkbox"
          class="anki-deck-check"
          :data-testid="`anki-select-${row.name}`"
          :checked="deckMaterial(row.name)?.visible !== false"
          :disabled="selecting"
          @change="onSelectToggle(row.name, $event)"
        />
        <button
          class="anki-import-btn"
          :data-testid="`anki-import-${row.name}`"
          :disabled="importLoading || importing"
          @click="onOpenImport(row.name)"
        >导入</button>
      </div>
    </div>

    <div v-if="importSuccess" class="anki-import-success" data-testid="anki-import-success">
      {{ importSuccess }}
    </div>

    <div v-if="importError" class="anki-import-error" data-testid="anki-import-error">
      {{ importError }}
    </div>

    <div v-if="importLoading" class="anki-import-loading" data-testid="anki-import-loading">
      加载字段配置中...
    </div>

    <div v-if="importDeckName" class="anki-import-form" data-testid="anki-import-form">
      <h3>导入牌组「{{ importDeckName }}」</h3>
      <p class="anki-import-hint">为每种卡片类型选择打字字段；Caption 字段可选，作为打字时显示的提示文本。</p>
      <div v-for="row in importRows" :key="row.modelName" class="anki-import-model-row" :data-testid="`anki-model-${row.modelName}`">
        <span class="anki-model-name">{{ row.modelName }}</span>
        <label class="anki-field-label">
          打字字段
          <select v-model="row.typingField" :data-testid="`anki-typing-${row.modelName}`">
            <option v-for="name in row.fieldNames" :key="name" :value="name">{{ name }}</option>
          </select>
        </label>
        <label class="anki-field-label">
          Caption 字段
          <select v-model="row.captionField" :data-testid="`anki-caption-${row.modelName}`">
            <option value="">无</option>
            <option v-for="name in row.fieldNames" :key="name" :value="name">{{ name }}</option>
          </select>
        </label>
      </div>
      <div class="anki-import-actions">
        <button
          class="anki-import-submit"
          data-testid="anki-import-submit"
          :disabled="importing || importRows.some((r) => !r.typingField)"
          @click="onSubmitImport"
        >
          {{ importing ? "导入中..." : "开始导入" }}
        </button>
        <button class="anki-import-cancel" data-testid="anki-import-cancel" :disabled="importing" @click="onCloseImport">
          取消
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.anki-panel {
  margin: 1rem 0;
}

.anki-credentials {
  margin-bottom: 0.5rem;
}

.credential-missing {
  color: #f87171;
}

.anki-sync-state {
  margin-top: 0.5rem;
}

.anki-sync-error {
  color: #f87171;
  margin-left: 0.5rem;
}

.anki-deck-tree {
  margin-top: 0.75rem;
}

.anki-deck-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  max-width: 32rem;
  padding: 0.15rem 0;
  gap: 0.5rem;
}

.anki-deck-count {
  color: #93c5fd;
}

.anki-deck-check {
  width: 1rem;
  height: 1rem;
  cursor: pointer;
}

.btn-anki-resync {
  margin-top: 0.5rem;
  padding: 0.4rem 1rem;
  background: #1e3a5f;
  border: 1px solid #3b82f6;
  border-radius: 6px;
  color: #93c5fd;
  cursor: pointer;
}

.btn-anki-resync:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.anki-resync-summary {
  margin-top: 0.5rem;
  padding: 0.5rem 0.75rem;
  background: #14532d;
  border-radius: 6px;
  color: #86efac;
}

.anki-resync-error {
  margin-top: 0.5rem;
  padding: 0.5rem 0.75rem;
  background: #7f1d1d;
  border-radius: 6px;
  color: #fca5a5;
}

.anki-import-btn {
  margin-left: 0.5rem;
  padding: 0.1rem 0.5rem;
  background: #1e3a5f;
  border: 1px solid #3b82f6;
  border-radius: 4px;
  color: #93c5fd;
  cursor: pointer;
  font-size: 0.8rem;
}

.anki-import-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.anki-import-success {
  margin-top: 0.5rem;
  padding: 0.5rem 0.75rem;
  background: #14532d;
  border-radius: 6px;
  color: #86efac;
}

.anki-import-error {
  margin-top: 0.5rem;
  padding: 0.5rem 0.75rem;
  background: #7f1d1d;
  border-radius: 6px;
  color: #fca5a5;
}

.anki-import-loading {
  margin-top: 0.5rem;
  color: #888;
}

.anki-import-form {
  margin-top: 0.75rem;
  padding: 1rem;
  background: #1e293b;
  border: 1px solid #3b82f6;
  border-radius: 8px;
  max-width: 36rem;
}

.anki-import-form h3 {
  margin: 0 0 0.5rem;
}

.anki-import-hint {
  font-size: 0.85rem;
  color: #888;
  margin: 0 0 0.75rem;
}

.anki-import-model-row {
  display: flex;
  align-items: center;
  gap: 1rem;
  flex-wrap: wrap;
  padding: 0.5rem 0;
  border-bottom: 1px solid #333;
}

.anki-model-name {
  min-width: 8rem;
  color: #ddd;
}

.anki-field-label {
  display: flex;
  align-items: center;
  gap: 0.4rem;
  font-size: 0.85rem;
  color: #aaa;
}

.anki-field-label select {
  padding: 0.25rem 0.5rem;
  background: #2a2a4a;
  border: 1px solid #444;
  border-radius: 4px;
  color: #eee;
}

.anki-import-actions {
  margin-top: 0.75rem;
  display: flex;
  gap: 0.5rem;
}

.anki-import-submit {
  padding: 0.4rem 1rem;
  background: #14532d;
  border: 1px solid #22c55e;
  border-radius: 6px;
  color: #86efac;
  cursor: pointer;
}

.anki-import-submit:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.anki-import-cancel {
  padding: 0.4rem 1rem;
  background: #444;
  border: 1px solid #666;
  border-radius: 6px;
  color: #ccc;
  cursor: pointer;
}
</style>
