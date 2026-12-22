# Dost v1.0.0 — Final Release Checklist

- [x] **Phase 0**: Canonical WebSocket JSON frame contract (`dost-frame.schema.json`), 3-tier risk enum, and monorepo scaffold verified.
- [x] **Phase 1**: Multi-worker `node:worker_threads` Gateway pool (parallel dispatch + crash respawn), ClawHub compatibility shim, and scoped `dost attach` / `dost undo` git repo mounter verified.
- [x] **Phase 2**: Lean Python `mind-py` sidecar (SQLite + FTS5 search, Jarvis-style local knowledge graph, draft `SKILL.md` writer, non-destructive OpenClaw migration importer) verified.
- [x] **Phase 3**: Zero-JSON `tray-wizard` (Ollama / LM Studio / llama.cpp detector + YAML writer) and `voice-py` (wake word `"Dost"`, push-to-talk cursor dictation, OCR frame builder) verified.
- [x] **Phase 4**: Stateless 60 FPS Holographic HUD overlay (`apps/desktop-hud/index.html` + reducer) with approval countdown, fault badge, and low-power mode verified.
- [x] **Phase 5**: Quarantined 51-tool `os-bridge-py` adapter behind fail-closed 3-tier risk policy, one-time biometric tokens, banned self-modifying Python block, audit log, and `Ctrl+Alt+Esc` panic abort verified.
- [x] **Phase 6**: Commit-pinned plugin catalog verifier, paired permutation holdout eval gate (`p < 0.05`), and cross-platform release manifests verified.

Run the entire release gate suite in one command:

```bash
npm run verify:all && npm run package:release
```
