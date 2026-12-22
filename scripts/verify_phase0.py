#!/usr/bin/env python3
"""Phase 0 Go / No-Go Gate verifier for the Dost monorepo scaffold."""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCHEMA_PATH = ROOT / "packages/protocol/schemas/dost-frame.schema.json"

SAMPLE_FRAMES = [
    {
        "v": "1.0",
        "id": "hs-001",
        "ts": "2026-12-19T10:00:00Z",
        "type": "handshake",
        "role": "desktop-hud",
        "clientVersion": "0.1.0",
        "capabilities": ["hud.animate"],
    },
    {
        "v": "1.0",
        "id": "req-001",
        "ts": "2026-12-19T10:00:01Z",
        "type": "req",
        "method": "tool.invoke",
        "params": {"capability": "ocr.screenshot"},
        "source": "voice-py",
    },
    {
        "v": "1.0",
        "id": "res-001",
        "ts": "2026-12-19T10:00:01Z",
        "type": "res",
        "ok": True,
        "result": {"status": "auto_safe_permitted"},
    },
    {
        "v": "1.0",
        "id": "evt-001",
        "ts": "2026-12-19T10:00:02Z",
        "type": "event",
        "event": "hud.state",
        "data": {"mode": "listening"},
    },
    {
        "v": "1.0",
        "id": "apr-001",
        "ts": "2026-12-19T10:00:03Z",
        "type": "approval.ask",
        "approvalId": "apr_req-002",
        "capability": "shell.exec",
        "riskTier": "biometric_lock",
        "summary": "Execute git status in attached repo",
        "timeoutSeconds": 15,
        "defaultAction": "deny",
    },
    {
        "v": "1.0",
        "id": "apr-rep-001",
        "ts": "2026-12-19T10:00:06Z",
        "type": "approval.reply",
        "approvalId": "apr_req-002",
        "decision": "deny",
        "biometricVerified": False,
        "responder": "timeout",
    },
]

def validate_frame_minimal(frame: dict, schema: dict) -> list[str]:
    errors = []
    for req in schema["required"]:
        if req not in frame:
            errors.append(f"missing required field '{req}'")
    if frame.get("v") != "1.0":
        errors.append(f"invalid version '{frame.get('v')}'")
    allowed_types = schema["properties"]["type"]["enum"]
    if frame.get("type") not in allowed_types:
        errors.append(f"invalid type '{frame.get('type')}'")
    for rule in schema.get("allOf", []):
        cond = rule["if"]["properties"]["type"]["const"]
        if frame.get("type") == cond:
            then = rule["then"]
            for req in then.get("required", []):
                if req not in frame:
                    errors.append(f"type '{cond}' missing '{req}'")
            for prop, spec in then.get("properties", {}).items():
                if prop in frame and "enum" in spec and frame[prop] not in spec["enum"]:
                    errors.append(f"type '{cond}' field '{prop}' invalid value '{frame[prop]}'")
                if prop in frame and "const" in spec and frame[prop] != spec["const"]:
                    errors.append(f"type '{cond}' field '{prop}' must be '{spec['const']}'")
    return errors

def main() -> int:
    required_paths = [
        "package.json",
        "tsconfig.json",
        "README.md",
        "configs/default.dost.yaml",
        "packages/protocol/src/frames.ts",
        "packages/protocol/src/risk.ts",
        "packages/protocol/src/index.ts",
        "packages/protocol/schemas/dost-frame.schema.json",
        "packages/clawhub-shim/src/index.ts",
        "apps/gateway/src/server.ts",
    ]
    missing = [p for p in required_paths if not (ROOT / p).is_file()]
    if missing:
        print("FAIL — Missing scaffold files:", missing)
        return 1

    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    for idx, frame in enumerate(SAMPLE_FRAMES, 1):
        errs = validate_frame_minimal(frame, schema)
        if errs:
            print(f"FAIL — Sample frame #{idx} ({frame.get('type')}): {errs}")
            return 1

    # Confirm banned capabilities are documented in default config
    cfg = (ROOT / "configs/default.dost.yaml").read_text(encoding="utf-8")
    for banned in ("hot_load_self_modifying_python", "unpinned_remote_script_exec", "silent_voice_buffer_exfiltration"):
        if banned not in cfg:
            print(f"FAIL — Banned capability missing from config: {banned}")
            return 1

    # Negative test: approval.ask must reject defaultAction != 'deny'
    bad_frame = {**SAMPLE_FRAMES[4], "defaultAction": "allow"}
    if not validate_frame_minimal(bad_frame, schema):
        print("FAIL — Schema accepted unsafe approval.ask defaultAction='allow'")
        return 1

    print(f"PASS — Phase 0 Go/No-Go Gate verified ({len(required_paths)} files, {len(SAMPLE_FRAMES)} valid frames, 1 negative safety test passed).")
    return 0

if __name__ == "__main__":
    sys.exit(main())
