"""Non-destructive OpenClaw -> Dost migration importer (hermes claw migrate pattern)."""
from __future__ import annotations

import json
import pathlib
from typing import Any

from .store import MindStore


def migrate_openclaw_home(
    openclaw_home: str | pathlib.Path,
    dost_home: str | pathlib.Path,
) -> dict[str, Any]:
    """
    Imports an existing OpenClaw config + JSONL session transcripts into Dost
    without modifying or deleting any source files.
    """
    src = pathlib.Path(openclaw_home)
    dst = pathlib.Path(dost_home)
    dst.mkdir(parents=True, exist_ok=True)

    # 1. Translate config JSON while preserving every key
    migrated_config: dict[str, Any] = {
        "brand": "dost",
        "migrated_from": str(src),
        "env": {},
        "raw_preserved": {},
    }
    config_file = src / "config.json"
    if config_file.is_file():
        raw = json.loads(config_file.read_text(encoding="utf-8"))
        migrated_config["raw_preserved"] = raw
        raw_env = raw.get("env", {}) if isinstance(raw.get("env"), dict) else {}
        for k, v in raw_env.items():
            new_key = k.replace("OPENCLAW_", "DOST_", 1) if k.startswith("OPENCLAW_") else k
            migrated_config["env"][new_key] = v

    (dst / "dost.migrated.json").write_text(
        json.dumps(migrated_config, indent=2) + "\n",
        encoding="utf-8",
    )

    # 2. Index all JSONL session logs into mind.sqlite (FTS5 searchable)
    sessions_dir = src / "sessions"
    indexed_files = 0
    indexed_messages = 0
    db_path = dst / "mind.sqlite"
    with MindStore(db_path) as store:
        if sessions_dir.is_dir():
            for jsonl in sorted(sessions_dir.glob("*.jsonl")):
                indexed_messages += store.ingest_jsonl_transcript(jsonl)
                indexed_files += 1

    return {
        "config_keys_preserved": len(migrated_config["raw_preserved"]),
        "env_vars_mapped": len(migrated_config["env"]),
        "session_files_indexed": indexed_files,
        "messages_indexed": indexed_messages,
        "db_path": str(db_path),
    }
