from __future__ import annotations

import re

_NOISE_ONLY = re.compile(
    r"^[\s\-–—_~`'*\"«».,:;!?…·•/\\|]+$",
)
_MULTI_DASH = re.compile(r"[ \t]*[-–—]{2,}[ \t]*")
_EDGE_DASH = re.compile(r"(?:^|\s)[-–—]+(?:\s|$)")
_SPACE = re.compile(r"\s+")


def normalize_user_text(text: str | None) -> str:
    value = (text or "").replace("\u00a0", " ").strip()
    value = _SPACE.sub(" ", value)
    return value


def is_noise_only(text: str | None) -> bool:
    value = normalize_user_text(text)

    if not value:
        return True

    if _NOISE_ONLY.fullmatch(value):
        return True

    compacted = re.sub(r"[\s\-–—_~.`'*,;:!?…·•]+", "", value)
    return not compacted


def strip_decorative_dashes(text: str | None) -> str:
    value = normalize_user_text(text)

    if not value:
        return ""

    value = _MULTI_DASH.sub(" ", value)
    value = re.sub(r"^[\-–—]+\s*", "", value)
    value = re.sub(r"\s*[\-–—]+$", "", value)
    return _SPACE.sub(" ", value).strip()
