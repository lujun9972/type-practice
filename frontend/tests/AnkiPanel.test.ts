import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { mount, flushPromises } from "@vue/test-utils";
import AnkiPanel from "@/components/admin/AnkiPanel.vue";
import { MASKED_PASSWORD, type AppConfig, type Material } from "@/api/types";

vi.mock("@/api/progress", () => ({
  getConfig: vi.fn(),
}));

vi.mock("@/api/anki", () => ({
  triggerAnkiSync: vi.fn(),
  getAnkiSyncStatus: vi.fn(),
  getAnkiDecks: vi.fn(),
  getImportPreview: vi.fn(),
  importDeck: vi.fn(),
  resyncAnki: vi.fn(),
  selectAnkiDeck: vi.fn(),
}));

vi.mock("@/api/auth", () => ({
  authHeader: vi.fn(() => ({})),
  clearToken: vi.fn(),
}));

import { getConfig } from "@/api/progress";
import {
  triggerAnkiSync,
  getAnkiSyncStatus,
  getAnkiDecks,
  getImportPreview,
  importDeck,
  resyncAnki,
  selectAnkiDeck,
} from "@/api/anki";
import { clearToken } from "@/api/auth";

const ANKI_CONFIG: AppConfig = {
  skipPunctuation: true,
  skipLimit: 3,
  typingMode: "typing",
  llm: { baseUrl: "", apiKey: "", model: "" },
  anki: { username: "parent", password: MASKED_PASSWORD },
};

const NO_CREDENTIALS_CONFIG: AppConfig = {
  ...ANKI_CONFIG,
  anki: { username: "", password: "" },
};

const FAKE_DECKS = [
  { deckId: 1, name: "默认", cardCount: 3 },
  { deckId: 2, name: "默认::子牌组", cardCount: 5 },
];

const FAKE_PREVIEW = {
  models: [
    {
      modelName: "中文句子",
      fieldNames: ["题目", "句子", "拼音注音"],
      suggestedTypingField: "句子",
      suggestedCaptionField: "题目",
    },
    {
      modelName: "单词卡",
      fieldNames: ["Front", "Back"],
      suggestedTypingField: "Front",
      suggestedCaptionField: null,
    },
  ],
};

const FAKE_IMPORTED_MATERIAL: Material = {
  id: "anki1",
  title: "默认",
  content: "",
  tags: [],
  segments: [{ type: "text", content: "今天天气很好。", caption: "第三课" }],
  source: "anki",
  deckId: 1,
  fieldConfig: {},
};

/** Mount panel and drive it through a successful sync so decks are loaded. */
async function mountWithDecks(materials: Material[] = []) {
  vi.mocked(triggerAnkiSync).mockResolvedValue(undefined);
  vi.mocked(getAnkiSyncStatus).mockResolvedValue({ state: "success", error: null });
  vi.mocked(getAnkiDecks).mockResolvedValue(FAKE_DECKS);

  const wrapper = mount(AnkiPanel, { props: { materials } });
  await vi.runOnlyPendingTimersAsync(); // onMounted getConfig
  await flushPromises();

  await wrapper.find('[data-testid="anki-sync-btn"]').trigger("click");
  await flushPromises();
  await vi.advanceTimersByTimeAsync(1000);
  await flushPromises();
  expect(wrapper.find('[data-testid="anki-deck-tree"]').exists()).toBe(true);
  return wrapper;
}

function mountPanel() {
  return mount(AnkiPanel);
}

describe("AnkiPanel — credential status", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(getConfig).mockResolvedValue(ANKI_CONFIG);
  });

  it("shows configured credentials with username", async () => {
    const wrapper = await mountPanel();
    await flushPromises();

    const row = wrapper.find('[data-testid="anki-credentials"]');
    expect(row.text()).toContain("凭据已配置");
    expect(row.text()).toContain("parent");
  });

  it("shows clear hint when credentials are missing", async () => {
    vi.mocked(getConfig).mockResolvedValue(NO_CREDENTIALS_CONFIG);
    const wrapper = await mountPanel();
    await flushPromises();

    expect(wrapper.find('[data-testid="anki-credentials"]').text()).toContain("未配置 AnkiWeb 凭据");
  });
});

describe("AnkiPanel — sync flow", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers();
    vi.mocked(getConfig).mockResolvedValue(ANKI_CONFIG);
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("clicking sync triggers API, polls until success, then shows deck tree with card counts", async () => {
    vi.mocked(triggerAnkiSync).mockResolvedValue(undefined);
    vi.mocked(getAnkiSyncStatus)
      .mockResolvedValueOnce({ state: "syncing", error: null })
      .mockResolvedValueOnce({ state: "success", error: null });
    vi.mocked(getAnkiDecks).mockResolvedValue(FAKE_DECKS);

    const wrapper = mountPanel();
    await vi.runOnlyPendingTimersAsync(); // onMounted getConfig
    await flushPromises();

    await wrapper.find('[data-testid="anki-sync-btn"]').trigger("click");
    await flushPromises();
    expect(triggerAnkiSync).toHaveBeenCalledOnce();

    // Still syncing on first poll.
    await vi.advanceTimersByTimeAsync(1000);
    await flushPromises();
    expect(wrapper.find('[data-testid="anki-state-syncing"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="anki-deck-tree"]').exists()).toBe(false);

    // Success on second poll → polling stops, deck tree rendered.
    await vi.advanceTimersByTimeAsync(1000);
    await flushPromises();
    expect(wrapper.find('[data-testid="anki-state-success"]').exists()).toBe(true);

    const tree = wrapper.find('[data-testid="anki-deck-tree"]');
    expect(tree.exists()).toBe(true);
    const rows = tree.findAll(".anki-deck-row");
    expect(rows).toHaveLength(2);
    expect(rows[0].text()).toContain("默认");
    expect(rows[0].text()).toContain("3");
    expect(rows[1].text()).toContain("子牌组");
    expect(rows[1].text()).toContain("5");

    // Polling stopped — no further status calls.
    const calls = vi.mocked(getAnkiSyncStatus).mock.calls.length;
    await vi.advanceTimersByTimeAsync(3000);
    await flushPromises();
    expect(vi.mocked(getAnkiSyncStatus).mock.calls.length).toBe(calls);
  });

  it("shows the specific error when sync fails", async () => {
    vi.mocked(triggerAnkiSync).mockResolvedValue(undefined);
    vi.mocked(getAnkiSyncStatus).mockResolvedValue({
      state: "error",
      error: "wrong password",
    });

    const wrapper = mountPanel();
    await vi.runOnlyPendingTimersAsync();
    await flushPromises();

    await wrapper.find('[data-testid="anki-sync-btn"]').trigger("click");
    await flushPromises();
    await vi.advanceTimersByTimeAsync(1000);
    await flushPromises();

    expect(wrapper.find('[data-testid="anki-state-error"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="anki-sync-error"]').text()).toContain("wrong password");
    expect(wrapper.find('[data-testid="anki-deck-tree"]').exists()).toBe(false);
  });

  it("surfaces trigger error (e.g. missing credentials) via error event", async () => {
    vi.mocked(triggerAnkiSync).mockRejectedValue(new Error("未配置 AnkiWeb 凭据，请先在设置页填写用户名和密码"));

    const wrapper = mountPanel();
    await vi.runOnlyPendingTimersAsync();
    await flushPromises();

    await wrapper.find('[data-testid="anki-sync-btn"]').trigger("click");
    await flushPromises();

    expect(wrapper.emitted("error")).toBeTruthy();
    expect(wrapper.emitted("error")![0][0]).toContain("未配置 AnkiWeb 凭据");
  });

  it("clears token on Invalid token error during polling", async () => {
    vi.mocked(triggerAnkiSync).mockResolvedValue(undefined);
    vi.mocked(getAnkiSyncStatus).mockRejectedValue(new Error("Invalid token"));

    const wrapper = mountPanel();
    await vi.runOnlyPendingTimersAsync();
    await flushPromises();

    await wrapper.find('[data-testid="anki-sync-btn"]').trigger("click");
    await flushPromises();
    await vi.advanceTimersByTimeAsync(1000);
    await flushPromises();

    expect(clearToken).toHaveBeenCalled();
  });
});

describe("AnkiPanel — deck import", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers();
    vi.mocked(getConfig).mockResolvedValue(ANKI_CONFIG);
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("import button opens config form with suggested defaults prefilled", async () => {
    vi.mocked(getImportPreview).mockResolvedValue(FAKE_PREVIEW);

    const wrapper = await mountWithDecks();
    await wrapper.find('[data-testid="anki-import-默认"]').trigger("click");
    await flushPromises();

    expect(getImportPreview).toHaveBeenCalledWith("默认");

    const form = wrapper.find('[data-testid="anki-import-form"]');
    expect(form.exists()).toBe(true);
    expect(form.text()).toContain("默认");
    expect(form.text()).toContain("中文句子");

    // Heuristic defaults prefilled into the selects.
    const typingZw = form.find('[data-testid="anki-typing-中文句子"]').element as HTMLSelectElement;
    expect(typingZw.value).toBe("句子");
    const captionZw = form.find('[data-testid="anki-caption-中文句子"]').element as HTMLSelectElement;
    expect(captionZw.value).toBe("题目");

    // Model without a caption match → "无" (empty value).
    const captionDc = form.find('[data-testid="anki-caption-单词卡"]').element as HTMLSelectElement;
    expect(captionDc.value).toBe("");
  });

  it("submit calls importDeck with the form config and shows success", async () => {
    vi.mocked(getImportPreview).mockResolvedValue(FAKE_PREVIEW);
    vi.mocked(importDeck).mockResolvedValue(FAKE_IMPORTED_MATERIAL);

    const wrapper = await mountWithDecks();
    await wrapper.find('[data-testid="anki-import-默认"]').trigger("click");
    await flushPromises();

    // Change 单词卡's typing field to "Back" and give it no caption.
    await wrapper.find('[data-testid="anki-typing-单词卡"]').setValue("Back");

    await wrapper.find('[data-testid="anki-import-submit"]').trigger("click");
    await flushPromises();

    expect(importDeck).toHaveBeenCalledWith("默认", {
      中文句子: { typingField: "句子", captionField: "题目" },
      单词卡: { typingField: "Back", captionField: null },
    });

    const success = wrapper.find('[data-testid="anki-import-success"]');
    expect(success.exists()).toBe(true);
    expect(success.text()).toContain("已导入");
    expect(success.text()).toContain("默认");
    // Form closed after success.
    expect(wrapper.find('[data-testid="anki-import-form"]').exists()).toBe(false);
    // Parent gets notified to refresh the material list.
    expect(wrapper.emitted("imported")).toBeTruthy();
  });

  it("import failure shows the error inside the panel", async () => {
    vi.mocked(getImportPreview).mockResolvedValue(FAKE_PREVIEW);
    vi.mocked(importDeck).mockRejectedValue(new Error("没有可导入的卡片"));

    const wrapper = await mountWithDecks();
    await wrapper.find('[data-testid="anki-import-默认"]').trigger("click");
    await flushPromises();

    await wrapper.find('[data-testid="anki-import-submit"]').trigger("click");
    await flushPromises();

    const err = wrapper.find('[data-testid="anki-import-error"]');
    expect(err.exists()).toBe(true);
    expect(err.text()).toContain("没有可导入的卡片");
    expect(wrapper.emitted("imported")).toBeFalsy();
  });

  it("cancel closes the import form", async () => {
    vi.mocked(getImportPreview).mockResolvedValue(FAKE_PREVIEW);

    const wrapper = await mountWithDecks();
    await wrapper.find('[data-testid="anki-import-默认"]').trigger("click");
    await flushPromises();
    expect(wrapper.find('[data-testid="anki-import-form"]').exists()).toBe(true);

    await wrapper.find('[data-testid="anki-import-cancel"]').trigger("click");
    await flushPromises();
    expect(wrapper.find('[data-testid="anki-import-form"]').exists()).toBe(false);
    expect(importDeck).not.toHaveBeenCalled();
  });
});

describe("AnkiPanel — resync (AK-06)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers();
    vi.mocked(getConfig).mockResolvedValue(ANKI_CONFIG);
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("shows change summary after successful resync and emits changed", async () => {
    vi.mocked(resyncAnki).mockResolvedValue({
      updated: ["默认"],
      added: 5,
      changed: 2,
      removed: 1,
      skipped: [],
    });

    const wrapper = await mountWithDecks();
    await wrapper.find('[data-testid="anki-resync-btn"]').trigger("click");
    await flushPromises();

    expect(resyncAnki).toHaveBeenCalledOnce();
    const summary = wrapper.find('[data-testid="anki-resync-summary"]');
    expect(summary.exists()).toBe(true);
    expect(summary.text()).toContain("新增 5");
    expect(summary.text()).toContain("更新 2");
    expect(summary.text()).toContain("删除 1");
    // Parent notified to refresh the material list.
    expect(wrapper.emitted("changed")).toBeTruthy();
  });

  it("shows no-change message when nothing differs", async () => {
    vi.mocked(resyncAnki).mockResolvedValue({
      updated: [],
      added: 0,
      changed: 0,
      removed: 0,
      skipped: [],
    });

    const wrapper = await mountWithDecks();
    await wrapper.find('[data-testid="anki-resync-btn"]').trigger("click");
    await flushPromises();

    expect(wrapper.find('[data-testid="anki-resync-summary"]').text()).toContain("内容无变化");
  });

  it("mentions skipped decks whose upstream deck vanished", async () => {
    vi.mocked(resyncAnki).mockResolvedValue({
      updated: [],
      added: 0,
      changed: 0,
      removed: 0,
      skipped: ["英语"],
    });

    const wrapper = await mountWithDecks();
    await wrapper.find('[data-testid="anki-resync-btn"]').trigger("click");
    await flushPromises();

    const summary = wrapper.find('[data-testid="anki-resync-summary"]');
    expect(summary.text()).toContain("跳过");
    expect(summary.text()).toContain("英语");
  });

  it("shows the error inside the panel when resync fails", async () => {
    vi.mocked(resyncAnki).mockRejectedValue(new Error("尚未同步，请先点击“立即同步”"));

    const wrapper = await mountWithDecks();
    await wrapper.find('[data-testid="anki-resync-btn"]').trigger("click");
    await flushPromises();

    expect(wrapper.find('[data-testid="anki-resync-summary"]').exists()).toBe(false);
    const err = wrapper.find('[data-testid="anki-resync-error"]');
    expect(err.exists()).toBe(true);
    expect(err.text()).toContain("尚未同步");
    expect(wrapper.emitted("changed")).toBeFalsy();
  });
});

describe("AnkiPanel — deck visibility checkbox (AK-07)", () => {
  const IMPORTED_MATERIAL: Material = {
    id: "anki1",
    title: "默认",
    content: "",
    tags: [],
    segments: [{ type: "text", content: "今天天气很好。" }],
    source: "anki",
    deckId: 1,
    fieldConfig: {},
  };

  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers();
    vi.mocked(getConfig).mockResolvedValue(ANKI_CONFIG);
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("imported decks show a checked checkbox; unchecking calls select with false", async () => {
    const wrapper = await mountWithDecks([IMPORTED_MATERIAL]);

    const checkbox = wrapper.find('[data-testid="anki-select-默认"]');
    expect(checkbox.exists()).toBe(true);
    expect((checkbox.element as HTMLInputElement).checked).toBe(true);

    await checkbox.setValue(false);
    await flushPromises();

    expect(selectAnkiDeck).toHaveBeenCalledWith("默认", false);
    expect(wrapper.emitted("changed")).toBeTruthy();
  });

  it("checking a hidden deck calls select with true", async () => {
    const hidden: Material = { ...IMPORTED_MATERIAL, visible: false };
    const wrapper = await mountWithDecks([hidden]);

    const checkbox = wrapper.find('[data-testid="anki-select-默认"]');
    expect((checkbox.element as HTMLInputElement).checked).toBe(false);

    await checkbox.setValue(true);
    await flushPromises();

    expect(selectAnkiDeck).toHaveBeenCalledWith("默认", true);
    expect(wrapper.emitted("changed")).toBeTruthy();
  });

  it("decks without an imported material render no checkbox", async () => {
    const wrapper = await mountWithDecks([IMPORTED_MATERIAL]);

    expect(wrapper.find('[data-testid="anki-select-默认"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="anki-select-默认::子牌组"]').exists()).toBe(false);
    expect(selectAnkiDeck).not.toHaveBeenCalled();
  });

  it("failed select reverts the checkbox and reports via error event", async () => {
    vi.mocked(selectAnkiDeck).mockRejectedValue(new Error("更新失败"));

    const wrapper = await mountWithDecks([IMPORTED_MATERIAL]);
    await wrapper.find('[data-testid="anki-select-默认"]').setValue(false);
    await flushPromises();

    expect(wrapper.emitted("changed")).toBeFalsy();
    expect(wrapper.emitted("error")).toBeTruthy();
    const checkbox = wrapper.find('[data-testid="anki-select-默认"]');
    expect((checkbox.element as HTMLInputElement).checked).toBe(true);
  });
});
