# Dost Assistant v1.0.0

Unified local-first AI agent monorepo combining a multi-worker Gateway, SQLite + FTS5 memory & knowledge graph, zero-JSON onboarding wizard, voice/OCR routing, stateless 60 FPS HUD, quarantined 51-tool OS bridge, and commit-pinned plugin verification.

## Architecture

- **`packages/protocol/`** — Canonical TypeScript types and JSON Schema (`schemas/dost-frame.schema.json`) shared across the Gateway and Python sidecars.
- **`packages/clawhub-shim/`** — Maps legacy `OPENCLAW_*` env vars and `openclaw.plugin.json` manifests to `DOST_*` (`DOST_*` always takes precedence).
- **`packages/plugin-catalog/`** — Commit-pinned plugin catalog verifier (requires 40-char lowercase hex SHAs; rejects floating refs).
- **`apps/gateway/`** — Loopback HTTP Gateway (`gateway-server.mjs`), multi-worker `node:worker_threads` pool with crash respawn (`worker-pool.mjs`), scoped git repo mounter with symlink-safe snapshots (`workspace-mount.mjs`), and `dost` CLI (`cli.mjs`).
- **`apps/tray-wizard/`** — Zero-JSON onboarding wizard detecting local Ollama / LM Studio / llama.cpp endpoints and emitting safely escaped YAML config.
- **`apps/desktop-hud/`** — Stateless 60 FPS Holographic HUD overlay and frame reducer (`hud-client.mjs`).
- **`services/mind-py/`** — SQLite + FTS5 cross-session search, local knowledge graph, draft-only `SKILL.md` writer, paired permutation holdout eval gate (`p < 0.05`), and non-destructive OpenClaw importer.
- **`services/voice-py/`** — Wake-word (`"Dost"`) and push-to-talk cursor dictation router + schema-compliant frame builder.
- **`services/os-bridge-py/`** — Quarantined 51-tool OS adapter behind fail-closed 3-tier risk policy, thread-safe one-time approval tokens, biometric lock, permanently banned capability block, append-only audit log, and `Ctrl+Alt+Esc` panic abort.
- **`configs/`** — Default zero-JSON configuration (`default.dost.yaml`) and pinned plugin catalog (`plugin-catalog.json`).
- **`scripts/`** — Phase 0 schema verifier (`verify_phase0.py`) and cross-platform release manifest generator (`package_release.py`).

## Security Model

| Tier | Behavior |
| --- | --- |
| `auto_safe` | Read-only HUD, OCR, memory search, and telemetry tools |
| `user_confirm` | Requires explicit one-time approval token (default timeout: `deny`) |
| `biometric_lock` | Requires one-time token + biometric verification |
| `banned` | Permanently hard-blocked regardless of tokens or biometrics |

Unknown capabilities fail closed to `user_confirm` in the Gateway and are rejected outright in `os-bridge-py`.

## Commands

Requires Node.js >= 22 and Python >= 3.11 (zero third-party runtime dependencies).

```bash
# Run full verification suite (JS syntax check + Phases 0–6 + hardening tests)
npm run verify:all

# Start loopback-only Gateway on 127.0.0.1:18789
npm run gateway:dev

# Run CLI commands
node apps/gateway/src/cli.mjs health
node apps/gateway/src/cli.mjs attach <git-repo-path>
node apps/gateway/src/cli.mjs undo <mount-id>

# Generate cross-platform release manifests in dist/
npm run package:release

# Strict TypeScript check (requires tsc installed)
npm run typecheck
```

## Release Verification

See [`RELEASE_CHECKLIST.md`](./RELEASE_CHECKLIST.md) for the Phase 0–6 release gate summary.

## License

MIT — see [`LICENSE`](./LICENSE).
