"""Builds Dost v1.0 schema-compliant WebSocket request frames from voice + OCR."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any


def build_voice_request_frame(
    transcript: str,
    ocr_text: str = "",
    active_window: str = "",
    session_id: str | None = None,
) -> dict[str, Any]:
    """Emits a canonical `type: 'req'` frame consumable by dost-gateway."""
    frame: dict[str, Any] = {
        "v": "1.0",
        "id": f"voice-{uuid.uuid4().hex[:8]}",
        "ts": datetime.now(timezone.utc).isoformat(),
        "type": "req",
        "method": "voice.command",
        "source": "voice-py",
        "params": {
            "transcript": transcript.strip(),
            "ocrText": ocr_text.strip(),
            "activeWindow": active_window.strip(),
            "offline": True,
        },
    }
    if session_id:
        frame["sessionId"] = session_id
    return frame
