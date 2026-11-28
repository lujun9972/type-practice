"""Anki note converter: turn note fields into clean typing segments.

Pure module (no imports from gateway/router/main): takes plain note dicts
and a field_config dict, returns segment dicts compatible with
``MaterialCreate.segments``.
"""
from __future__ import annotations

import hashlib
import re
from html import unescape

from app.splitter import split_into_segments

# [sound:foo.mp3] — Anki audio reference, removed entirely.
_SOUND = re.compile(r"\[sound:[^\]]*\]", re.IGNORECASE)

# <img ...> — removed entirely.
_IMG = re.compile(r"<img\b[^>]*>", re.IGNORECASE)

# <rp>...</rp> — ruby parentheses fallback, removed entirely.
_RP = re.compile(r"<rp>.*?</rp>", re.IGNORECASE | re.DOTALL)

# <ruby>BASE<rt>PY</rt></ruby> — keep BASE, record BASE chars -> PY.
_RUBY = re.compile(r"<ruby>(.*?)<rt>(.*?)</rt></ruby>", re.IGNORECASE | re.DOTALL)

# {{c1::text}} / {{c1::text::hint}} — keep text (type the full sentence).
_CLOZE = re.compile(r"\{\{c\d+::(.*?)(?:::(.*?))?\}\}", re.DOTALL)

# Any other HTML tag — strip, keep inner text.
_TAG = re.compile(r"<[^>]+>")

# Runs of whitespace collapse to a single space (splitter splits on
# sentence punctuation and consumes surrounding whitespace anyway).
_WS = re.compile(r"\s+")


def _clean_field(text: str) -> tuple[str, dict[str, str]]:
    """Clean one note field's raw value.

    Returns (clean_text, char_pinyin_map). The map is only populated from
    ruby annotations; caption cleaning ignores it.
    """
    text = _SOUND.sub("", text)
    text = _IMG.sub("", text)
    text = _RP.sub("", text)

    pinyin_map: dict[str, str] = {}

    def _ruby_sub(m: re.Match) -> str:
        base = _TAG.sub("", m.group(1))
        base = _WS.sub(" ", unescape(base)).strip()
        pinyin = unescape(m.group(2)).strip()
        if base and pinyin:
            # Per-char mapping: each base char carries the ruby reading.
            # Duplicate chars with different readings: last one wins.
            for ch in base:
                pinyin_map[ch] = pinyin
        return m.group(1)

    text = _RUBY.sub(_ruby_sub, text)
    text = _CLOZE.sub(lambda m: m.group(1) or "", text)
    text = _TAG.sub("", text)
    text = unescape(text)
    text = _WS.sub(" ", text).strip()
    return text, pinyin_map


def _clean_caption(text: str) -> str:
    """Clean a caption field: strip markup, no pinyin extraction."""
    text, _ = _clean_field(text)
    return text


def convert_notes(notes: list[dict], field_config: dict) -> list[dict]:
    """Convert Anki notes into material-compatible segment dicts.

    Args:
        notes: List of note dicts with ``noteId``/``modelName``/``fields``.
        field_config: ``{modelName: {"typingField": str, "captionField": str|None}}``.

    Returns:
        Segment dicts (``{"type": "text", "content": ..., ...}``) in input
        note order. Notes without config or with an empty typing field are
        skipped.
    """
    segments: list[dict] = []
    for note in notes:
        config = field_config.get(note.get("modelName"))
        if not config:
            continue
        fields = note.get("fields") or {}
        typing_text, pinyin_map = _clean_field(fields.get(config["typingField"], ""))
        if not typing_text:
            continue

        caption: str | None = None
        caption_field = config.get("captionField")
        if caption_field:
            caption = _clean_caption(fields.get(caption_field, "")) or None

        fingerprint = hashlib.sha256(typing_text.encode("utf-8")).hexdigest()
        note_id = note["noteId"]

        for seg in split_into_segments(typing_text):
            out: dict = {"type": "text", "content": seg["content"]}
            if caption:
                out["caption"] = caption
            seg_map = {ch: py for ch, py in pinyin_map.items() if ch in seg["content"]}
            if seg_map:
                out["pinyinMap"] = seg_map
            out["noteId"] = note_id
            out["fingerprint"] = fingerprint
            segments.append(out)
    return segments
