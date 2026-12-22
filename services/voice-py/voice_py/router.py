"""Wake-word ('Dost') and global push-to-talk dictation router."""
from __future__ import annotations

import re
from typing import Any


def route_utterance(
    transcript: str,
    mode: str = "auto",
    wake_word: str = "dost",
) -> dict[str, Any]:
    """
    Routes local speech input either to:
      - 'gateway_request': when the wake word ('Dost') appears anywhere in the sentence
      - 'cursor_dictation': WisprFlow-style direct text insertion when no wake word is spoken in PTT mode
      - 'ignore': ambient speech with no wake word outside PTT mode
    """
    raw = transcript.strip()
    if not raw:
        return {"route": "ignore", "command": "", "wake_word_detected": False}

    pattern = re.compile(rf"\b{re.escape(wake_word.strip())}\b[,:;!?\s]*", re.IGNORECASE)
    match = pattern.search(raw)

    if match:
        cleaned = pattern.sub(" ", raw).strip()
        cleaned = re.sub(r"\s{2,}", " ", cleaned)
        return {
            "route": "gateway_request",
            "command": cleaned,
            "wake_word_detected": True,
        }

    if mode == "ptt":
        return {
            "route": "cursor_dictation",
            "command": raw,
            "wake_word_detected": False,
        }

    return {"route": "ignore", "command": "", "wake_word_detected": False}
