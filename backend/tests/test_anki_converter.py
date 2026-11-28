"""Anki note converter tests."""
from app.anki.converter import convert_notes


def _note(note_id: int, fields: dict, model: str = "Chinese", tags=None):
    return {
        "noteId": note_id,
        "modelName": model,
        "fields": fields,
        "tags": tags or [],
    }


CONFIG = {"Chinese": {"typingField": "Text", "captionField": "Extra"}}


class TestRubyAnnotation:
    """Ruby annotations become per-char pinyin maps, body stays clean."""

    def test_single_ruby_extracted(self):
        note = _note(1, {"Text": "<ruby>山<rt>shān</rt></ruby>"})
        result = convert_notes([note], CONFIG)
        assert result[0]["content"] == "山"
        assert result[0]["pinyinMap"] == {"山": "shān"}

    def test_tone_marks_preserved_in_map(self):
        note = _note(1, {"Text": "<ruby>绿<rt>lǜ</rt></ruby>水青山"})
        result = convert_notes([note], CONFIG)
        assert result[0]["pinyinMap"] == {"绿": "lǜ"}
        assert result[0]["content"] == "绿水青山"

    def test_surrounding_text_kept(self):
        note = _note(1, {"Text": "白日依山<ruby>尽<rt>jìn</rt></ruby>。"})
        result = convert_notes([note], CONFIG)
        assert result[0]["content"] == "白日依山尽。"
        assert result[0]["pinyinMap"] == {"尽": "jìn"}

    def test_no_pinyin_map_when_no_ruby(self):
        note = _note(1, {"Text": "床前明月光。"})
        result = convert_notes([note], CONFIG)
        assert "pinyinMap" not in result[0]

    def test_ruby_wrapped_in_style_tags(self):
        """Ruby nested inside other tags still extracts cleanly."""
        note = _note(1, {"Text": "<b><ruby>月<rt>yuè</rt></ruby></b>落乌啼"})
        result = convert_notes([note], CONFIG)
        assert result[0]["content"] == "月落乌啼"
        assert result[0]["pinyinMap"] == {"月": "yuè"}

    def test_ruby_with_rp_fallback_removed(self):
        note = _note(1, {"Text": "<ruby>山<rp>(</rp><rt>shān</rt><rp>)</rp></ruby>"})
        result = convert_notes([note], CONFIG)
        assert result[0]["content"] == "山"
        assert result[0]["pinyinMap"] == {"山": "shān"}


class TestClozeMarkers:
    """Cloze markers are removed, full sentence text kept."""

    def test_simple_cloze(self):
        note = _note(1, {"Text": "{{c1::己所不欲}}，勿施于人"})
        result = convert_notes([note], CONFIG)
        assert result[0]["content"] == "己所不欲，勿施于人"

    def test_cloze_with_hint(self):
        note = _note(1, {"Text": "{{c1::温故::复习}}而知新"})
        result = convert_notes([note], CONFIG)
        assert result[0]["content"] == "温故而知新"

    def test_multiple_clozes(self):
        note = _note(1, {"Text": "{{c1::学}}而{{c2::时习}}之"})
        result = convert_notes([note], CONFIG)
        assert result[0]["content"] == "学而时习之"

    def test_cloze_number_ignored(self):
        note = _note(1, {"Text": "{{c3::三人行}}必有我师"})
        result = convert_notes([note], CONFIG)
        assert result[0]["content"] == "三人行必有我师"


class TestMediaAndStyleTags:
    """img/sound markers vanish; style tags unwrap."""

    def test_sound_removed(self):
        note = _note(1, {"Text": "[sound:hello.mp3]你好"})
        result = convert_notes([note], CONFIG)
        assert result[0]["content"] == "你好"

    def test_img_removed(self):
        note = _note(1, {"Text": '<img src="pic.jpg">山水画'})
        result = convert_notes([note], CONFIG)
        assert result[0]["content"] == "山水画"

    def test_style_tags_unwrapped(self):
        note = _note(1, {"Text": "<b>加粗</b>和<i>斜体</i><div>换行</div>"})
        result = convert_notes([note], CONFIG)
        assert result[0]["content"] == "加粗和斜体换行"


class TestMixedMarkup:
    """All marker kinds in one field."""

    def test_ruby_cloze_img_sound_entities_together(self):
        raw = (
            "[sound:intro.mp3]<img src='a.png'>{{c1::海}}内存<ruby>知<rt>zhī</rt>"
            "</ruby>己，&nbsp;<b>天涯</b>若比&amp;邻。"
        )
        note = _note(1, {"Text": raw})
        result = convert_notes([note], CONFIG)
        assert result[0]["content"] == "海内存知己， 天涯若比&邻。"
        assert result[0]["pinyinMap"] == {"知": "zhī"}

    def test_caption_cleaned_but_no_pinyin_extraction(self):
        raw = "<ruby>静<rt>jìng</rt></ruby>夜思 &nbsp;[sound:x.mp3]<b>李白</b>"
        note = _note(1, {"Text": "床前明月光。", "Extra": raw})
        result = convert_notes([note], CONFIG)
        assert result[0]["caption"] == "静夜思 李白"
        assert "pinyinMap" not in result[0]

    def test_no_caption_key_when_field_config_has_none(self):
        config = {"Chinese": {"typingField": "Text", "captionField": None}}
        note = _note(1, {"Text": "你好。", "Extra": "李白"})
        result = convert_notes([note], config)
        assert "caption" not in result[0]

    def test_no_caption_key_when_caption_cleans_to_empty(self):
        note = _note(1, {"Text": "你好。", "Extra": "<img src='x.png'>  "})
        result = convert_notes([note], CONFIG)
        assert "caption" not in result[0]


class TestLongTextSplitting:
    """Long text splits into multiple segments with correct distribution."""

    def test_split_distributes_pinyin_caption_noteid_fingerprint(self):
        # Three sentences of ~7 chars each -> 3 segments; ruby char only in
        # sentence 2.
        raw = (
            "春风又绿江南岸。<ruby>篱<rt>lí</rt></ruby>落疏疏一径深。"
            "树头新绿未成阴。"
        )
        note = _note(1, {"Text": raw, "Extra": "宋诗一首"})
        result = convert_notes([note], CONFIG)
        assert len(result) == 3
        contents = [seg["content"] for seg in result]
        assert contents == ["春风又绿江南岸。", "篱落疏疏一径深。", "树头新绿未成阴。"]
        # Pinyin map only on the segment containing the ruby char.
        assert "pinyinMap" not in result[0]
        assert result[1]["pinyinMap"] == {"篱": "lí"}
        assert "pinyinMap" not in result[2]
        # Caption applied to all segments.
        assert all(seg["caption"] == "宋诗一首" for seg in result)
        # Shared identity across segments.
        assert all(seg["noteId"] == 1 for seg in result)
        fps = {seg["fingerprint"] for seg in result}
        assert len(fps) == 1
        # Fingerprint covers the cleaned typing text only (not caption).
        import hashlib

        expected = hashlib.sha256(
            "春风又绿江南岸。篱落疏疏一径深。树头新绿未成阴。".encode("utf-8")
        ).hexdigest()
        assert result[0]["fingerprint"] == expected

    def test_segments_are_type_text(self):
        raw = "第一句话。第二句话。第三句话。" * 5
        note = _note(1, {"Text": raw})
        result = convert_notes([note], CONFIG)
        assert len(result) > 1
        assert all(seg["type"] == "text" for seg in result)


class TestSkipRules:
    """Unconfigured or empty notes produce no segments."""

    def test_model_without_config_skipped(self):
        note = _note(1, {"Text": "你好"}, model="Unknown")
        assert convert_notes([note], CONFIG) == []

    def test_missing_typing_field_skipped(self):
        note = _note(1, {"Other": "你好"})
        assert convert_notes([note], CONFIG) == []

    def test_cleaned_to_empty_skipped(self):
        note = _note(1, {"Text": "<img src='x.png'>[sound:y.mp3]"})
        assert convert_notes([note], CONFIG) == []

    def test_whitespace_only_skipped(self):
        note = _note(1, {"Text": "  \n  "})
        assert convert_notes([note], CONFIG) == []


class TestNoteOrderAndIdentity:
    """Output order follows input notes."""

    def test_order_preserved_and_ids_correct(self):
        notes = [
            _note(30, {"Text": "第三。"}),
            _note(10, {"Text": "第一。"}),
            _note(20, {"Text": "第二。"}),
        ]
        result = convert_notes(notes, CONFIG)
        assert [seg["content"] for seg in result] == ["第三。", "第一。", "第二。"]
        assert [seg["noteId"] for seg in result] == [30, 10, 20]

    def test_skipped_notes_do_not_break_order(self):
        notes = [
            _note(1, {"Text": "甲。"}),
            _note(2, {"Text": "你好"}, model="Unknown"),
            _note(3, {"Text": "乙。"}),
        ]
        result = convert_notes(notes, CONFIG)
        assert [seg["noteId"] for seg in result] == [1, 3]
