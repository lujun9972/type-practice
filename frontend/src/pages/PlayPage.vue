<template>
  <div>
    <!-- Error banner (root level: visible in every state incl. completion) -->
    <div v-if="error" class="error-banner">{{ error }}</div>

    <!-- Dynamic session loading -->
    <div v-if="loadingDynamic" class="dynamic-loading">
      <p>加载中...</p>
    </div>

    <!-- Empty state -->
    <div v-else-if="materials.length === 0 && !loading" class="empty-state">
      <h1>Type Practice</h1>
      <p>暂无素材，请先<router-link to="/admin">添加素材</router-link></p>
    </div>

    <!-- Material browser -->
    <div v-else-if="!activeMaterial" class="material-browser">
      <h1>选择素材</h1>

      <!-- URL input -->
      <form class="url-form" @submit.prevent="onFetchUrl">
        <input
          name="url"
          v-model="urlInput"
          placeholder="粘贴 URL 开始练习..."
          :disabled="fetching"
        />
        <button type="submit" :disabled="fetching || !urlInput">
          {{ fetching ? "抓取中..." : "开始" }}
        </button>
      </form>

      <!-- Topic generate -->
      <form class="topic-form" @submit.prevent="onGenerate">
        <input
          name="topic"
          v-model="topicInput"
          placeholder="输入话题，AI 生成练习..."
          :disabled="generating"
        />
        <select v-model="topicLang" :disabled="generating">
          <option value="zh">中文</option>
          <option value="en">English</option>
        </select>
        <label class="auto-label">
          <input type="checkbox" v-model="topicAuto" />
          自动字数
        </label>
        <template v-if="!topicAuto">
          <input
            type="number"
            v-model.number="topicMin"
            placeholder="最少"
            class="length-input"
            :disabled="generating"
          />
          <span class="length-sep">~</span>
          <input
            type="number"
            v-model.number="topicMax"
            placeholder="最多"
            class="length-input"
            :disabled="generating"
          />
        </template>
        <button type="submit" :disabled="generating || !topicInput">
          {{ generating ? "生成中..." : "生成" }}
        </button>
      </form>

      <KeepAlive>
        <MaterialBrowser
          :materials="materials"
          :show-random-button="true"
          @select="onSelect"
        />
      </KeepAlive>
    </div>

    <!-- Dynamic material empty state (0 hits / nothing to type) -->
    <div v-else-if="showDynamicEmpty" class="dynamic-empty">
      <h2>今日任务已完成或无匹配卡片</h2>
      <button class="btn-back" @click="onBack">← 返回</button>
    </div>

    <!-- Progress prompt -->
    <div v-else-if="showPrompt" class="progress-prompt">
      <h2>发现上次进度</h2>
      <p>已完成 {{ savedProgress?.completedSegments.length }} / {{ activeMaterial?.segments.length }} 段</p>
      <button class="btn-continue" @click="onContinue">继续</button>
      <button class="btn-restart" @click="onRestart">重新开始</button>
    </div>

    <!-- Typing session -->
    <div v-else-if="!showCompletion" class="session-area">
      <button class="btn-back" @click="onBack">← 返回</button>
      <TypingSession
        :segments="activeMaterial.segments"
        :start-index="startIndex"
        :mode="typingMode"
        :videoUrl="activeMaterial.videoUrl || ''"
        @complete="onComplete"
        @segment-complete="onSegmentComplete"
      />
    </div>

    <!-- Completion screen -->
    <div v-else class="completion-screen">
      <h2>全部完成！</h2>
      <div class="xp-earned">
        <span class="xp-icon">⭐</span>
        <span class="xp-amount">+{{ totalXpEarned }} XP</span>
      </div>
      <button class="btn-home" @click="$router.push('/')">返回主页</button>
    </div>

    <!-- Floating overlays (root level: visible on session AND completion screens) -->
    <div v-if="xpPopup" class="xp-popup">+{{ xpPopup }} XP</div>
    <transition name="toast-fade">
      <div v-if="updateToast" class="update-toast">内容已更新</div>
    </transition>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from "vue";
import { listMaterials, getMaterial, fetchUrl, fetchTopic } from "@/api/materials";
import { getProgress, saveProgress, deleteProgress } from "@/api/progress";
import { getConfig } from "@/api/progress";
import {
  getAnkiSearchSession,
  awardAnkiSearchSession,
  getAnkiSyncStatus,
} from "@/api/anki";
import { clearToken } from "@/api/auth";
import type { Material, Progress } from "@/api/types";
import TypingSession from "@/components/TypingSession.vue";
import MaterialBrowser from "@/components/MaterialBrowser.vue";

const materials = ref<Material[]>([]);
const activeMaterial = ref<Material | null>(null);
const urlInput = ref("");
const typingMode = ref<"typing" | "pinyin">("typing");
const fetching = ref(false);
const topicInput = ref("");
const topicLang = ref("zh");
const topicAuto = ref(true);
const topicMin = ref<number | undefined>(undefined);
const topicMax = ref<number | undefined>(undefined);
const generating = ref(false);
const loading = ref(false);
const error = ref("");
const savedProgress = ref<Progress | null>(null);
const showPrompt = ref(false);
const completedSegments = ref<number[]>([]);
const segmentResults = ref<{ index: number; accuracy: number; timeMs: number; correctChars: number }[]>([]);
const xpPopup = ref(0);
const showCompletion = ref(false);
// Dynamic (anki-search) material state (task 05):
const loadingDynamic = ref(false);
const showDynamicEmpty = ref(false);
// Authoritative payout from the award endpoint — overrides the local
// correctChars sum on the completion screen once the call succeeds.
const dynamicAwardXp = ref<number | null>(null);
const updateToast = ref(false);

const totalXpEarned = computed(() => {
  if (dynamicAwardXp.value !== null) return dynamicAwardXp.value;
  return segmentResults.value.reduce((sum, r) => sum + r.correctChars, 0);
});

const startIndex = computed(() => {
  return savedProgress.value?.currentSegmentIndex ?? 0;
});

async function refresh() {
  try {
    loading.value = true;
    error.value = "";
    materials.value = await listMaterials();
    const config = await getConfig();
    typingMode.value = config.typingMode || "typing";
  } catch (e) {
    error.value = "加载失败：" + (e instanceof Error ? e.message : String(e));
  } finally {
    loading.value = false;
  }
}

onMounted(refresh);

// Same known-pitfall handling as AdminPage/AnkiPanel: a stale token must
// reset auth state so the user is prompted to log in again.
function handleAuthError(e: unknown): string {
  const msg = e instanceof Error ? e.message : String(e);
  if (msg.includes("Invalid token") || msg.includes("Not authenticated")) {
    clearToken();
  }
  return msg;
}

async function onSelect(mat: Material) {
  error.value = "";
  // Dynamic materials bypass the progress flow entirely: segments come
  // from the session endpoint, completion pays via award (task 05).
  if (mat.source === "anki-search") {
    await openDynamicMaterial(mat);
    return;
  }
  try {
    const full = (mat.segments && mat.segments.length > 0) ? mat : await getMaterial(mat.id);
    activeMaterial.value = full;

    const progress = await getProgress(full.id);
    if (progress) {
      savedProgress.value = progress;
      showPrompt.value = true;
    } else {
      savedProgress.value = null;
      showPrompt.value = false;
      completedSegments.value = [];
      segmentResults.value = [];
    }
  } catch (e) {
    error.value = "加载素材失败：" + handleAuthError(e);
  }
}

async function openDynamicMaterial(mat: Material) {
  try {
    loadingDynamic.value = true;
    const session = await getAnkiSearchSession(mat.id);
    // In-memory synthesis — never fetched/stored like a normal material.
    activeMaterial.value = { ...mat, segments: session.segments };
    savedProgress.value = null;
    showPrompt.value = false;
    showCompletion.value = false;
    completedSegments.value = [];
    segmentResults.value = [];
    dynamicAwardXp.value = null;
    // 0 hits and empty field config both land here (backend returns
    // segments: [] for both — one empty state covers them).
    showDynamicEmpty.value = session.segments.length === 0;
    // Opening may have triggered a stale-while-revalidate sync.
    startSwrWatch();
  } catch (e) {
    error.value = "打开动态素材失败：" + handleAuthError(e);
  } finally {
    loadingDynamic.value = false;
  }
}

// ── Stale-while-revalidate watch ──
// Polls sync/status while a dynamic session is open. The backend flips
// state to "syncing" synchronously when it kicks off the background sync
// (before the session response returns), so the FIRST poll right after
// open deterministically observes it; a later syncing→success transition
// seen during the session means content was revalidated → toast once and
// stop watching (never per-sync spam).
//
// A generation counter guards against the stop-during-flight race:
// stopSwrWatch only clears the pending timer, but a tick already awaiting
// getAnkiSyncStatus() would otherwise resume and setTimeout itself back
// to life. stop bumps the generation; the tick's continuation re-checks
// it after every await and dies silently on mismatch.
const SWR_POLL_MS = 5000;
let swrTimer: ReturnType<typeof setTimeout> | null = null;
let swrGeneration = 0;
let swrSawSyncing = false;
let swrToastTimer: ReturnType<typeof setTimeout> | null = null;

function startSwrWatch() {
  stopSwrWatch();
  swrSawSyncing = false;
  const generation = swrGeneration;
  const tick = async () => {
    try {
      const status = await getAnkiSyncStatus();
      if (generation !== swrGeneration) return;
      if (status.state === "syncing") {
        swrSawSyncing = true;
      } else if (status.state === "success" && swrSawSyncing) {
        showUpdateToast();
        return; // one toast per dynamic session — stop watching
      }
    } catch {
      // Best-effort polling: transient failures just skip a beat.
    }
    if (generation !== swrGeneration) return;
    swrTimer = setTimeout(tick, SWR_POLL_MS);
  };
  void tick();
}

function stopSwrWatch() {
  swrGeneration += 1;
  if (swrTimer) {
    clearTimeout(swrTimer);
    swrTimer = null;
  }
}

function showUpdateToast() {
  updateToast.value = true;
  if (swrToastTimer) clearTimeout(swrToastTimer);
  swrToastTimer = setTimeout(() => { updateToast.value = false; }, 3000);
}

onUnmounted(() => {
  stopSwrWatch();
  if (swrToastTimer) clearTimeout(swrToastTimer);
});

function onContinue() {
  if (savedProgress.value) {
    completedSegments.value = [...savedProgress.value.completedSegments];
    segmentResults.value = [...savedProgress.value.segmentResults];
  }
  showPrompt.value = false;
}

async function onRestart() {
  if (activeMaterial.value) {
    try {
      await deleteProgress(activeMaterial.value.id);
    } catch { /* ignore */ }
  }
  savedProgress.value = null;
  showPrompt.value = false;
  completedSegments.value = [];
  segmentResults.value = [];
}

async function onFetchUrl() {
  if (!urlInput.value) return;
  try {
    fetching.value = true;
    error.value = "";
    activeMaterial.value = await fetchUrl(urlInput.value);
  } catch (e) {
    error.value = "抓取失败：" + (e instanceof Error ? e.message : String(e));
  } finally {
    fetching.value = false;
  }
}

async function onGenerate() {
  if (!topicInput.value) return;
  try {
    generating.value = true;
    error.value = "";
    activeMaterial.value = await fetchTopic(topicInput.value, {
      language: topicLang.value,
      lengthAuto: topicAuto.value,
      lengthMin: topicMin.value,
      lengthMax: topicMax.value,
    });
  } catch (e) {
    error.value = "生成失败：" + (e instanceof Error ? e.message : String(e));
  } finally {
    generating.value = false;
  }
}

function onBack() {
  activeMaterial.value = null;
  savedProgress.value = null;
  showPrompt.value = false;
  showCompletion.value = false;
  showDynamicEmpty.value = false;
  xpPopup.value = 0;
  stopSwrWatch();
}

async function onComplete() {
  showCompletion.value = true;
  // Typing is over — the SWR watch no longer applies.
  stopSwrWatch();
  // Dynamic sessions pay through the award endpoint (full session, no
  // progress baseline); normal materials already got per-segment XP.
  if (activeMaterial.value?.source === "anki-search") {
    await awardDynamicSession();
  }
}

async function awardDynamicSession() {
  const mat = activeMaterial.value;
  if (!mat) return;
  try {
    const result = await awardAnkiSearchSession(
      mat.id,
      segmentResults.value.map((r) => ({
        correctChars: r.correctChars,
        timeMs: r.timeMs,
      })),
    );
    dynamicAwardXp.value = result.xpAwarded;
    xpPopup.value = result.xpAwarded;
    setTimeout(() => { xpPopup.value = 0; }, 1500);
  } catch (e) {
    // Keep the completion screen — only the payout display is affected.
    error.value = "XP 发放失败：" + handleAuthError(e);
  }
}

async function onSegmentComplete(result: { index: number; accuracy: number; timeMs: number; correctChars: number }) {
  if (!activeMaterial.value) return;
  completedSegments.value.push(result.index);
  segmentResults.value.push(result);

  // Dynamic materials have no progress record and no per-segment payout —
  // the whole session is awarded once it completes (awardDynamicSession).
  if (activeMaterial.value.source === "anki-search") return;

  const totalTextSegments = activeMaterial.value.segments.filter((s) => s.type === "text").length;
  const nextIndex = result.index + 1;
  const progress: Progress = {
    materialId: activeMaterial.value.id,
    currentSegmentIndex: nextIndex,
    completedSegments: [...completedSegments.value],
    segmentResults: [...segmentResults.value],
    isComplete: nextIndex >= totalTextSegments,
  };

  try {
    await saveProgress(progress);
    // Show per-segment XP popup
    xpPopup.value = result.correctChars;
    setTimeout(() => { xpPopup.value = 0; }, 1500);
  } catch { /* ignore save failures */ }
}
</script>

<style scoped>
h1 {
  text-align: center;
  margin-bottom: 1rem;
}

.error-banner {
  padding: 0.75rem;
  background: #7f1d1d;
  border-radius: 6px;
  color: #fca5a5;
  margin-bottom: 1rem;
}

.empty-state {
  text-align: center;
  padding: 3rem 1rem;
  color: #888;
}

.empty-state a {
  color: #93c5fd;
}

.dynamic-loading {
  text-align: center;
  padding: 3rem 1rem;
  color: #888;
}

.dynamic-empty {
  text-align: center;
  padding: 3rem 1rem;
}

.dynamic-empty h2 {
  color: #aaa;
  margin-bottom: 2rem;
}

.update-toast {
  position: fixed;
  top: 12%;
  left: 50%;
  transform: translateX(-50%);
  background: #16a34a;
  color: #fff;
  font-size: 1rem;
  padding: 0.5rem 1.2rem;
  border-radius: 10px;
  z-index: 100;
  pointer-events: none;
}

.toast-fade-enter-active,
.toast-fade-leave-active {
  transition: opacity 0.4s ease;
}

.toast-fade-enter-from,
.toast-fade-leave-to {
  opacity: 0;
}

.btn-back {
  background: none;
  border: 1px solid #555;
  border-radius: 6px;
  color: #aaa;
  padding: 0.3rem 0.8rem;
  cursor: pointer;
  margin-bottom: 1rem;
}

.btn-back:hover {
  color: #eee;
  border-color: #888;
}

.url-form {
  display: flex;
  gap: 0.5rem;
  margin-bottom: 1rem;
}

.url-form input {
  flex: 1;
  padding: 0.5rem;
  background: #2a2a4a;
  border: 1px solid #444;
  border-radius: 6px;
  color: #eee;
  font-size: 1rem;
}

.url-form button {
  padding: 0.5rem 1rem;
  background: #1e3a5f;
  border: 1px solid #3b82f6;
  border-radius: 6px;
  color: #93c5fd;
  cursor: pointer;
}

.url-form button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.topic-form {
  display: flex;
  gap: 0.5rem;
  margin-bottom: 1rem;
  flex-wrap: wrap;
}

.topic-form input {
  flex: 1;
  min-width: 150px;
  padding: 0.5rem;
  background: #2a2a4a;
  border: 1px solid #444;
  border-radius: 6px;
  color: #eee;
  font-size: 1rem;
}

.topic-form select {
  padding: 0.5rem;
  background: #2a2a4a;
  border: 1px solid #444;
  border-radius: 6px;
  color: #eee;
}

.topic-form button {
  padding: 0.5rem 1rem;
  background: #1e3a5f;
  border: 1px solid #3b82f6;
  border-radius: 6px;
  color: #93c5fd;
  cursor: pointer;
}

.topic-form button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.auto-label {
  display: flex;
  align-items: center;
  gap: 0.3rem;
  color: #aaa;
  font-size: 0.9rem;
  white-space: nowrap;
}

.auto-label input[type="checkbox"] {
  width: 1rem;
  height: 1rem;
}

.length-input {
  width: 70px;
  padding: 0.5rem;
  background: #2a2a4a;
  border: 1px solid #444;
  border-radius: 6px;
  color: #eee;
  font-size: 0.9rem;
}

.length-sep {
  color: #888;
  line-height: 2;
}

.session-area {
  position: relative;
}

.xp-popup {
  position: fixed;
  top: 20%;
  left: 50%;
  transform: translateX(-50%);
  background: linear-gradient(135deg, #f59e0b, #f97316);
  color: #fff;
  font-size: 1.8rem;
  font-weight: bold;
  padding: 0.5rem 1.5rem;
  border-radius: 12px;
  animation: xp-float 1.5s ease-out forwards;
  z-index: 100;
  pointer-events: none;
}

@keyframes xp-float {
  0% { opacity: 1; transform: translateX(-50%) translateY(0); }
  100% { opacity: 0; transform: translateX(-50%) translateY(-60px); }
}

.completion-screen {
  text-align: center;
  padding: 3rem 1rem;
}

.completion-screen h2 {
  color: #22c55e;
  font-size: 2rem;
  margin-bottom: 1.5rem;
}

.xp-earned {
  margin-bottom: 2rem;
}

.xp-icon {
  font-size: 2rem;
}

.xp-amount {
  font-size: 2.5rem;
  font-weight: bold;
  color: #fbbf24;
  margin-left: 0.5rem;
}

.btn-home {
  padding: 0.8rem 2rem;
  background: linear-gradient(135deg, #3b82f6, #8b5cf6);
  color: #fff;
  border: none;
  border-radius: 10px;
  font-size: 1.1rem;
  cursor: pointer;
}

.btn-home:hover {
  opacity: 0.9;
}
</style>
