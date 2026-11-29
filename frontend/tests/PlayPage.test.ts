import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { mount, flushPromises } from "@vue/test-utils";
import { createRouter, createMemoryHistory } from "vue-router";
import PlayPage from "@/pages/PlayPage.vue";
import type { Material, SegmentResult } from "@/api/types";
import type { AnkiSearchSession, AnkiSyncStatus } from "@/api/anki";

vi.mock("@/api/materials", () => ({
  listMaterials: vi.fn(),
  getMaterial: vi.fn(),
  fetchUrl: vi.fn(),
  fetchTopic: vi.fn(),
}));

vi.mock("@/api/progress", () => ({
  getProgress: vi.fn(),
  saveProgress: vi.fn(),
  deleteProgress: vi.fn(),
  getConfig: vi.fn(),
}));

vi.mock("@/api/anki", () => ({
  getAnkiSearchSession: vi.fn(),
  awardAnkiSearchSession: vi.fn(),
  getAnkiSyncStatus: vi.fn(),
}));

vi.mock("@/api/auth", async (importOriginal) => ({
  ...(await importOriginal<Record<string, unknown>>()),
  clearToken: vi.fn(),
}));

import { listMaterials, getMaterial, fetchUrl, fetchTopic } from "@/api/materials";
import { getProgress, saveProgress } from "@/api/progress";
import {
  getAnkiSearchSession,
  awardAnkiSearchSession,
  getAnkiSyncStatus,
} from "@/api/anki";
import { clearToken } from "@/api/auth";

/** Single source for segment-complete payloads — shape locked by SegmentResult. */
const makeResult = (overrides: Partial<SegmentResult> = {}): SegmentResult => ({
  index: 0,
  accuracy: 95,
  timeMs: 1000,
  correctChars: 8,
  ...overrides,
});

const MOCK_MATERIALS: Material[] = [
  {
    id: "mat1",
    title: "小王子",
    tags: ["童话", "经典"],
    content: "从前有一个小王子。他住在一颗小行星上。",
    segments: [
      { type: "text", content: "从前有一个小王子。" },
      { type: "text", content: "他住在一颗小行星上。" },
    ],
  },
  {
    id: "mat2",
    title: "三体",
    tags: ["科幻"],
    content: "宇宙很大，生活更大。",
    segments: [{ type: "text", content: "宇宙很大，生活更大。" }],
  },
];

async function mountPlay() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: "/", component: PlayPage }],
  });
  router.push("/");
  await router.isReady();
  const wrapper = mount(PlayPage, { global: { plugins: [router] } });
  await flushPromises();
  return wrapper;
}

describe("PlayPage — material list", () => {
  beforeEach(() => vi.clearAllMocks());

  it("fetches and displays material cards", async () => {
    vi.mocked(listMaterials).mockResolvedValue(MOCK_MATERIALS);
    const wrapper = await mountPlay();

    expect(listMaterials).toHaveBeenCalledOnce();
    expect(wrapper.text()).toContain("小王子");
    expect(wrapper.text()).toContain("三体");
    expect(wrapper.text()).toContain("童话");
    expect(wrapper.text()).toContain("科幻");
  });

  it("shows empty state with link to admin", async () => {
    vi.mocked(listMaterials).mockResolvedValue([]);
    const wrapper = await mountPlay();

    expect(wrapper.text()).toContain("暂无素材");
    expect(wrapper.find("a[href='/admin']").exists()).toBe(true);
  });
});

describe("PlayPage — select and play", () => {
  beforeEach(() => vi.clearAllMocks());

  it("clicking material card shows typing session", async () => {
    vi.mocked(listMaterials).mockResolvedValue(MOCK_MATERIALS);
    vi.mocked(getMaterial).mockResolvedValue(MOCK_MATERIALS[0]);

    const wrapper = await mountPlay();

    // Click the first material card.
    await wrapper.find(".material-card").trigger("click");
    await flushPromises();

    // TypingSession should now be visible with the material's segments.
    expect(wrapper.findComponent({ name: "TypingSession" }).exists()).toBe(true);
    // Back button should be visible.
    expect(wrapper.find(".btn-back").exists()).toBe(true);
  });

  it("back button returns to material list", async () => {
    vi.mocked(listMaterials).mockResolvedValue(MOCK_MATERIALS);
    vi.mocked(getMaterial).mockResolvedValue(MOCK_MATERIALS[0]);

    const wrapper = await mountPlay();
    await wrapper.find(".material-card").trigger("click");
    await flushPromises();

    // Click back.
    await wrapper.find(".btn-back").trigger("click");
    await flushPromises();

    // Should see material cards again.
    expect(wrapper.findAll(".material-card").length).toBe(2);
  });
});

describe("PlayPage — URL fetch", () => {
  beforeEach(() => vi.clearAllMocks());

  it("URL input fetches and starts typing session", async () => {
    vi.mocked(listMaterials).mockResolvedValue(MOCK_MATERIALS);
    const fetched: Material = {
      id: "url1",
      title: "article",
      tags: [],
      content: "抓取内容。继续。",
      segments: [
        { type: "text", content: "抓取内容。" },
        { type: "text", content: "继续。" },
      ],
    };
    vi.mocked(fetchUrl).mockResolvedValue(fetched);

    const wrapper = await mountPlay();

    await wrapper.find('input[name="url"]').setValue("https://example.com/article");
    await wrapper.find("form.url-form").trigger("submit.prevent");
    await flushPromises();

    expect(fetchUrl).toHaveBeenCalledWith("https://example.com/article");
    expect(wrapper.findComponent({ name: "TypingSession" }).exists()).toBe(true);
  });

  it("shows error on failed fetch", async () => {
    vi.mocked(listMaterials).mockResolvedValue(MOCK_MATERIALS);
    vi.mocked(fetchUrl).mockRejectedValue(new Error("No readable content found"));

    const wrapper = await mountPlay();

    await wrapper.find('input[name="url"]').setValue("https://bad.url");
    await wrapper.find("form.url-form").trigger("submit.prevent");
    await flushPromises();

    expect(wrapper.find(".error-banner").text()).toContain("抓取失败");
    // Should still show material list.
    expect(wrapper.findAll(".material-card").length).toBe(2);
  });
});

describe("PlayPage — topic generate", () => {
  beforeEach(() => vi.clearAllMocks());

  it("topic input generates and starts typing session", async () => {
    vi.mocked(listMaterials).mockResolvedValue(MOCK_MATERIALS);
    const generated: Material = {
      id: "gen1",
      title: "恐龙",
      tags: [],
      content: "很久很久以前。恐龙统治地球。",
      segments: [
        { type: "text", content: "很久很久以前。" },
        { type: "text", content: "恐龙统治地球。" },
      ],
    };
    vi.mocked(fetchTopic).mockResolvedValue(generated);

    const wrapper = await mountPlay();

    await wrapper.find('input[name="topic"]').setValue("恐龙");
    await wrapper.find("form.topic-form").trigger("submit.prevent");
    await flushPromises();

    expect(fetchTopic).toHaveBeenCalledWith("恐龙", { language: "zh", lengthAuto: true });
    expect(wrapper.findComponent({ name: "TypingSession" }).exists()).toBe(true);
  });

  it("shows error on generation failure", async () => {
    vi.mocked(listMaterials).mockResolvedValue(MOCK_MATERIALS);
    vi.mocked(fetchTopic).mockRejectedValue(new Error("LLM API key not configured"));

    const wrapper = await mountPlay();

    await wrapper.find('input[name="topic"]').setValue("测试");
    await wrapper.find("form.topic-form").trigger("submit.prevent");
    await flushPromises();

    expect(wrapper.find(".error-banner").text()).toContain("生成失败");
  });
});

describe("PlayPage — progress prompt", () => {
  beforeEach(() => vi.clearAllMocks());

  it("shows continue/restart prompt when progress exists", async () => {
    vi.mocked(listMaterials).mockResolvedValue(MOCK_MATERIALS);
    vi.mocked(getProgress).mockResolvedValue({
      materialId: "mat1",
      currentSegmentIndex: 1,
      completedSegments: [0],
      segmentResults: [{ index: 0, accuracy: 95, timeMs: 3000, correctChars: 8 }],
      isComplete: false,
    });

    const wrapper = await mountPlay();

    await wrapper.find(".material-card").trigger("click");
    await flushPromises();

    expect(wrapper.find(".progress-prompt").exists()).toBe(true);
    expect(wrapper.find(".progress-prompt").text()).toContain("继续");
    expect(wrapper.find(".progress-prompt").text()).toContain("重新开始");
  });

  it("no prompt when no progress exists", async () => {
    vi.mocked(listMaterials).mockResolvedValue(MOCK_MATERIALS);
    vi.mocked(getProgress).mockResolvedValue(null);
    vi.mocked(getMaterial).mockResolvedValue(MOCK_MATERIALS[0]);

    const wrapper = await mountPlay();

    await wrapper.find(".material-card").trigger("click");
    await flushPromises();

    expect(wrapper.find(".progress-prompt").exists()).toBe(false);
    expect(wrapper.findComponent({ name: "TypingSession" }).exists()).toBe(true);
  });
});

describe("PlayPage — random selection", () => {
  beforeEach(() => vi.clearAllMocks());

  it("shows random button when materials exist", async () => {
    vi.mocked(listMaterials).mockResolvedValue(MOCK_MATERIALS);
    const wrapper = await mountPlay();

    expect(wrapper.find(".btn-random").exists()).toBe(true);
    expect(wrapper.find(".btn-random").text()).toContain("随机练习");
  });

  it("hides random button when no materials exist", async () => {
    vi.mocked(listMaterials).mockResolvedValue([]);
    const wrapper = await mountPlay();

    expect(wrapper.find(".btn-random").exists()).toBe(false);
  });

  it("clicking random button starts a typing session", async () => {
    vi.mocked(listMaterials).mockResolvedValue(MOCK_MATERIALS);
    vi.mocked(getProgress).mockResolvedValue(null);

    const wrapper = await mountPlay();

    await wrapper.find(".btn-random").trigger("click");
    await flushPromises();

    expect(wrapper.findComponent({ name: "TypingSession" }).exists()).toBe(true);
  });
});

describe("PlayPage — progress save", () => {
  beforeEach(() => vi.clearAllMocks());

  it("saves progress after segment complete", async () => {
    vi.mocked(listMaterials).mockResolvedValue(MOCK_MATERIALS);
    vi.mocked(getProgress).mockResolvedValue(null);
    vi.mocked(getMaterial).mockResolvedValue(MOCK_MATERIALS[0]);
    vi.mocked(saveProgress).mockResolvedValue({
      materialId: "mat1",
      currentSegmentIndex: 1,
      completedSegments: [0],
      segmentResults: [{ index: 0, accuracy: 95, timeMs: 1000, correctChars: 8 }],
      isComplete: false,
    });

    const wrapper = await mountPlay();

    await wrapper.find(".material-card").trigger("click");
    await flushPromises();

    const session = wrapper.findComponent({ name: "TypingSession" });
    session.vm.$emit("segment-complete", makeResult());
    await flushPromises();

    expect(saveProgress).toHaveBeenCalledWith(
      expect.objectContaining({
        materialId: "mat1",
        completedSegments: [0],
        segmentResults: [makeResult()],
      }),
    );
  });
});

// ── Task 05: dynamic (anki-search) material integration ──

const DYNAMIC_MATERIAL: Material = {
  id: "dyn1",
  title: "每日新卡",
  tags: [],
  content: "",
  segments: [],
  source: "anki-search",
  query: "deck:00.古诗词 is:new",
  drawCount: 20,
};

const DYNAMIC_SESSION = {
  materialId: "dyn1",
  title: "每日新卡",
  segments: [
    { type: "text", content: "床前明月光。", caption: "静夜思", noteId: 101 },
    { type: "text", content: "疑是地上霜。", caption: "静夜思", noteId: 102 },
  ],
};

describe("PlayPage — dynamic material direct play", () => {
  beforeEach(() => vi.clearAllMocks());

  it("opens typing directly via session endpoint, skipping continue/restart", async () => {
    vi.mocked(listMaterials).mockResolvedValue([DYNAMIC_MATERIAL]);
    vi.mocked(getAnkiSearchSession).mockResolvedValue(DYNAMIC_SESSION);
    // 即使后端意外存了进度，动态素材也不走 continue/restart。
    vi.mocked(getProgress).mockResolvedValue({
      materialId: "dyn1",
      currentSegmentIndex: 1,
      completedSegments: [0],
      segmentResults: [{ index: 0, accuracy: 95, timeMs: 1000, correctChars: 8 }],
      isComplete: false,
    });

    const wrapper = await mountPlay();
    await wrapper.find(".material-card").trigger("click");
    await flushPromises();

    expect(getAnkiSearchSession).toHaveBeenCalledWith("dyn1");
    // 动态素材无进度基线：不查进度、无 prompt、直接开打。
    expect(getProgress).not.toHaveBeenCalled();
    expect(wrapper.find(".progress-prompt").exists()).toBe(false);

    const session = wrapper.findComponent({ name: "TypingSession" });
    expect(session.exists()).toBe(true);
    expect(session.props("segments")).toEqual(DYNAMIC_SESSION.segments);
    expect(session.props("startIndex")).toBe(0);
    wrapper.unmount();
  });

  it("shows loading state while the session is being fetched", async () => {
    vi.mocked(listMaterials).mockResolvedValue([DYNAMIC_MATERIAL]);
    let resolveSession!: (v: AnkiSearchSession) => void;
    vi.mocked(getAnkiSearchSession).mockImplementation(
      () => new Promise<AnkiSearchSession>((res) => { resolveSession = res; }),
    );

    const wrapper = await mountPlay();
    await wrapper.find(".material-card").trigger("click");
    await flushPromises();

    expect(wrapper.find(".dynamic-loading").exists()).toBe(true);
    expect(wrapper.findComponent({ name: "TypingSession" }).exists()).toBe(false);

    resolveSession(DYNAMIC_SESSION);
    await flushPromises();
    expect(wrapper.find(".dynamic-loading").exists()).toBe(false);
    expect(wrapper.findComponent({ name: "TypingSession" }).exists()).toBe(true);
    wrapper.unmount();
  });

  it("load failure shows error and stays on the list", async () => {
    vi.mocked(listMaterials).mockResolvedValue([DYNAMIC_MATERIAL]);
    vi.mocked(getAnkiSearchSession).mockRejectedValue(new Error("尚未同步"));

    const wrapper = await mountPlay();
    await wrapper.find(".material-card").trigger("click");
    await flushPromises();

    expect(wrapper.find(".error-banner").text()).toContain("打开动态素材失败");
    expect(wrapper.findAll(".material-card").length).toBe(1);
    wrapper.unmount();
  });
});

describe("PlayPage — dynamic material empty state", () => {
  beforeEach(() => vi.clearAllMocks());

  it("zero-hit session renders empty state page with back button", async () => {
    vi.mocked(listMaterials).mockResolvedValue([DYNAMIC_MATERIAL]);
    vi.mocked(getAnkiSearchSession).mockResolvedValue({
      materialId: "dyn1",
      title: "每日新卡",
      segments: [],
    });

    const wrapper = await mountPlay();
    await wrapper.find(".material-card").trigger("click");
    await flushPromises();

    expect(wrapper.find(".dynamic-empty").exists()).toBe(true);
    expect(wrapper.find(".dynamic-empty").text()).toContain("今日任务已完成或无匹配卡片");
    expect(wrapper.findComponent({ name: "TypingSession" }).exists()).toBe(false);

    // 返回按钮 → 回素材列表。
    await wrapper.find(".dynamic-empty .btn-back").trigger("click");
    await flushPromises();
    expect(wrapper.find(".dynamic-empty").exists()).toBe(false);
    expect(wrapper.findAll(".material-card").length).toBe(1);
  });
});

describe("PlayPage — dynamic material award", () => {
  beforeEach(() => vi.clearAllMocks());

  it("on complete calls award (not saveProgress) and popups awarded XP", async () => {
    vi.mocked(listMaterials).mockResolvedValue([DYNAMIC_MATERIAL]);
    vi.mocked(getAnkiSearchSession).mockResolvedValue(DYNAMIC_SESSION);
    vi.mocked(getProgress).mockResolvedValue(null);
    // 权威值 15 ≠ 本地和 8+5=13：完成界面必须显示 award 返回值。
    vi.mocked(awardAnkiSearchSession).mockResolvedValue({ xpAwarded: 15, timeSeconds: 4 });

    const wrapper = await mountPlay();
    await wrapper.find(".material-card").trigger("click");
    await flushPromises();

    const session = wrapper.findComponent({ name: "TypingSession" });
    session.vm.$emit("segment-complete", makeResult({ timeMs: 2000 }));
    session.vm.$emit("segment-complete", makeResult({ index: 1, timeMs: 2000, correctChars: 5 }));
    session.vm.$emit("complete");
    await flushPromises();

    expect(saveProgress).not.toHaveBeenCalled();
    expect(awardAnkiSearchSession).toHaveBeenCalledWith("dyn1", [
      makeResult({ timeMs: 2000 }),
      makeResult({ index: 1, timeMs: 2000, correctChars: 5 }),
    ]);

    // xpPopup 显示 award 的 xpAwarded（+15 XP）。
    expect(wrapper.find(".xp-popup").exists()).toBe(true);
    expect(wrapper.find(".xp-popup").text()).toBe("+15 XP");

    // 完成界面照常显示，XP 口径 = award 权威值。
    expect(wrapper.find(".completion-screen").exists()).toBe(true);
    expect(wrapper.find(".completion-screen").text()).toContain("+15 XP");
    wrapper.unmount();
  });

  it("award failure surfaces error, completion screen still shows", async () => {
    vi.mocked(listMaterials).mockResolvedValue([DYNAMIC_MATERIAL]);
    vi.mocked(getAnkiSearchSession).mockResolvedValue(DYNAMIC_SESSION);
    vi.mocked(getProgress).mockResolvedValue(null);
    vi.mocked(awardAnkiSearchSession).mockRejectedValue(new Error("Invalid token"));

    const wrapper = await mountPlay();
    await wrapper.find(".material-card").trigger("click");
    await flushPromises();

    const session = wrapper.findComponent({ name: "TypingSession" });
    session.vm.$emit("segment-complete", makeResult());
    session.vm.$emit("complete");
    await flushPromises();

    expect(wrapper.find(".completion-screen").exists()).toBe(true);
    expect(wrapper.find(".error-banner").text()).toContain("XP 发放失败");
    // Invalid token → 清 token（沿用 handleAuthError 约定）。
    expect(clearToken).toHaveBeenCalled();
    wrapper.unmount();
  });

  it("normal materials still save progress (regression guard)", async () => {
    vi.mocked(listMaterials).mockResolvedValue(MOCK_MATERIALS);
    vi.mocked(getProgress).mockResolvedValue(null);
    vi.mocked(getMaterial).mockResolvedValue(MOCK_MATERIALS[0]);
    vi.mocked(saveProgress).mockResolvedValue({
      materialId: "mat1",
      currentSegmentIndex: 1,
      completedSegments: [0],
      segmentResults: [{ index: 0, accuracy: 95, timeMs: 1000, correctChars: 8 }],
      isComplete: false,
    });

    const wrapper = await mountPlay();
    await wrapper.find(".material-card").trigger("click");
    await flushPromises();

    wrapper.findComponent({ name: "TypingSession" }).vm.$emit(
      "segment-complete", makeResult(),
    );
    await flushPromises();

    expect(saveProgress).toHaveBeenCalled();
    expect(awardAnkiSearchSession).not.toHaveBeenCalled();
  });
});

describe("PlayPage — SWR toast", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.clearAllMocks();
  });
  afterEach(() => vi.useRealTimers());

  async function openDynamicSession() {
    vi.mocked(listMaterials).mockResolvedValue([DYNAMIC_MATERIAL]);
    vi.mocked(getAnkiSearchSession).mockResolvedValue(DYNAMIC_SESSION);
    const wrapper = await mountPlay();
    await wrapper.find(".material-card").trigger("click");
    await flushPromises();
    return wrapper;
  }

  it("toasts 内容已更新 once when a session-period sync completes", async () => {
    vi.mocked(getAnkiSyncStatus)
      .mockResolvedValueOnce({ state: "syncing", error: null })
      .mockResolvedValue({ state: "success", error: null });
    const wrapper = await openDynamicSession();

    // 后端在 session 响应前就同步置了 syncing → 打开后首轮轮询（立即）
    // 就能看到 syncing，确定性记住等待。
    expect(vi.mocked(getAnkiSyncStatus)).toHaveBeenCalledTimes(1);
    expect(wrapper.find(".update-toast").exists()).toBe(false);

    // 5s 后：syncing → success → 一次性 toast。
    await vi.advanceTimersByTimeAsync(5000);
    await flushPromises();
    expect(wrapper.find(".update-toast").exists()).toBe(true);
    expect(wrapper.find(".update-toast").text()).toContain("内容已更新");

    // toast 只出一次：watch 已停，不再轮询。
    const callsAfterToast = vi.mocked(getAnkiSyncStatus).mock.calls.length;
    await vi.advanceTimersByTimeAsync(10000);
    await flushPromises();
    expect(vi.mocked(getAnkiSyncStatus).mock.calls.length).toBe(callsAfterToast);

    // 3s 后 toast 自动消失。
    await vi.advanceTimersByTimeAsync(3000);
    await flushPromises();
    expect(wrapper.find(".update-toast").exists()).toBe(false);
    wrapper.unmount();
  });

  it("does not toast when no sync ran during the session", async () => {
    vi.mocked(getAnkiSyncStatus).mockResolvedValue({ state: "success", error: null });
    const wrapper = await openDynamicSession();

    await vi.advanceTimersByTimeAsync(20000);
    await flushPromises();

    expect(wrapper.find(".update-toast").exists()).toBe(false);
    wrapper.unmount();
  });

  it("stops polling when leaving the dynamic session", async () => {
    vi.mocked(getAnkiSyncStatus).mockResolvedValue({ state: "syncing", error: null });
    const wrapper = await openDynamicSession();

    // 首轮是立即轮询（openDynamicSession 内已 flush）。
    const callsAfterOpen = vi.mocked(getAnkiSyncStatus).mock.calls.length;
    expect(callsAfterOpen).toBeGreaterThanOrEqual(1);

    await wrapper.find(".btn-back").trigger("click");
    await flushPromises();
    await vi.advanceTimersByTimeAsync(20000);
    await flushPromises();

    expect(vi.mocked(getAnkiSyncStatus).mock.calls.length).toBe(callsAfterOpen);
  });

  it("an in-flight poll cannot revive the chain after leaving the session", async () => {
    // 竞态回归：stopSwrWatch 只能清挂起定时器，清不掉正在 await 的 tick——
    // 若不设防，fetch resolve 后 continuation 会无条件 setTimeout 自我复活。
    let resolveStatus!: (v: AnkiSyncStatus) => void;
    vi.mocked(getAnkiSyncStatus).mockImplementation(
      () => new Promise<AnkiSyncStatus>((res) => { resolveStatus = res; }),
    );
    const wrapper = await openDynamicSession();
    // 首轮轮询已发出且仍 pending（openDynamicSession 只 flush 微任务）。
    expect(vi.mocked(getAnkiSyncStatus)).toHaveBeenCalledTimes(1);

    // fetch 未决期间离开会话 → onBack → stopSwrWatch。
    await wrapper.find(".btn-back").trigger("click");
    await flushPromises();

    // 让 pending 的 fetch resolve：tick 的 continuation 必须发现代际已换
    // 而直接终止，不再安排下一次轮询。
    resolveStatus({ state: "syncing", error: null });
    await flushPromises();
    expect(vi.mocked(getAnkiSyncStatus)).toHaveBeenCalledTimes(1);

    await vi.advanceTimersByTimeAsync(20000);
    await flushPromises();
    expect(vi.mocked(getAnkiSyncStatus)).toHaveBeenCalledTimes(1);
    wrapper.unmount();
  });
});
