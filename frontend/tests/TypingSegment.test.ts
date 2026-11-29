import { describe, it, expect } from "vitest";
import { mount } from "@vue/test-utils";
import TypingSegment from "@/components/TypingSegment.vue";

/**
 * Helper: simulate direct input (English, no IME).
 */
function typeDirect(wrapper: ReturnType<typeof mount>, text: string) {
  const input = wrapper.find(".typing-input");
  const el = input.element as HTMLInputElement;
  el.value = text;
  input.trigger("input");
}

/**
 * Helper: simulate IME input (Chinese).
 * Mirrors real browser: compositionstart → input events (ignored) → compositionend.
 */
function typeIME(wrapper: ReturnType<typeof mount>, text: string) {
  const input = wrapper.find(".typing-input");
  const el = input.element as HTMLInputElement;

  // Start composition.
  input.trigger("compositionstart");

  // Intermediate input events (pinyin letters) — should be ignored.
  el.value = "pinyin";
  input.trigger("input");

  // End composition with committed text.
  input.trigger("compositionend", { data: text });

  // Input clears after compositionend.
  el.value = "";
}

describe("TypingSegment", () => {
  it("renders all characters", () => {
    const wrapper = mount(TypingSegment, { props: { text: "abc" } });
    expect(wrapper.findAll(".char")).toHaveLength(3);
  });

  it("marks correct on matching direct input (English)", async () => {
    const wrapper = mount(TypingSegment, { props: { text: "abc" } });
    await typeDirect(wrapper, "a");
    expect(wrapper.findAll(".char")[0].classes()).toContain("correct");
  });

  it("marks incorrect on wrong direct input", async () => {
    const wrapper = mount(TypingSegment, { props: { text: "abc" } });
    await typeDirect(wrapper, "x");
    expect(wrapper.findAll(".char")[0].classes()).toContain("incorrect");
  });

  it("handles backspace", async () => {
    const wrapper = mount(TypingSegment, { props: { text: "abc" } });
    await typeDirect(wrapper, "a");
    await wrapper.find(".typing-input").trigger("keydown", { key: "Backspace" });
    expect(wrapper.findAll(".char")[0].classes()).toContain("pending");
  });

  it("emits complete when all chars correct", async () => {
    const wrapper = mount(TypingSegment, { props: { text: "ab" } });
    await typeDirect(wrapper, "a");
    await typeDirect(wrapper, "b");
    expect(wrapper.emitted("complete")).toBeTruthy();
  });

  it("handles Chinese characters via IME", async () => {
    const wrapper = mount(TypingSegment, { props: { text: "你好" } });
    await typeIME(wrapper, "你");
    expect(wrapper.findAll(".char")[0].classes()).toContain("correct");
  });

  it("handles Chinese punctuation via IME", async () => {
    const wrapper = mount(TypingSegment, { props: { text: "你好。" } });
    await typeIME(wrapper, "你");
    await typeIME(wrapper, "好");
    await typeIME(wrapper, "。");
    const chars = wrapper.findAll(".char");
    expect(chars[0].classes()).toContain("correct");
    expect(chars[1].classes()).toContain("correct");
    expect(chars[2].classes()).toContain("correct");
    expect(wrapper.emitted("complete")).toBeTruthy();
  });

  it("ignores input events during composition", async () => {
    const wrapper = mount(TypingSegment, { props: { text: "你好" } });
    // Type pinyin but don't finish composition.
    const input = wrapper.find(".typing-input");
    const el = input.element as HTMLInputElement;
    input.trigger("compositionstart");
    el.value = "ni";
    input.trigger("input");
    // No chars should be processed yet.
    expect(wrapper.findAll(".char")[0].classes()).toContain("pending");
  });

  it("corrects error via backspace and re-input", async () => {
    const wrapper = mount(TypingSegment, { props: { text: "你好" } });
    await typeIME(wrapper, "你");
    await typeIME(wrapper, "坏");
    expect(wrapper.findAll(".char")[1].classes()).toContain("incorrect");
    await wrapper.find(".typing-input").trigger("keydown", { key: "Backspace" });
    await typeIME(wrapper, "好");
    expect(wrapper.findAll(".char")[1].classes()).toContain("correct");
  });

  it("handles space key correctly", async () => {
    const wrapper = mount(TypingSegment, { props: { text: "a b" } });
    await typeDirect(wrapper, "a");
    // Space via keydown (not input event — browsers don't fire input for space in this setup)
    await wrapper.find(".typing-input").trigger("keydown", { key: " " });
    await typeDirect(wrapper, "b");
    const chars = wrapper.findAll(".char");
    expect(chars[0].classes()).toContain("correct");
    expect(chars[1].classes()).toContain("correct");
    expect(chars[2].classes()).toContain("correct");
    expect(wrapper.emitted("complete")).toBeTruthy();
  });

  it("ignores backspace during IME composition", async () => {
    const wrapper = mount(TypingSegment, { props: { text: "你好" } });
    await typeIME(wrapper, "你");
    // Start new composition
    wrapper.find(".typing-input").trigger("compositionstart");
    // Press backspace during composition — should NOT erase "你"
    await wrapper.find(".typing-input").trigger("keydown", { key: "Backspace" });
    expect(wrapper.findAll(".char")[0].classes()).toContain("correct");
  });
});

describe("TypingSegment — pinyin mode", () => {
  it("shows pinyin annotations above Chinese characters", () => {
    const wrapper = mount(TypingSegment, { props: { text: "你好", mode: "pinyin" } });
    const annotations = wrapper.findAll(".pinyin-annotation");
    expect(annotations.length).toBeGreaterThanOrEqual(2);
  });

  it("types pinyin letters to match Chinese characters", async () => {
    const wrapper = mount(TypingSegment, { props: { text: "你好", mode: "pinyin" } });
    // 你 -> ni, 好 -> hao
    await typeDirect(wrapper, "n");
    await typeDirect(wrapper, "i");
    const chars = wrapper.findAll(".char");
    expect(chars[0].classes()).toContain("correct");
  });

  it("auto-skips punctuation in pinyin mode (shows as correct)", () => {
    const wrapper = mount(TypingSegment, { props: { text: "你好。", mode: "pinyin" } });
    const chars = wrapper.findAll(".char");
    // 。 should be auto-handled and show as correct (green)
    expect(chars[2].classes()).toContain("correct");
  });

  it("emits complete when all pinyin typed correctly", async () => {
    const wrapper = mount(TypingSegment, { props: { text: "你", mode: "pinyin" } });
    // 你 -> ni
    await typeDirect(wrapper, "n");
    await typeDirect(wrapper, "i");
    expect(wrapper.emitted("complete")).toBeTruthy();
  });
});

describe("TypingSegment — caption", () => {
  it("renders caption line above the text when provided", () => {
    const wrapper = mount(TypingSegment, {
      props: { text: "床前明月光", caption: "静夜思·李白" },
    });
    const cap = wrapper.find(".segment-caption");
    expect(cap.exists()).toBe(true);
    expect(cap.text()).toBe("静夜思·李白");
    // 待打文本仍正常渲染
    expect(wrapper.findAll(".char")).toHaveLength(5);
  });

  it("renders no caption element without caption (regression)", () => {
    const wrapper = mount(TypingSegment, { props: { text: "abc" } });
    expect(wrapper.find(".segment-caption").exists()).toBe(false);
  });
});

describe("TypingSegment — pinyin mode with pinyinMap", () => {
  it("annotates mapped char with provided pinyin", () => {
    const wrapper = mount(TypingSegment, {
      props: { text: "还乡", mode: "pinyin", pinyinMap: { "还": "huán" } },
    });
    const annotations = wrapper.findAll(".pinyin-annotation");
    expect(annotations[0].text()).toBe("huán");
  });

  it("accepts mapped pinyin letters to complete", async () => {
    const wrapper = mount(TypingSegment, {
      props: { text: "还", mode: "pinyin", pinyinMap: { "还": "huán" } },
    });
    await typeDirect(wrapper, "huan");
    expect(wrapper.emitted("complete")).toBeTruthy();
  });

  it("regression: without pinyinMap behavior unchanged", async () => {
    const wrapper = mount(TypingSegment, { props: { text: "你", mode: "pinyin" } });
    const annotations = wrapper.findAll(".pinyin-annotation");
    expect(annotations[0].text()).toBe("nǐ"); // pinyin-pro auto annotation
    await typeDirect(wrapper, "ni");
    expect(wrapper.emitted("complete")).toBeTruthy();
  });
});

describe("TypingSegment — exposed result interface", () => {
  it("getResult reports correctChars and accuracy (final metrics)", async () => {
    const wrapper = mount(TypingSegment, { props: { text: "abc" } });
    await typeDirect(wrapper, "ab"); // 2 correct, 1 pending
    expect(wrapper.vm.getResult()).toEqual({ correctChars: 2, accuracy: 67 });
  });

  it("getResult reports zero accuracy before any input", () => {
    const wrapper = mount(TypingSegment, { props: { text: "abc" } });
    expect(wrapper.vm.getResult()).toEqual({ correctChars: 0, accuracy: 0 });
  });

  it("getProgress reports correct/total for live aggregation", async () => {
    const wrapper = mount(TypingSegment, { props: { text: "abc" } });
    await typeDirect(wrapper, "ab");
    expect(wrapper.vm.getProgress()).toEqual({ correct: 2, total: 3 });
  });

  it("pinyin mode dispatches inside — parent needs no mode branch", async () => {
    const wrapper = mount(TypingSegment, {
      props: { text: "你", mode: "pinyin" },
    });
    await typeDirect(wrapper, "ni");
    expect(wrapper.vm.getResult()).toEqual({ correctChars: 1, accuracy: 100 });
  });
});
