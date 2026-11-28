<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from "vue";
import { getConfig } from "@/api/progress";
import {
  triggerAnkiSync,
  getAnkiSyncStatus,
  getAnkiDecks,
  type AnkiSyncStatus,
  type AnkiDeck,
} from "@/api/anki";
import { clearToken } from "@/api/auth";
import { MASKED_PASSWORD } from "@/api/types";

const emit = defineEmits<{
  error: [msg: string];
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

    <div v-if="deckRows.length > 0" class="anki-deck-tree" data-testid="anki-deck-tree">
      <div
        v-for="row in deckRows"
        :key="row.name"
        class="anki-deck-row"
        :style="{ paddingLeft: row.depth * 1.5 + 'rem' }"
      >
        <span class="anki-deck-name">{{ row.leaf }}</span>
        <span class="anki-deck-count">{{ row.cardCount }}</span>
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
  max-width: 32rem;
  padding: 0.15rem 0;
}

.anki-deck-count {
  color: #93c5fd;
}
</style>
