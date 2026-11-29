<script setup lang="ts">
import { ref, computed, watch, onMounted, onUnmounted } from "vue";
import { getConfig } from "@/api/progress";
import {
  triggerAnkiSync,
  getAnkiSyncStatus,
  getAnkiDecks,
  getAnkiSearchPreview,
  saveAnkiSearchMaterial,
  updateAnkiSearchMaterial,
  deleteAnkiSearchMaterial,
  type AnkiSyncStatus,
  type AnkiDeck,
  type AnkiSearchMaterial,
  type AnkiSearchPreview,
} from "@/api/anki";
import { clearToken } from "@/api/auth";
import { type AnkiFieldConfigItem, type Material } from "@/api/types";

// Materials list (incl. hidden) from AdminPage — filtered down to the
// saved search materials rendered in the management list below.
const props = withDefaults(
  defineProps<{ materials?: Material[] }>(),
  { materials: () => [] },
);

const emit = defineEmits<{
  error: [msg: string];
  /** Material list changed (saved / toggled / deleted) → parent refresh. */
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

// ── Sync state & polling (kept from the deck era) ──
const syncState = ref<AnkiSyncStatus["state"]>("idle");
const syncError = ref<string | null>(null);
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
          invalidateDeckCache();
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
    invalidateDeckCache();
    startPolling();
  } catch (e) {
    emit("error", "触发同步失败：" + handleAuthError(e));
  } finally {
    starting.value = false;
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

// ── Query templates: deck selector lazy-loads on first focus ──
const decks = ref<AnkiDeck[] | null>(null);
const decksLoading = ref(false);
const decksFailed = ref(false);
const selectedDeck = ref("");

function invalidateDeckCache() {
  decks.value = null;
  decksFailed.value = false;
}

async function loadDecksForTemplate() {
  if (decks.value !== null || decksLoading.value) return;
  decksLoading.value = true;
  try {
    decks.value = await getAnkiDecks();
    decksFailed.value = false;
  } catch {
    // Typical cause: collection not synced yet. The input stays usable.
    decks.value = [];
    decksFailed.value = true;
  } finally {
    decksLoading.value = false;
  }
}

function applyTemplate(kind: "new" | "due" | "all") {
  if (!selectedDeck.value) return;
  // Quote the deck name — real names routinely contain spaces/dots.
  const deck = `"${selectedDeck.value}"`;
  queryInput.value =
    kind === "new" ? `deck:${deck} is:new`
    : kind === "due" ? `deck:${deck} is:due`
    : `deck:${deck}`;
}

// ── Debounced live preview ──
const queryInput = ref("");
const preview = ref<AnkiSearchPreview | null>(null);
const previewQuery = ref("");
const previewLoading = ref(false);
const previewError = ref<string | null>(null);
const saveSuccess = ref<string | null>(null);
let previewTimer: number | null = null;
let previewSeq = 0; // stale responses must not overwrite newer ones

watch(queryInput, (q) => {
  if (previewTimer !== null) {
    clearTimeout(previewTimer);
    previewTimer = null;
  }
  saveSuccess.value = null;
  if (!q.trim()) {
    preview.value = null;
    previewError.value = null;
    previewLoading.value = false;
    return;
  }
  previewLoading.value = true;
  previewTimer = window.setTimeout(() => {
    previewTimer = null;
    void runPreview(q);
  }, 400);
});

onUnmounted(() => {
  if (previewTimer !== null) clearTimeout(previewTimer);
});

async function runPreview(q: string) {
  const seq = ++previewSeq;
  try {
    const p = await getAnkiSearchPreview(q.trim());
    if (seq !== previewSeq) return;
    preview.value = p;
    previewQuery.value = q.trim();
    previewError.value = null;
    if (saveFormOpen.value && editingId.value) {
      buildFormRows();
    }
  } catch (e) {
    if (seq !== previewSeq) return;
    preview.value = null;
    previewError.value = handleAuthError(e);
  } finally {
    if (seq === previewSeq) previewLoading.value = false;
  }
}

// ── Save / edit form ──
interface SaveFormRow {
  modelName: string;
  fieldNames: string[];
  typingField: string;
  captionField: string; // "" = no caption
}

const saveFormOpen = ref(false);
const formRows = ref<SaveFormRow[]>([]);
const formTitle = ref("");
const formDrawCount = ref(20);
const editingId = ref<string | null>(null);
const saving = ref(false);
const saveError = ref<string | null>(null);

/** Open for a NEW material: prefill from the preview's suggestions. */
function openSaveForm() {
  if (!preview.value || preview.value.matchCount === 0) return;
  editingId.value = null;
  formTitle.value = "";
  formDrawCount.value = 20;
  saveError.value = null;
  saveSuccess.value = null;
  formRows.value = preview.value.suggestedFieldConfig.map((s) => ({
    modelName: s.modelName,
    fieldNames: s.fieldNames,
    typingField: s.suggestedTypingField ?? s.fieldNames[0] ?? "",
    captionField: s.suggestedCaptionField ?? "",
  }));
  saveFormOpen.value = true;
}

/** Open for an EXISTING material: stored config wins over suggestions. */
function openEditForm(m: AnkiSearchMaterial) {
  editingId.value = m.id;
  formTitle.value = m.title;
  formDrawCount.value = m.drawCount ?? 20;
  saveError.value = null;
  saveSuccess.value = null;
  saveFormOpen.value = true;
  formRows.value = [];
  // Setting queryInput re-runs the debounced preview; if the preview for
  // this exact query is already in hand, build the rows right away.
  queryInput.value = m.query;
  if (preview.value && previewQuery.value === m.query.trim()) {
    buildFormRows();
  }
}

function buildFormRows() {
  if (!preview.value) return;
  const stored =
    editingId.value !== null
      ? props.materials.find((m) => m.id === editingId.value)?.fieldConfig
      : undefined;
  formRows.value = preview.value.suggestedFieldConfig.map((s) => {
    const existing = stored?.[s.modelName];
    return {
      modelName: s.modelName,
      fieldNames: s.fieldNames,
      typingField: existing
        ? existing.typingField
        : s.suggestedTypingField ?? s.fieldNames[0] ?? "",
      // A stored null caption ("无") must not fall back to the suggestion,
      // so branch on existence, not on ??.
      captionField: existing
        ? existing.captionField ?? ""
        : s.suggestedCaptionField ?? "",
    };
  });
}

function closeSaveForm() {
  saveFormOpen.value = false;
  editingId.value = null;
  saveError.value = null;
}

async function onSubmitSave() {
  const q = queryInput.value.trim();
  if (!q) return;
  const fieldConfig: Record<string, AnkiFieldConfigItem> = {};
  for (const row of formRows.value) {
    fieldConfig[row.modelName] = {
      typingField: row.typingField,
      captionField: row.captionField === "" ? null : row.captionField,
    };
  }
  const title = formTitle.value.trim();
  const payload: Record<string, unknown> = {
    drawCount: formDrawCount.value,
    fieldConfig,
  };
  if (title) payload.title = title; // absent → backend defaults to query

  saving.value = true;
  saveError.value = null;
  try {
    if (editingId.value) {
      await updateAnkiSearchMaterial(editingId.value, payload);
    } else {
      payload.query = q;
      await saveAnkiSearchMaterial(payload);
    }
    closeSaveForm();
    saveSuccess.value = "已保存";
    emit("changed");
  } catch (e) {
    saveError.value = handleAuthError(e);
  } finally {
    saving.value = false;
  }
}

// ── Saved material list ──
// Type guard: a material with source "anki-search" carries the search
// fields (query/drawCount/fieldConfig) on top of the Material shape, so
// the predicate is sound — no double assertion needed. The predicate type
// is the intersection because AnkiSearchMaterial alone omits Material's
// content/segments keys.
function isSearchMaterial(m: Material): m is AnkiSearchMaterial & Material {
  return m.source === "anki-search";
}

const searchMaterials = computed<AnkiSearchMaterial[]>(() =>
  props.materials.filter(isSearchMaterial),
);

// Match size per row: one preview call per material (handful of rows,
// find_notes is an index query). Failures (unsynced etc.) render "—".
const matchCounts = ref<Record<string, number | "error">>({});

watch(
  searchMaterials,
  (list) => {
    const ids = new Set(list.map((m) => m.id));
    for (const id of Object.keys(matchCounts.value)) {
      if (!ids.has(id)) delete matchCounts.value[id];
    }
    for (const m of list) {
      if (matchCounts.value[m.id] === undefined) void loadMatchCount(m);
    }
  },
  { immediate: true },
);

async function loadMatchCount(m: AnkiSearchMaterial) {
  try {
    const p = await getAnkiSearchPreview(m.query);
    matchCounts.value[m.id] = p.matchCount;
  } catch (e) {
    // Same known-pitfall handling as everywhere else: a stale token must
    // clear auth state even though this is per-row auxiliary info (the
    // row itself just renders "—").
    handleAuthError(e);
    matchCounts.value[m.id] = "error";
  }
}

function matchCountLabel(id: string): string {
  const v = matchCounts.value[id];
  if (v === undefined) return "…";
  if (v === "error") return "—";
  return `命中 ${v} 条`;
}

async function onVisibleToggle(m: AnkiSearchMaterial, event: Event) {
  const input = event.target as HTMLInputElement;
  const checked = input.checked;
  try {
    await updateAnkiSearchMaterial(m.id, { visible: checked });
    emit("changed");
  } catch (e) {
    input.checked = !checked; // revert the checkbox on failure
    emit("error", "更新素材可见性失败：" + handleAuthError(e));
  }
}

// Inline two-step delete, same pattern as AdminPage's pendingDeleteId.
const pendingDeleteId = ref<string | null>(null);

async function onDelete(id: string) {
  pendingDeleteId.value = null;
  try {
    await deleteAnkiSearchMaterial(id);
    emit("changed");
  } catch (e) {
    emit("error", "删除素材失败：" + handleAuthError(e));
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

    <h2>Anki 搜索素材</h2>
    <p class="search-hint">
      输入 Anki 搜索串（如 <code>deck:"00.古诗词" is:new</code>），保存后孩子每次练习随机抽取其中若干条。
    </p>

    <div class="search-templates">
      <select
        data-testid="search-template-select"
        v-model="selectedDeck"
        :disabled="decksLoading"
        @focus="loadDecksForTemplate"
      >
        <option value="" disabled>选择牌组…</option>
        <option v-for="d in decks ?? []" :key="d.name" :value="d.name">{{ d.name }}</option>
      </select>
      <button
        class="search-template-btn"
        data-testid="search-template-new"
        :disabled="!selectedDeck"
        @click="applyTemplate('new')"
      >某牌组新卡</button>
      <button
        class="search-template-btn"
        data-testid="search-template-due"
        :disabled="!selectedDeck"
        @click="applyTemplate('due')"
      >某牌组到期</button>
      <button
        class="search-template-btn"
        data-testid="search-template-all"
        :disabled="!selectedDeck"
        @click="applyTemplate('all')"
      >某牌组全部</button>
      <span v-if="decksFailed" class="template-hint" data-testid="search-template-hint">
        牌组列表不可用（尚未同步？），可直接输入搜索串
      </span>
    </div>

    <input
      class="search-input"
      data-testid="search-input"
      v-model="queryInput"
      placeholder='deck:"00.古诗词" is:new'
    />

    <div v-if="previewLoading" class="search-preview-loading" data-testid="search-preview-loading">
      预览中...
    </div>

    <div v-else-if="previewError" class="search-preview-error" data-testid="search-preview-error">
      {{ previewError }}
    </div>

    <div v-else-if="preview" class="search-preview" data-testid="search-preview">
      <div class="search-preview-count" data-testid="search-preview-count">
        命中 {{ preview.matchCount }} 条
        <span v-if="preview.matchCount === 0" class="search-preview-empty">（无匹配笔记，请调整搜索串）</span>
      </div>
      <div
        v-for="(sample, i) in preview.samples"
        :key="i"
        class="search-preview-sample"
        :data-testid="`search-preview-sample-${i}`"
      >
        <span class="sample-model">{{ sample.modelName }}</span>
        <div v-for="(text, fieldName) in sample.fields" :key="fieldName" class="sample-field">
          <span class="field-name">{{ fieldName }}:</span> {{ text }}
        </div>
      </div>
      <button
        v-if="preview.matchCount > 0 && !saveFormOpen"
        class="search-save-btn"
        data-testid="save-material-btn"
        @click="openSaveForm"
      >保存为素材</button>
    </div>

    <div v-if="saveFormOpen" class="search-save-form" data-testid="save-form">
      <h3>{{ editingId ? "编辑搜索素材" : "保存为搜索素材" }}</h3>
      <p class="search-form-query"><code>{{ queryInput }}</code></p>
      <div class="search-form-row">
        <label class="search-form-label">
          标题
          <input
            class="search-form-title"
            data-testid="save-title"
            v-model="formTitle"
            :placeholder="queryInput"
          />
        </label>
        <label class="search-form-label">
          每次抽取条数
          <input
            type="number"
            min="1"
            class="search-form-draw"
            data-testid="save-draw-count"
            v-model.number="formDrawCount"
          />
        </label>
      </div>
      <p class="search-form-hint">为每种卡片类型选择打字字段；Caption 字段可选，作为打字时显示的提示文本。</p>
      <div
        v-for="row in formRows"
        :key="row.modelName"
        class="search-form-model-row"
        :data-testid="`save-model-${row.modelName}`"
      >
        <span class="search-model-name">{{ row.modelName }}</span>
        <label class="search-field-label">
          打字字段
          <select v-model="row.typingField" :data-testid="`save-typing-${row.modelName}`">
            <option v-for="name in row.fieldNames" :key="name" :value="name">{{ name }}</option>
          </select>
        </label>
        <label class="search-field-label">
          Caption 字段
          <select v-model="row.captionField" :data-testid="`save-caption-${row.modelName}`">
            <option value="">无</option>
            <option v-for="name in row.fieldNames" :key="name" :value="name">{{ name }}</option>
          </select>
        </label>
      </div>
      <div v-if="saveError" class="search-save-error" data-testid="save-error">{{ saveError }}</div>
      <div class="search-form-actions">
        <button
          class="search-form-submit"
          data-testid="save-submit"
          :disabled="saving || !formDrawCount || formDrawCount < 1 || formRows.some((r) => !r.typingField)"
          @click="onSubmitSave"
        >
          {{ saving ? "保存中..." : "保存" }}
        </button>
        <button class="search-form-cancel" data-testid="save-cancel" :disabled="saving" @click="closeSaveForm">
          取消
        </button>
      </div>
    </div>

    <div v-if="saveSuccess" class="search-save-success" data-testid="save-success">
      {{ saveSuccess }}
    </div>

    <h2>已保存搜索素材</h2>
    <div v-if="searchMaterials.length === 0" class="search-material-empty" data-testid="search-material-empty">
      暂无搜索素材，输入搜索串并保存即可创建。
    </div>
    <div v-else class="search-material-list" data-testid="search-material-list">
      <div
        v-for="m in searchMaterials"
        :key="m.id"
        class="search-material-row"
        :data-testid="`search-material-row-${m.id}`"
      >
        <span class="material-title">{{ m.title }}</span>
        <code class="material-query">{{ m.query }}</code>
        <span class="material-draw">抽 {{ m.drawCount ?? 20 }} 条/次</span>
        <span class="material-match" :data-testid="`material-match-${m.id}`">{{ matchCountLabel(m.id) }}</span>
        <label class="material-visible-label">
          <input
            type="checkbox"
            :data-testid="`material-visible-${m.id}`"
            :checked="m.visible !== false"
            @change="onVisibleToggle(m, $event)"
          />
          启用
        </label>
        <button
          class="material-edit-btn"
          :data-testid="`material-edit-${m.id}`"
          @click="openEditForm(m)"
        >编辑</button>
        <template v-if="pendingDeleteId !== m.id">
          <button
            class="material-delete-btn"
            :data-testid="`material-delete-${m.id}`"
            @click="pendingDeleteId = m.id"
          >删除</button>
        </template>
        <template v-else>
          <span class="confirm-hint">确定删除？</span>
          <button
            class="material-confirm-btn"
            :data-testid="`material-confirm-delete-${m.id}`"
            @click="onDelete(m.id)"
          >确定</button>
          <button
            class="material-cancel-btn"
            :data-testid="`material-cancel-delete-${m.id}`"
            @click="pendingDeleteId = null"
          >取消</button>
        </template>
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

.search-hint {
  font-size: 0.85rem;
  color: #888;
  margin: 0 0 0.5rem;
}

.search-hint code {
  background: #1e293b;
  padding: 0.1rem 0.3rem;
  border-radius: 4px;
}

.search-templates {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  flex-wrap: wrap;
  margin-bottom: 0.5rem;
}

.search-templates select {
  padding: 0.3rem 0.5rem;
  background: #2a2a4a;
  border: 1px solid #444;
  border-radius: 4px;
  color: #eee;
}

.search-template-btn {
  padding: 0.3rem 0.7rem;
  background: #1e3a5f;
  border: 1px solid #3b82f6;
  border-radius: 4px;
  color: #93c5fd;
  cursor: pointer;
  font-size: 0.85rem;
}

.search-template-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.template-hint {
  font-size: 0.8rem;
  color: #fbbf24;
}

.search-input {
  width: 100%;
  max-width: 32rem;
  padding: 0.4rem 0.6rem;
  background: #1e293b;
  border: 1px solid #3b82f6;
  border-radius: 6px;
  color: #eee;
  font-family: monospace;
}

.search-preview-loading {
  margin-top: 0.5rem;
  color: #888;
}

.search-preview-error {
  margin-top: 0.5rem;
  padding: 0.5rem 0.75rem;
  background: #7f1d1d;
  border-radius: 6px;
  color: #fca5a5;
  max-width: 32rem;
}

.search-preview {
  margin-top: 0.75rem;
  padding: 0.75rem 1rem;
  background: #1e293b;
  border: 1px solid #3b82f6;
  border-radius: 8px;
  max-width: 32rem;
}

.search-preview-count {
  font-weight: bold;
  color: #93c5fd;
}

.search-preview-empty {
  color: #fbbf24;
  font-weight: normal;
}

.search-preview-sample {
  margin-top: 0.5rem;
  padding: 0.5rem;
  border-left: 3px solid #3b82f6;
  background: #0f172a;
  border-radius: 0 4px 4px 0;
}

.sample-model {
  font-size: 0.8rem;
  color: #aaa;
}

.sample-field {
  font-size: 0.9rem;
  color: #ddd;
  word-break: break-all;
}

.field-name {
  color: #888;
}

.search-save-btn {
  margin-top: 0.75rem;
  padding: 0.4rem 1rem;
  background: #14532d;
  border: 1px solid #22c55e;
  border-radius: 6px;
  color: #86efac;
  cursor: pointer;
}

.search-save-form {
  margin-top: 0.75rem;
  padding: 1rem;
  background: #1e293b;
  border: 1px solid #3b82f6;
  border-radius: 8px;
  max-width: 36rem;
}

.search-save-form h3 {
  margin: 0 0 0.5rem;
}

.search-form-query {
  margin: 0 0 0.75rem;
  color: #93c5fd;
  font-size: 0.85rem;
  word-break: break-all;
}

.search-form-row {
  display: flex;
  gap: 1rem;
  flex-wrap: wrap;
  margin-bottom: 0.5rem;
}

.search-form-label {
  display: flex;
  align-items: center;
  gap: 0.4rem;
  font-size: 0.85rem;
  color: #aaa;
}

.search-form-title {
  padding: 0.25rem 0.5rem;
  background: #2a2a4a;
  border: 1px solid #444;
  border-radius: 4px;
  color: #eee;
  width: 14rem;
}

.search-form-draw {
  padding: 0.25rem 0.5rem;
  background: #2a2a4a;
  border: 1px solid #444;
  border-radius: 4px;
  color: #eee;
  width: 5rem;
}

.search-form-hint {
  font-size: 0.8rem;
  color: #888;
  margin: 0 0 0.25rem;
}

.search-form-model-row {
  display: flex;
  align-items: center;
  gap: 1rem;
  flex-wrap: wrap;
  padding: 0.5rem 0;
  border-bottom: 1px solid #333;
}

.search-model-name {
  min-width: 8rem;
  color: #ddd;
}

.search-field-label {
  display: flex;
  align-items: center;
  gap: 0.4rem;
  font-size: 0.85rem;
  color: #aaa;
}

.search-field-label select {
  padding: 0.25rem 0.5rem;
  background: #2a2a4a;
  border: 1px solid #444;
  border-radius: 4px;
  color: #eee;
}

.search-save-error {
  margin-top: 0.5rem;
  padding: 0.5rem 0.75rem;
  background: #7f1d1d;
  border-radius: 6px;
  color: #fca5a5;
}

.search-form-actions {
  margin-top: 0.75rem;
  display: flex;
  gap: 0.5rem;
}

.search-form-submit {
  padding: 0.4rem 1rem;
  background: #14532d;
  border: 1px solid #22c55e;
  border-radius: 6px;
  color: #86efac;
  cursor: pointer;
}

.search-form-submit:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.search-form-cancel {
  padding: 0.4rem 1rem;
  background: #444;
  border: 1px solid #666;
  border-radius: 6px;
  color: #ccc;
  cursor: pointer;
}

.search-save-success {
  margin-top: 0.5rem;
  padding: 0.5rem 0.75rem;
  background: #14532d;
  border-radius: 6px;
  color: #86efac;
}

.search-material-empty {
  color: #888;
  font-size: 0.9rem;
}

.search-material-list {
  margin-top: 0.5rem;
  max-width: 44rem;
}

.search-material-row {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  flex-wrap: wrap;
  padding: 0.4rem 0;
  border-bottom: 1px solid #333;
}

.material-title {
  color: #ddd;
  font-weight: bold;
}

.material-query {
  color: #93c5fd;
  font-size: 0.85rem;
  word-break: break-all;
}

.material-draw,
.material-match {
  color: #888;
  font-size: 0.85rem;
  white-space: nowrap;
}

.material-visible-label {
  display: flex;
  align-items: center;
  gap: 0.3rem;
  font-size: 0.85rem;
  color: #aaa;
  cursor: pointer;
}

.material-visible-label input {
  width: 1rem;
  height: 1rem;
  cursor: pointer;
}

.material-edit-btn,
.material-delete-btn,
.material-confirm-btn,
.material-cancel-btn {
  padding: 0.1rem 0.5rem;
  background: #1e3a5f;
  border: 1px solid #3b82f6;
  border-radius: 4px;
  color: #93c5fd;
  cursor: pointer;
  font-size: 0.8rem;
}

.material-delete-btn {
  border-color: #ef4444;
  color: #fca5a5;
}

.confirm-hint {
  font-size: 0.85rem;
  color: #fca5a5;
}
</style>
