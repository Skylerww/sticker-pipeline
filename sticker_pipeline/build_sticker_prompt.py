from __future__ import annotations

from typing import Any

from .intent_rules import DEFAULT_STYLE, get_default_caption, infer_sticker_state
from .prompt_loader import load_prompt_template

MAX_CAPTION_LENGTH = 24


def normalize_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def normalize_caption(input_data: dict[str, Any], fallback_intent: str) -> str:
    raw_caption = str(input_data.get("caption") or input_data.get("sourceText") or "").strip()
    if raw_caption:
        return raw_caption[:MAX_CAPTION_LENGTH]
    return get_default_caption(fallback_intent)


def normalize_sticker_request(input_data: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = input_data or {}
    inferred = infer_sticker_state(
        {
            "text": payload.get("sourceText") or payload.get("caption") or "",
            "systemState": payload.get("systemState"),
            "behaviorState": payload.get("behaviorState"),
            "emotionState": payload.get("emotionState"),
            "stickerIntent": payload.get("stickerIntent"),
            "intensity": payload.get("intensity"),
        }
    )

    return {
        **inferred,
        "caption": normalize_caption(payload, inferred["stickerIntent"]),
        "style": str(payload.get("style") or DEFAULT_STYLE),
        "sourceText": str(payload.get("sourceText") or ""),
        "sceneTags": normalize_list(payload.get("sceneTags")),
        "visualHints": normalize_list(payload.get("visualHints")),
    }


def build_render_key(state: dict[str, Any]) -> str:
    return "__".join(
        [
            str(state["systemState"]),
            str(state["behaviorState"]),
            str(state["emotionState"]),
            str(state["stickerIntent"]),
            f"i{state['intensity']}",
        ]
    )


def build_sticker_prompt(input_data: dict[str, Any] | None = None) -> dict[str, Any]:
    normalized = normalize_sticker_request(input_data)
    extra_scene = (
        f"Scene tags: {', '.join(normalized['sceneTags'])}."
        if normalized["sceneTags"]
        else ""
    )
    extra_hints = (
        f"Visual hints: {', '.join(normalized['visualHints'])}."
        if normalized["visualHints"]
        else ""
    )
    template = load_prompt_template("sticker_render_prompt.txt")
    prompt = "\n".join(
        line
        for line in template.format(
            system_state=normalized["systemState"],
            behavior_state=normalized["behaviorState"],
            emotion_state=normalized["emotionState"],
            sticker_intent=normalized["stickerIntent"],
            intensity=normalized["intensity"],
            caption=normalized["caption"],
            style=normalized["style"],
            extra_scene=extra_scene,
            extra_hints=extra_hints,
        ).splitlines()
        if line.strip()
    )

    return {
        "normalized": normalized,
        "renderKey": build_render_key(normalized),
        "prompt": prompt,
    }
