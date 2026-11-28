import { describe, it, expect, vi } from "vitest";
import { mount } from "@vue/test-utils";
import TypingSession from "@/components/TypingSession.vue";

const THREE_SEGMENTS = [
  { type: "text", content: "第一段。" },
  { type: "text", content: "第二段。" },
  { type: "text", content: "第三段。" },
];

/**
 * Helper: trigger complete on the n-th visible TypingSegment (0-indexed).
 */
function completeSegment(wrapper: ReturnType<typeof mount>, index: number) {
  const segments = wrapper.findAllComponents({ name: "TypingSegment" });
  segments[index].vm.$emit("complete");
}

describe("TypingSession", () => {
  it("shows only the first segment initially", () => {
    const wrapper = mount(TypingSession, {
      props: { segments: THREE_SEGMENTS },
    });
    const segments = wrapper.findAll(".segment-wrapper");
    expect(segments).toHaveLength(1);
  });

  it("does not emit complete initially", () => {
    const wrapper = mount(TypingSession, {
      props: { segments: THREE_SEGMENTS },
    });
    expect(wrapper.emitted("complete")).toBeFalsy();
  });

  it("unlocks second segment after first is completed", async () => {
    const wrapper = mount(TypingSession, {
      props: { segments: THREE_SEGMENTS },
    });
    await completeSegment(wrapper, 0);
    expect(wrapper.findAll(".segment-wrapper")).toHaveLength(2);
  });

  it("unlocks third segment after second is completed", async () => {
    const wrapper = mount(TypingSession, {
      props: { segments: THREE_SEGMENTS },
    });
    await completeSegment(wrapper, 0);
    await completeSegment(wrapper, 1);
    expect(wrapper.findAll(".segment-wrapper")).toHaveLength(3);
  });

  it("emits complete when last segment is completed", async () => {
    const wrapper = mount(TypingSession, {
      props: { segments: THREE_SEGMENTS },
    });
    await completeSegment(wrapper, 0);
    await completeSegment(wrapper, 1);
    await completeSegment(wrapper, 2);
    expect(wrapper.emitted("complete")).toBeTruthy();
  });

  it("completed segments remain visible", async () => {
    const wrapper = mount(TypingSession, {
      props: { segments: THREE_SEGMENTS },
    });
    await completeSegment(wrapper, 0);
    const wrappers = wrapper.findAll(".segment-wrapper");
    // First segment should still be in DOM.
    expect(wrappers.length).toBeGreaterThanOrEqual(2);
  });

  it("shows hint and skip buttons", () => {
    const wrapper = mount(TypingSession, {
      props: { segments: THREE_SEGMENTS },
    });
    expect(wrapper.find(".btn-hint").exists()).toBe(true);
    expect(wrapper.find(".btn-skip").exists()).toBe(true);
  });

  it("skip button shows remaining count", () => {
    const wrapper = mount(TypingSession, {
      props: { segments: THREE_SEGMENTS, skipLimit: 3 },
    });
    expect(wrapper.find(".btn-skip").text()).toContain("3");
  });

  it("skip skips current segment and unlocks next", async () => {
    const wrapper = mount(TypingSession, {
      props: { segments: THREE_SEGMENTS, skipLimit: 3 },
    });
    await wrapper.find(".btn-skip").trigger("click");
    // First segment skipped, second unlocked.
    expect(wrapper.findAll(".segment-wrapper")).toHaveLength(2);
    // Skip count decreased.
    expect(wrapper.find(".btn-skip").text()).toContain("2");
  });

  it("skip button is disabled when limit reached", async () => {
    const wrapper = mount(TypingSession, {
      props: { segments: THREE_SEGMENTS, skipLimit: 1 },
    });
    await wrapper.find(".btn-skip").trigger("click");
    expect(wrapper.find(".btn-skip").attributes("disabled")).toBeDefined();
  });

  it("hint button shows hint text", async () => {
    const wrapper = mount(TypingSession, {
      props: { segments: [{ type: "text", content: "你好" }] },
    });
    await wrapper.find(".btn-hint").trigger("click");
    expect(wrapper.find(".hint-display").text()).toBeTruthy();
  });

  it("hint is unlimited — button never disables", async () => {
    const wrapper = mount(TypingSession, {
      props: { segments: [{ type: "text", content: "你好" }] },
    });
    await wrapper.find(".btn-hint").trigger("click");
    await wrapper.find(".btn-hint").trigger("click");
    expect(wrapper.find(".btn-hint").attributes("disabled")).toBeFalsy();
  });
});

const SEGMENTS_WITH_IMAGE = [
  { type: "text", content: "第一段。" },
  { type: "image", url: "https://example.com/a.jpg" },
  { type: "text", content: "第二段。" },
  { type: "image", url: "https://example.com/b.jpg" },
  { type: "text", content: "第三段。" },
];

describe("TypingSession — image unlock", () => {
  it("image after first segment is hidden initially", () => {
    const wrapper = mount(TypingSession, {
      props: { segments: SEGMENTS_WITH_IMAGE },
    });
    expect(wrapper.find("img").exists()).toBe(false);
  });

  it("image is revealed after preceding segment is completed", async () => {
    const wrapper = mount(TypingSession, {
      props: { segments: SEGMENTS_WITH_IMAGE },
    });
    await completeSegment(wrapper, 0);
    const imgs = wrapper.findAll("img");
    expect(imgs).toHaveLength(1);
    expect(imgs[0].attributes("src")).toBe("https://example.com/a.jpg");
  });

  it("second image revealed after second segment completed", async () => {
    const wrapper = mount(TypingSession, {
      props: { segments: SEGMENTS_WITH_IMAGE },
    });
    await completeSegment(wrapper, 0);
    await completeSegment(wrapper, 1);
    const imgs = wrapper.findAll("img");
    expect(imgs).toHaveLength(2);
  });
});

describe("TypingSession — segment-complete event", () => {
  it("emits segment-complete with index after each text segment", async () => {
    const wrapper = mount(TypingSession, {
      props: { segments: THREE_SEGMENTS },
    });
    await completeSegment(wrapper, 0);
    const events = wrapper.emitted("segment-complete");
    expect(events).toBeTruthy();
    expect(events!.length).toBe(1);
    expect(events![0][0]).toMatchObject({ index: 0 });
  });

  it("emits segment-complete with correctChars for XP awarding", async () => {
    const wrapper = mount(TypingSession, {
      props: { segments: [{ type: "text", content: "你好世界" }] },
    });
    await completeSegment(wrapper, 0);
    const events = wrapper.emitted("segment-complete");
    expect(events).toBeTruthy();
    const payload = events![0][0] as Record<string, unknown>;
    expect(payload).toHaveProperty("correctChars");
    expect(typeof payload.correctChars).toBe("number");
  });
});

describe("TypingSession — startIndex", () => {
  it("starts at specified segment index, showing earlier segments as completed", async () => {
    const wrapper = mount(TypingSession, {
      props: { segments: THREE_SEGMENTS, startIndex: 1 },
    });
    // Should show all segments up to index 1 (inclusive), meaning 2 visible.
    const wrappers = wrapper.findAll(".segment-wrapper");
    expect(wrappers).toHaveLength(2);
  });
});

describe("TypingSession — results", () => {
  it("shows result overlay when all segments completed", async () => {
    const wrapper = mount(TypingSession, {
      props: { segments: THREE_SEGMENTS },
    });
    await completeSegment(wrapper, 0);
    await completeSegment(wrapper, 1);
    await completeSegment(wrapper, 2);
    expect(wrapper.find(".result-overlay").exists()).toBe(true);
  });

  it("result overlay shows time, accuracy and speed", async () => {
    const wrapper = mount(TypingSession, {
      props: { segments: THREE_SEGMENTS },
    });
    await completeSegment(wrapper, 0);
    await completeSegment(wrapper, 1);
    await completeSegment(wrapper, 2);
    const result = wrapper.find(".result-overlay");
    expect(result.text()).toContain("用时");
    expect(result.text()).toContain("准确率");
    expect(result.text()).toContain("速度");
  });
});

const VIDEO_SEGMENTS = [
  { type: "text", content: "第一段。", startTimeMs: 1000, endTimeMs: 4000 },
  { type: "text", content: "第二段。", startTimeMs: 5000, endTimeMs: 8000 },
  { type: "text", content: "第三段。", startTimeMs: 10000, endTimeMs: 13000 },
];

describe("TypingSession — caption", () => {
  it("passes segment caption down for display above the text", () => {
    const wrapper = mount(TypingSession, {
      props: {
        segments: [{ type: "text", content: "床前明月光", caption: "静夜思·李白" }],
      },
    });
    const cap = wrapper.find(".segment-caption");
    expect(cap.exists()).toBe(true);
    expect(cap.text()).toBe("静夜思·李白");
  });

  it("renders no caption element when segments have no caption (regression)", () => {
    const wrapper = mount(TypingSession, {
      props: { segments: THREE_SEGMENTS },
    });
    expect(wrapper.find(".segment-caption").exists()).toBe(false);
  });
});

describe("TypingSession — pinyinMap hint priority", () => {
  it("hint uses segment pinyinMap before auto annotation", async () => {
    const wrapper = mount(TypingSession, {
      props: {
        segments: [{ type: "text", content: "还", pinyinMap: { "还": "huán" } }],
        mode: "pinyin",
      },
    });
    // 打入首字母 "h" 后，hint 应来自自带拼音 huán → 下一个字母 "u"
    // （自动注音则会是 hái → "a"）
    const input = wrapper.find(".typing-input");
    const el = input.element as HTMLInputElement;
    el.value = "h";
    await input.trigger("input");
    await wrapper.find(".btn-hint").trigger("click");
    expect(wrapper.find(".hint-display").text()).toBe("u");
  });

  it("renders mapped pinyin annotation in pinyin mode", () => {
    const wrapper = mount(TypingSession, {
      props: {
        segments: [{ type: "text", content: "还乡", pinyinMap: { "还": "huán" } }],
        mode: "pinyin",
      },
    });
    const annotations = wrapper.findAll(".pinyin-annotation");
    expect(annotations[0].text()).toBe("huán");
  });
});

describe("TypingSession — video continuous playback", () => {
  function mountWithVideo(props = {}) {
    return mount(TypingSession, {
      props: { segments: VIDEO_SEGMENTS, videoUrl: "test.mp4", ...props },
      global: {
        stubs: {
          VideoPlayer: true,
        },
      },
    });
  }

  async function resolveVideoBuffering(wrapper: ReturnType<typeof mount>) {
    const vp = wrapper.findComponent({ name: "VideoPlayer" });
    await vp.vm.$emit("buffered");
  }

  it("on video buffered, sets playUntilMs to first segment startTimeMs", async () => {
    const wrapper = mountWithVideo();
    await resolveVideoBuffering(wrapper);
    const vp = wrapper.findComponent({ name: "VideoPlayer" });
    expect(vp.props("playUntilMs")).toBe(1000);
    expect(vp.props("playFromStart")).toBe(true);
  });

  it("completing segment 0 sets playUntilMs to segment 1 endTimeMs", async () => {
    const wrapper = mountWithVideo();
    await resolveVideoBuffering(wrapper);
    const vp = wrapper.findComponent({ name: "VideoPlayer" });
    await vp.vm.$emit("reachedTarget");
    await completeSegment(wrapper, 0);
    expect(vp.props("playUntilMs")).toBe(8000);
  });

  it("last segment sets playUntilMs to null (play to end)", async () => {
    const wrapper = mountWithVideo();
    await resolveVideoBuffering(wrapper);
    const vp = wrapper.findComponent({ name: "VideoPlayer" });
    await vp.vm.$emit("reachedTarget");
    await completeSegment(wrapper, 0);
    await vp.vm.$emit("reachedTarget");
    await completeSegment(wrapper, 1);
    await vp.vm.$emit("reachedTarget");
    await completeSegment(wrapper, 2);
    expect(vp.props("playUntilMs")).toBeNull();
  });

  it("skip triggers same video behavior as complete", async () => {
    const wrapper = mountWithVideo({ skipLimit: 3 });
    await resolveVideoBuffering(wrapper);
    const vp = wrapper.findComponent({ name: "VideoPlayer" });
    await vp.vm.$emit("reachedTarget");
    await wrapper.find(".btn-skip").trigger("click");
    expect(vp.props("playUntilMs")).toBe(8000);
  });

  it("pending advance fires when user finishes before video reaches target", async () => {
    const wrapper = mountWithVideo();
    await resolveVideoBuffering(wrapper);
    const vp = wrapper.findComponent({ name: "VideoPlayer" });
    await vp.vm.$emit("reachedTarget");
    await completeSegment(wrapper, 0);
    expect(vp.props("playUntilMs")).toBe(8000);

    await completeSegment(wrapper, 1);
    // video hasn't reached 8000 yet → pending advance
    expect(vp.props("playUntilMs")).toBe(8000);

    await vp.vm.$emit("reachedTarget");
    // pending advance fires: playUntilMs → seg[2].endTimeMs
    expect(vp.props("playUntilMs")).toBe(13000);

    await vp.vm.$emit("reachedTarget");
    // now video reached 13000 and user hasn't finished seg 2 yet
    expect(vp.props("playUntilMs")).toBeNull();
  });

  it("resume with startIndex seeks to segment and plays to its endTimeMs", async () => {
    const wrapper = mountWithVideo({ startIndex: 1 });
    const vp = wrapper.findComponent({ name: "VideoPlayer" });

    const seekTo = vi.fn();
    (wrapper.vm as unknown as { videoPlayerRef?: { seekTo: typeof seekTo } }).videoPlayerRef = { seekTo };

    await vp.vm.$emit("buffered");

    expect(seekTo).toHaveBeenCalledWith(5000);
    expect(vp.props("playUntilMs")).toBe(8000);
  });
});
