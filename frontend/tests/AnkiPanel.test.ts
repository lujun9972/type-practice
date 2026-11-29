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
  getAnkiSearchPreview: vi.fn(),
  saveAnkiSearchMaterial: vi.fn(),
  updateAnkiSearchMaterial: vi.fn(),
  deleteAnkiSearchMaterial: vi.fn(),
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
  getAnkiSearchPreview,
  saveAnkiSearchMaterial,
  updateAnkiSearchMaterial,
  deleteAnkiSearchMaterial,
  type AnkiSearchMaterial,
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
  { deckId: 1, name: "00.古诗词", cardCount: 30 },
  { deckId: 2, name: "默认::子牌组", cardCount: 5 },
];

const SEARCH_PREVIEW = {
  matchCount: 12,
  samples: [
    {
      modelName: "中文句子",
      fields: { 题目: "静夜思", 句子: "床前明月光" },
    },
    {
      modelName: "中文句子",
      fields: { 题目: "春晓", 句子: "春眠不觉晓" },
    },
    {
      modelName: "中文句子",
      fields: { 题目: "悯农", 句子: "锄禾日当午" },
    },
  ],
  suggestedFieldConfig: [
    {
      modelName: "中文句子",
      fieldNames: ["题目", "句子", "拼音注音"],
      suggestedTypingField: "句子",
      suggestedCaptionField: "题目",
    },
  ],
};

const EMPTY_PREVIEW = {
  matchCount: 0,
  samples: [],
  suggestedFieldConfig: [],
};

/** A saved search material as returned by the backend (ADR 0004 shape). */
const SEARCH_MATERIAL_RAW: AnkiSearchMaterial = {
  id: "sm1",
  title: "古诗词新卡",
  query: "deck:00.古诗词 is:new",
  source: "anki-search",
  visible: true,
  drawCount: 20,
  fieldConfig: { 中文句子: { typingField: "句子", captionField: "题目" } },
  tags: [],
};
/** Same fixture as the panel receives it (Material[] prop). */
const SEARCH_MATERIAL = SEARCH_MATERIAL_RAW as unknown as Material;

function mountPanel(materials: Material[] = []) {
  return mount(AnkiPanel, { props: { materials } });
}

/** Mount and settle onMounted (getConfig) under fake timers. */
async function mountSettled(materials: Material[] = []) {
  const wrapper = mountPanel(materials);
  await vi.runOnlyPendingTimersAsync(); // onMounted getConfig
  await flushPromises();
  return wrapper;
}

/** Type a query and advance past the debounce window (400ms). */
async function typeQuery(wrapper: ReturnType<typeof mount>, query: string) {
  await wrapper.find('[data-testid="search-input"]').setValue(query);
  await flushPromises(); // let the watch fire and arm the debounce timer
  await vi.advanceTimersByTimeAsync(400);
  await flushPromises();
}

describe("AnkiPanel — credential status", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers();
    vi.mocked(getConfig).mockResolvedValue(ANKI_CONFIG);
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("shows configured credentials with username", async () => {
    const wrapper = await mountSettled();

    const row = wrapper.find('[data-testid="anki-credentials"]');
    expect(row.text()).toContain("凭据已配置");
    expect(row.text()).toContain("parent");
  });

  it("shows clear hint when credentials are missing", async () => {
    vi.mocked(getConfig).mockResolvedValue(NO_CREDENTIALS_CONFIG);
    const wrapper = await mountSettled();

    expect(wrapper.find('[data-testid="anki-credentials"]').text()).toContain(
      "未配置 AnkiWeb 凭据",
    );
  });
});

describe("AnkiPanel — sync flow (kept from deck era)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers();
    vi.mocked(getConfig).mockResolvedValue(ANKI_CONFIG);
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("clicking sync triggers API, polls until success, then stops polling", async () => {
    vi.mocked(triggerAnkiSync).mockResolvedValue(undefined);
    vi.mocked(getAnkiSyncStatus)
      .mockResolvedValueOnce({ state: "syncing", error: null })
      .mockResolvedValueOnce({ state: "success", error: null });

    const wrapper = await mountSettled();

    await wrapper.find('[data-testid="anki-sync-btn"]').trigger("click");
    await flushPromises();
    expect(triggerAnkiSync).toHaveBeenCalledOnce();

    // Still syncing on first poll.
    await vi.advanceTimersByTimeAsync(1000);
    await flushPromises();
    expect(wrapper.find('[data-testid="anki-state-syncing"]').exists()).toBe(
      true,
    );

    // Success on second poll → polling stops.
    await vi.advanceTimersByTimeAsync(1000);
    await flushPromises();
    expect(wrapper.find('[data-testid="anki-state-success"]').exists()).toBe(
      true,
    );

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

    const wrapper = await mountSettled();
    await wrapper.find('[data-testid="anki-sync-btn"]').trigger("click");
    await flushPromises();
    await vi.advanceTimersByTimeAsync(1000);
    await flushPromises();

    expect(wrapper.find('[data-testid="anki-state-error"]').exists()).toBe(
      true,
    );
    expect(wrapper.find('[data-testid="anki-sync-error"]').text()).toContain(
      "wrong password",
    );
  });

  it("surfaces trigger error (e.g. missing credentials) via error event", async () => {
    vi.mocked(triggerAnkiSync).mockRejectedValue(
      new Error("未配置 AnkiWeb 凭据，请先在设置页填写用户名和密码"),
    );

    const wrapper = await mountSettled();
    await wrapper.find('[data-testid="anki-sync-btn"]').trigger("click");
    await flushPromises();

    expect(wrapper.emitted("error")).toBeTruthy();
    expect(wrapper.emitted("error")![0][0]).toContain("未配置 AnkiWeb 凭据");
  });

  it("clears token on Invalid token error during polling", async () => {
    vi.mocked(triggerAnkiSync).mockResolvedValue(undefined);
    vi.mocked(getAnkiSyncStatus).mockRejectedValue(new Error("Invalid token"));

    const wrapper = await mountSettled();
    await wrapper.find('[data-testid="anki-sync-btn"]').trigger("click");
    await flushPromises();
    await vi.advanceTimersByTimeAsync(1000);
    await flushPromises();

    expect(clearToken).toHaveBeenCalled();
  });
});

describe("AnkiPanel — debounced live preview", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers();
    vi.mocked(getConfig).mockResolvedValue(ANKI_CONFIG);
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("previews only after typing pauses for the debounce window", async () => {
    vi.mocked(getAnkiSearchPreview).mockResolvedValue(SEARCH_PREVIEW);
    const wrapper = await mountSettled();

    await wrapper.find('[data-testid="search-input"]').setValue("deck:00.古诗词");
    await flushPromises();
    await vi.advanceTimersByTimeAsync(200); // mid-debounce
    await flushPromises();
    expect(getAnkiSearchPreview).not.toHaveBeenCalled();

    // Keep typing → debounce timer restarts.
    await wrapper
      .find('[data-testid="search-input"]')
      .setValue("deck:00.古诗词 is:new");
    await flushPromises();
    await vi.advanceTimersByTimeAsync(400);
    await flushPromises();

    expect(getAnkiSearchPreview).toHaveBeenCalledTimes(1);
    expect(getAnkiSearchPreview).toHaveBeenCalledWith("deck:00.古诗词 is:new");

    const preview = wrapper.find('[data-testid="search-preview"]');
    expect(preview.exists()).toBe(true);
    // matchCount is a NOTE count — UI must say 「条」, not 「张卡」.
    expect(wrapper.find('[data-testid="search-preview-count"]').text()).toContain(
      "命中 12 条",
    );
    // Samples render model name + field contents.
    expect(preview.text()).toContain("中文句子");
    expect(preview.text()).toContain("床前明月光");
    expect(preview.findAll('[data-testid^="search-preview-sample-"]')).toHaveLength(
      3,
    );
  });

  it("clears the preview when the input is emptied and fires no further preview", async () => {
    vi.mocked(getAnkiSearchPreview).mockResolvedValue(SEARCH_PREVIEW);
    const wrapper = await mountSettled();

    await typeQuery(wrapper, "deck:00.古诗词");
    expect(wrapper.find('[data-testid="search-preview"]').exists()).toBe(true);
    const callsAfterTyping = vi.mocked(getAnkiSearchPreview).mock.calls.length;

    await wrapper.find('[data-testid="search-input"]').setValue("   ");
    await flushPromises();
    await vi.advanceTimersByTimeAsync(500);
    await flushPromises();

    expect(wrapper.find('[data-testid="search-preview"]').exists()).toBe(false);
    expect(vi.mocked(getAnkiSearchPreview).mock.calls.length).toBe(
      callsAfterTyping,
    );
  });

  it("does not preview after unmount (timer cleanup)", async () => {
    vi.mocked(getAnkiSearchPreview).mockResolvedValue(SEARCH_PREVIEW);
    const wrapper = await mountSettled();

    await wrapper.find('[data-testid="search-input"]').setValue("deck:00.古诗词");
    await flushPromises();
    wrapper.unmount();

    await vi.advanceTimersByTimeAsync(500);
    await flushPromises();
    expect(getAnkiSearchPreview).not.toHaveBeenCalled();
  });

  it("shows the backend error (invalid query) inside the preview area", async () => {
    vi.mocked(getAnkiSearchPreview).mockRejectedValue(
      new Error("搜索串无效：garbage"),
    );
    const wrapper = await mountSettled();

    await typeQuery(wrapper, "garbage");
    expect(wrapper.find('[data-testid="search-preview-error"]').text()).toContain(
      "搜索串无效：garbage",
    );
    expect(wrapper.find('[data-testid="search-preview"]').exists()).toBe(false);
  });

  it("shows 0 matches without a save button", async () => {
    vi.mocked(getAnkiSearchPreview).mockResolvedValue(EMPTY_PREVIEW);
    const wrapper = await mountSettled();

    await typeQuery(wrapper, "deck:不存在");
    expect(wrapper.find('[data-testid="search-preview-count"]').text()).toContain(
      "命中 0 条",
    );
    expect(
      wrapper.find('[data-testid="save-material-btn"]').exists(),
    ).toBe(false);
  });
});

describe("AnkiPanel — query templates", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers();
    vi.mocked(getConfig).mockResolvedValue(ANKI_CONFIG);
    vi.mocked(getAnkiSearchPreview).mockResolvedValue(SEARCH_PREVIEW);
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  async function pickDeck(wrapper: ReturnType<typeof mount>, deck: string) {
    // Deck list lazy-loads on first interaction with the selector.
    await wrapper
      .find('[data-testid="search-template-select"]')
      .trigger("focus");
    await flushPromises();
    await wrapper.find('[data-testid="search-template-select"]').setValue(deck);
  }

  it("deck selector lazy-loads decks on focus", async () => {
    vi.mocked(getAnkiDecks).mockResolvedValue(FAKE_DECKS);
    const wrapper = await mountSettled();

    expect(getAnkiDecks).not.toHaveBeenCalled();
    await pickDeck(wrapper, "00.古诗词");
    expect(getAnkiDecks).toHaveBeenCalledTimes(1);

    const select = wrapper.find(
      '[data-testid="search-template-select"]',
    ).element as HTMLSelectElement;
    expect(select.options).toHaveLength(3); // disabled placeholder + 2 decks
    expect(select.value).toBe("00.古诗词");
  });

  it("template buttons fill the input with the deck:... framework", async () => {
    vi.mocked(getAnkiDecks).mockResolvedValue(FAKE_DECKS);
    const wrapper = await mountSettled();
    await pickDeck(wrapper, "00.古诗词");

    const input = () =>
      wrapper.find('[data-testid="search-input"]')
        .element as HTMLInputElement;

    await wrapper.find('[data-testid="search-template-new"]').trigger("click");
    expect(input().value).toBe('deck:"00.古诗词" is:new');

    await wrapper.find('[data-testid="search-template-due"]').trigger("click");
    expect(input().value).toBe('deck:"00.古诗词" is:due');

    await wrapper.find('[data-testid="search-template-all"]').trigger("click");
    expect(input().value).toBe('deck:"00.古诗词"');
  });

  it("template buttons are disabled until a deck is picked", async () => {
    vi.mocked(getAnkiDecks).mockResolvedValue(FAKE_DECKS);
    const wrapper = await mountSettled();

    expect(
      wrapper.find('[data-testid="search-template-new"]').attributes("disabled"),
    ).toBeDefined();
  });

  it("a filled template triggers the debounced preview", async () => {
    vi.mocked(getAnkiDecks).mockResolvedValue(FAKE_DECKS);
    const wrapper = await mountSettled();
    await pickDeck(wrapper, "00.古诗词");
    await wrapper.find('[data-testid="search-template-new"]').trigger("click");
    await flushPromises();
    await vi.advanceTimersByTimeAsync(400);
    await flushPromises();

    expect(getAnkiSearchPreview).toHaveBeenCalledWith('deck:"00.古诗词" is:new');
  });

  it("deck load failure keeps the input usable (hint, no crash)", async () => {
    vi.mocked(getAnkiDecks).mockRejectedValue(
      new Error("尚未同步，请先点击“立即同步”"),
    );
    const wrapper = await mountSettled();
    await wrapper
      .find('[data-testid="search-template-select"]')
      .trigger("focus");
    await flushPromises();

    expect(
      wrapper.find('[data-testid="search-template-hint"]').text(),
    ).toContain("未同步");
    // Buttons stay disabled (no deck chosen), panel intact.
    expect(
      wrapper.find('[data-testid="search-template-new"]').attributes("disabled"),
    ).toBeDefined();
    expect(wrapper.find('[data-testid="anki-panel"]').exists()).toBe(true);
  });
});

describe("AnkiPanel — save flow", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers();
    vi.mocked(getConfig).mockResolvedValue(ANKI_CONFIG);
    vi.mocked(getAnkiSearchPreview).mockResolvedValue(SEARCH_PREVIEW);
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("preview confirmation opens the form with heuristic prefill", async () => {
    const wrapper = await mountSettled();
    await typeQuery(wrapper, "deck:00.古诗词 is:new");

    await wrapper.find('[data-testid="save-material-btn"]').trigger("click");
    await flushPromises();

    const form = wrapper.find('[data-testid="save-form"]');
    expect(form.exists()).toBe(true);
    expect(form.text()).toContain("中文句子");

    // Heuristic defaults prefilled from suggestedFieldConfig.
    const typing = form.find(
      '[data-testid="save-typing-中文句子"]',
    ).element as HTMLSelectElement;
    expect(typing.value).toBe("句子");
    const caption = form.find(
      '[data-testid="save-caption-中文句子"]',
    ).element as HTMLSelectElement;
    expect(caption.value).toBe("题目");

    // drawCount defaults to 20.
    const draw = form.find(
      '[data-testid="save-draw-count"]',
    ).element as HTMLInputElement;
    expect(draw.value).toBe("20");
  });

  it("submit posts query/title/drawCount/fieldConfig and emits changed", async () => {
    vi.mocked(saveAnkiSearchMaterial).mockResolvedValue({
      ...SEARCH_MATERIAL_RAW,
      drawCount: 5,
    });

    const wrapper = await mountSettled();
    await typeQuery(wrapper, "deck:00.古诗词 is:new");
    await wrapper.find('[data-testid="save-material-btn"]').trigger("click");
    await flushPromises();

    const form = wrapper.find('[data-testid="save-form"]');
    await form.find('[data-testid="save-title"]').setValue("KET 每日新卡");
    await form.find('[data-testid="save-draw-count"]').setValue("5");

    await form.find('[data-testid="save-submit"]').trigger("click");
    await flushPromises();

    expect(saveAnkiSearchMaterial).toHaveBeenCalledWith({
      query: "deck:00.古诗词 is:new",
      title: "KET 每日新卡",
      drawCount: 5,
      fieldConfig: {
        中文句子: { typingField: "句子", captionField: "题目" },
      },
    });
    expect(wrapper.emitted("changed")).toBeTruthy();
    // Form closes after success; success notice shows.
    expect(wrapper.find('[data-testid="save-form"]').exists()).toBe(false);
    expect(wrapper.find('[data-testid="save-success"]').text()).toContain(
      "已保存",
    );
  });

  it("omits title from the payload when left empty (backend defaults to query)", async () => {
    vi.mocked(saveAnkiSearchMaterial).mockResolvedValue(SEARCH_MATERIAL_RAW);
    const wrapper = await mountSettled();
    await typeQuery(wrapper, "deck:00.古诗词 is:new");
    await wrapper.find('[data-testid="save-material-btn"]').trigger("click");
    await flushPromises();

    await wrapper.find('[data-testid="save-submit"]').trigger("click");
    await flushPromises();

    expect(saveAnkiSearchMaterial).toHaveBeenCalledWith({
      query: "deck:00.古诗词 is:new",
      drawCount: 20,
      fieldConfig: {
        中文句子: { typingField: "句子", captionField: "题目" },
      },
    });
  });

  it("save failure shows the error inside the form and does not emit changed", async () => {
    vi.mocked(saveAnkiSearchMaterial).mockRejectedValue(
      new Error("搜索串无匹配卡片：deck:00.古诗词 is:new"),
    );
    const wrapper = await mountSettled();
    await typeQuery(wrapper, "deck:00.古诗词 is:new");
    await wrapper.find('[data-testid="save-material-btn"]').trigger("click");
    await flushPromises();

    await wrapper.find('[data-testid="save-submit"]').trigger("click");
    await flushPromises();

    expect(wrapper.find('[data-testid="save-error"]').text()).toContain(
      "搜索串无匹配卡片",
    );
    expect(wrapper.emitted("changed")).toBeFalsy();
    // Form stays open for correction.
    expect(wrapper.find('[data-testid="save-form"]').exists()).toBe(true);
  });

  it("cancel closes the form without saving", async () => {
    const wrapper = await mountSettled();
    await typeQuery(wrapper, "deck:00.古诗词 is:new");
    await wrapper.find('[data-testid="save-material-btn"]').trigger("click");
    await flushPromises();

    await wrapper.find('[data-testid="save-cancel"]').trigger("click");
    await flushPromises();

    expect(wrapper.find('[data-testid="save-form"]').exists()).toBe(false);
    expect(saveAnkiSearchMaterial).not.toHaveBeenCalled();
  });
});

describe("AnkiPanel — saved material list", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers();
    vi.mocked(getConfig).mockResolvedValue(ANKI_CONFIG);
    vi.mocked(getAnkiSearchPreview).mockResolvedValue(SEARCH_PREVIEW);
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("renders rows with title/query/drawCount and a match-count fetched via preview", async () => {
    const wrapper = await mountSettled([SEARCH_MATERIAL]);
    await flushPromises();

    // Match size comes from a preview call per saved material.
    expect(getAnkiSearchPreview).toHaveBeenCalledWith("deck:00.古诗词 is:new");

    const row = wrapper.find('[data-testid="search-material-row-sm1"]');
    expect(row.exists()).toBe(true);
    expect(row.text()).toContain("古诗词新卡");
    expect(row.text()).toContain("deck:00.古诗词 is:new");
    expect(row.text()).toContain("20");
    expect(wrapper.find('[data-testid="material-match-sm1"]').text()).toContain(
      "命中 12 条",
    );
  });

  it("shows — when the match-count preview fails (e.g. unsynced)", async () => {
    vi.mocked(getAnkiSearchPreview).mockRejectedValue(
      new Error("尚未同步，请先点击“立即同步”"),
    );
    const wrapper = await mountSettled([SEARCH_MATERIAL]);
    await flushPromises();

    expect(wrapper.find('[data-testid="material-match-sm1"]').text()).toContain(
      "—",
    );
    // The error is per-row, not a panel-level error event.
    expect(wrapper.emitted("error")).toBeFalsy();
  });

  it("shows an empty hint when no search materials exist", async () => {
    const wrapper = await mountSettled([]);
    await flushPromises();

    expect(
      wrapper.find('[data-testid="search-material-empty"]').exists(),
    ).toBe(true);
    expect(
      wrapper.find('[data-testid="search-material-list"]').exists(),
    ).toBe(false);
  });

  it("visibility toggle PUTs visible:false and emits changed", async () => {
    const wrapper = await mountSettled([SEARCH_MATERIAL]);
    await flushPromises();

    const checkbox = wrapper.find('[data-testid="material-visible-sm1"]');
    expect((checkbox.element as HTMLInputElement).checked).toBe(true);

    await checkbox.setValue(false);
    await flushPromises();

    expect(updateAnkiSearchMaterial).toHaveBeenCalledWith("sm1", {
      visible: false,
    });
    expect(wrapper.emitted("changed")).toBeTruthy();
  });

  it("failed visibility toggle reverts the checkbox and reports via error event", async () => {
    vi.mocked(updateAnkiSearchMaterial).mockRejectedValue(new Error("更新失败"));
    const wrapper = await mountSettled([SEARCH_MATERIAL]);
    await flushPromises();

    await wrapper
      .find('[data-testid="material-visible-sm1"]')
      .setValue(false);
    await flushPromises();

    expect(wrapper.emitted("changed")).toBeFalsy();
    expect(wrapper.emitted("error")).toBeTruthy();
    const checkbox = wrapper.find(
      '[data-testid="material-visible-sm1"]',
    ).element as HTMLInputElement;
    expect(checkbox.checked).toBe(true);
  });

  it("delete requires inline confirmation; confirm DELETEs and emits changed", async () => {
    vi.mocked(deleteAnkiSearchMaterial).mockResolvedValue(undefined);
    const wrapper = await mountSettled([SEARCH_MATERIAL]);
    await flushPromises();

    // First click only arms the confirmation.
    await wrapper
      .find('[data-testid="material-delete-sm1"]')
      .trigger("click");
    await flushPromises();
    expect(deleteAnkiSearchMaterial).not.toHaveBeenCalled();
    expect(
      wrapper.find('[data-testid="material-confirm-delete-sm1"]').exists(),
    ).toBe(true);

    // Cancel disarms without deleting.
    await wrapper
      .find('[data-testid="material-cancel-delete-sm1"]')
      .trigger("click");
    await flushPromises();
    expect(deleteAnkiSearchMaterial).not.toHaveBeenCalled();

    // Arm again, then confirm.
    await wrapper
      .find('[data-testid="material-delete-sm1"]')
      .trigger("click");
    await flushPromises();
    await wrapper
      .find('[data-testid="material-confirm-delete-sm1"]')
      .trigger("click");
    await flushPromises();

    expect(deleteAnkiSearchMaterial).toHaveBeenCalledWith("sm1");
    expect(wrapper.emitted("changed")).toBeTruthy();
  });

  it("failed delete reports via error event and does not emit changed", async () => {
    vi.mocked(deleteAnkiSearchMaterial).mockRejectedValue(
      new Error("删除失败"),
    );
    const wrapper = await mountSettled([SEARCH_MATERIAL]);
    await flushPromises();

    await wrapper.find('[data-testid="material-delete-sm1"]').trigger("click");
    await flushPromises();
    await wrapper
      .find('[data-testid="material-confirm-delete-sm1"]')
      .trigger("click");
    await flushPromises();

    expect(wrapper.emitted("changed")).toBeFalsy();
    expect(wrapper.emitted("error")).toBeTruthy();
  });
});

describe("AnkiPanel — edit existing material", () => {
  const EDIT_MATERIAL_RAW: AnkiSearchMaterial = {
    id: "sm1",
    title: "古诗词新卡",
    query: "deck:00.古诗词 is:new",
    source: "anki-search",
    visible: true,
    drawCount: 7,
    // Stored config deliberately differs from the preview suggestion
    // (句子/题目) — the edit form must keep the stored choice.
    fieldConfig: { 中文句子: { typingField: "题目", captionField: null } },
    tags: [],
  };
  const EDIT_MATERIAL = EDIT_MATERIAL_RAW as unknown as Material;

  beforeEach(() => {
    vi.clearAllMocks();
    vi.useFakeTimers();
    vi.mocked(getConfig).mockResolvedValue(ANKI_CONFIG);
    vi.mocked(getAnkiSearchPreview).mockResolvedValue(SEARCH_PREVIEW);
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("edit fills the input with the stored query and prefills stored values", async () => {
    const wrapper = await mountSettled([EDIT_MATERIAL]);
    await flushPromises();

    await wrapper.find('[data-testid="material-edit-sm1"]').trigger("click");
    await flushPromises();
    await vi.advanceTimersByTimeAsync(400); // debounced preview of the stored query
    await flushPromises();

    const input = wrapper.find(
      '[data-testid="search-input"]',
    ).element as HTMLInputElement;
    expect(input.value).toBe("deck:00.古诗词 is:new");

    const form = wrapper.find('[data-testid="save-form"]');
    expect(form.exists()).toBe(true);
    expect(
      (form.find('[data-testid="save-title"]').element as HTMLInputElement)
        .value,
    ).toBe("古诗词新卡");
    expect(
      (form.find('[data-testid="save-draw-count"]').element as HTMLInputElement)
        .value,
    ).toBe("7");
    // Stored fieldConfig wins over the preview suggestion.
    const typing = form.find(
      '[data-testid="save-typing-中文句子"]',
    ).element as HTMLSelectElement;
    expect(typing.value).toBe("题目");
    const caption = form.find(
      '[data-testid="save-caption-中文句子"]',
    ).element as HTMLSelectElement;
    expect(caption.value).toBe(""); // stored null → 无
  });

  it("editing saves via PUT, not POST", async () => {
    vi.mocked(updateAnkiSearchMaterial).mockResolvedValue(EDIT_MATERIAL_RAW);
    const wrapper = await mountSettled([EDIT_MATERIAL]);
    await flushPromises();

    await wrapper.find('[data-testid="material-edit-sm1"]').trigger("click");
    await flushPromises();
    await vi.advanceTimersByTimeAsync(400);
    await flushPromises();

    const form = wrapper.find('[data-testid="save-form"]');
    await form.find('[data-testid="save-draw-count"]').setValue("9");
    await form.find('[data-testid="save-submit"]').trigger("click");
    await flushPromises();

    expect(updateAnkiSearchMaterial).toHaveBeenCalledWith("sm1", {
      title: "古诗词新卡",
      drawCount: 9,
      fieldConfig: {
        中文句子: { typingField: "题目", captionField: null },
      },
    });
    expect(saveAnkiSearchMaterial).not.toHaveBeenCalled();
    expect(wrapper.emitted("changed")).toBeTruthy();
  });
});
