from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

SYSTEM_STATES = ("offline", "booting", "ready", "error")
BEHAVIOR_STATES = ("idle", "thinking", "talking", "sleepy")
EMOTION_STATES = (
    "calm",
    "happy",
    "excited",
    "focused",
    "love",
    "surprised",
    "sad",
    "fearful",
    "angry",
)
STICKER_INTENTS = (
    "ack",
    "celebrate",
    "comfort",
    "complain",
    "panic",
    "refuse",
    "urge",
    "tease",
    "busy",
    "bless",
)
DEFAULT_STYLE = "openclaw_sticker_v1"


@dataclass(frozen=True)
class IntentRule:
    intent: str
    patterns: tuple[re.Pattern[str], ...]
    defaults: dict[str, Any]


def _compile_patterns(*patterns: str) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(pattern, re.IGNORECASE) for pattern in patterns)


INTENT_RULES = (
    IntentRule(
        intent="panic",
        patterns=_compile_patterns(r"危险|警告|紧急|崩了|挂了|炸了|翻车|出事|事故|异常|救命|快看"),
        defaults={"emotionState": "fearful", "behaviorState": "talking", "intensity": 3},
    ),
    IntentRule(
        intent="refuse",
        patterns=_compile_patterns(r"不行|不能|不可以|先别|禁止|拒绝|做不到|没权限|不支持"),
        defaults={"emotionState": "angry", "behaviorState": "talking", "intensity": 2},
    ),
    IntentRule(
        intent="busy",
        patterns=_compile_patterns(r"在看|在查|排查|处理中|稍等|别催|等会|分析中|思考中|检查中"),
        defaults={"emotionState": "focused", "behaviorState": "thinking", "intensity": 2},
    ),
    IntentRule(
        intent="celebrate",
        patterns=_compile_patterns(r"搞定|完成|成功|通过|上线|发布|赢了|太棒|稳了|ok了|成了"),
        defaults={"emotionState": "happy", "behaviorState": "talking", "intensity": 2},
    ),
    IntentRule(
        intent="comfort",
        patterns=_compile_patterns(r"没事|抱抱|别怕|我在|陪你|放心|不急|慢慢来|辛苦了"),
        defaults={"emotionState": "calm", "behaviorState": "talking", "intensity": 1},
    ),
    IntentRule(
        intent="complain",
        patterns=_compile_patterns(r"报错|又错|裂开|无语|离谱|麻了|烦死|可恶|头大|崩溃"),
        defaults={"emotionState": "sad", "behaviorState": "talking", "intensity": 2},
    ),
    IntentRule(
        intent="urge",
        patterns=_compile_patterns(r"快点|赶紧|立刻|马上|速度|别磨叽|催一下|抓紧"),
        defaults={"emotionState": "excited", "behaviorState": "talking", "intensity": 3},
    ),
    IntentRule(
        intent="tease",
        patterns=_compile_patterns(r"笑死|你又来|整活|抽象|离谱但行|好好好|行行行"),
        defaults={"emotionState": "surprised", "behaviorState": "talking", "intensity": 2},
    ),
    IntentRule(
        intent="bless",
        patterns=_compile_patterns(r"晚安|早安|加油|保重|顺利|平安|好运|辛苦啦"),
        defaults={"emotionState": "love", "behaviorState": "idle", "intensity": 1},
    ),
    IntentRule(
        intent="ack",
        patterns=_compile_patterns(r"收到|好的|明白|了解|ok|安排|知道了|马上|这就"),
        defaults={"emotionState": "calm", "behaviorState": "talking", "intensity": 1},
    ),
)

INTENT_CAPTIONS = {
    "ack": "收到，安排",
    "celebrate": "搞定了",
    "comfort": "没事，我在",
    "complain": "我裂开了",
    "panic": "快看这里",
    "refuse": "这个不行",
    "urge": "快一点",
    "tease": "你又来啦",
    "busy": "别催，在查",
    "bless": "加油呀",
}


def clamp_intensity(value: int) -> int:
    return max(1, min(3, value))


def infer_intensity(text: str, fallback: int = 1) -> int:
    if not text:
        return fallback
    if re.search(r"[!！]{3,}|超级|立刻|马上|救命|爆炸|太太太", text):
        return 3
    if re.search(r"[!！]{1,2}|真的|很|好急|太", text):
        return max(2, fallback)
    return fallback


def infer_sticker_intent(text: str = "") -> str:
    for rule in INTENT_RULES:
        if any(pattern.search(text) for pattern in rule.patterns):
            return rule.intent
    return "ack"


def get_intent_rule(intent: str) -> IntentRule:
    for rule in INTENT_RULES:
        if rule.intent == intent:
            return rule
    return INTENT_RULES[-1]


def _coerce_intensity(value: Any, fallback: int) -> int:
    if value is None:
        return fallback
    try:
        return clamp_intensity(int(value))
    except (TypeError, ValueError):
        return fallback


def infer_sticker_state(input_data: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = input_data or {}
    text = str(payload.get("text", "") or "").strip()
    system_state = payload.get("systemState") if payload.get("systemState") in SYSTEM_STATES else "ready"
    sticker_intent = (
        payload.get("stickerIntent")
        if payload.get("stickerIntent") in STICKER_INTENTS
        else infer_sticker_intent(text)
    )
    rule = get_intent_rule(sticker_intent)
    fallback_intensity = infer_intensity(text, int(rule.defaults["intensity"]))

    return {
        "systemState": system_state,
        "behaviorState": (
            payload.get("behaviorState")
            if payload.get("behaviorState") in BEHAVIOR_STATES
            else rule.defaults["behaviorState"]
        ),
        "emotionState": (
            payload.get("emotionState")
            if payload.get("emotionState") in EMOTION_STATES
            else rule.defaults["emotionState"]
        ),
        "stickerIntent": sticker_intent,
        "intensity": _coerce_intensity(payload.get("intensity"), fallback_intensity),
    }


def get_default_caption(intent: str) -> str:
    return INTENT_CAPTIONS.get(intent, INTENT_CAPTIONS["ack"])
