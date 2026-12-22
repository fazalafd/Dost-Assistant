# Dost — Phase 0 Scaffold (Baseline & Protocol Freeze)

This scaffold freezes the **Dost v1 WebSocket JSON frame contract**, **3-tier Risk Policy enum**, **ClawHub compatibility shim**, and **monorepo layout** before any feature code from OpenClaw, Hermes, Jarvis, or Ultron is ported.

## Layout

- `packages/protocol/` — Canonical TypeScript types + JSON Schema (`schemas/dost-frame.schema.json`) shared by TS Gateway and Python sidecars (`mind-py`, `voice-py`, `os-bridge-py`).
- `packages/clawhub-shim/` — Maps legacy `OPENCLAW_*` env vars and `openclaw.plugin.json` manifests to `DOST_*` so 700+ ClawHub plugins stay compatible.
- `apps/gateway/` — Minimal loopback Gateway skeleton demonstrating handshake, request validation, and approval gate dispatch.
- `configs/default.dost.yaml` — Zero-JSON baseline config generated/updated by the future tray wizard.
- `scripts/verify_phase0.py` — Automated **Phase 0 Go / No-Go Gate** verifying schema integrity and sample frames across every message type.

## Run Phase 0 Verification Gate

```bash
python3 scripts/verify_phase0.py
```

## Phase 0 Go / No-Go Criteria

- All frame types (`handshake`, `req`, `res`, `event`, `approval.ask`, `approval.reply`) validate cleanly against `dost-frame.schema.json`.
- Risk tiers (`auto_safe`, `user_confirm`, `biometric_lock`, `banned`) reject banned capabilities deterministically.
- ClawHub shim preserves upstream plugin identifiers without leaking `openclaw` into Dost user-facing commands.
