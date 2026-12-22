"""Commit-pinned plugin catalog verifier (Hermes reviewed-pin pattern)."""
from __future__ import annotations

import json
import pathlib
import re
from typing import Any

SHA40_RE = re.compile(r"^[0-9a-f]{40}$")
ALLOWED_TIERS = {"official", "community"}
ALLOWED_PLATFORMS = {"windows", "macos", "linux"}


def validate_catalog(catalog: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    entries = catalog.get("entries")
    if not isinstance(entries, list) or not entries:
        return ["catalog.entries must be a non-empty list"]

    seen_ids: set[str] = set()
    for idx, entry in enumerate(entries):
        eid = str(entry.get("id", "")).strip()
        if not eid:
            errors.append(f"entry[{idx}]: missing id")
            continue
        if eid in seen_ids:
            errors.append(f"entry[{idx}] ({eid}): duplicate id")
        seen_ids.add(eid)

        tier = entry.get("tier")
        if tier not in ALLOWED_TIERS:
            errors.append(f"entry[{idx}] ({eid}): invalid tier '{tier}'")

        commit = str(entry.get("commit", ""))
        if not SHA40_RE.match(commit):
            errors.append(
                f"entry[{idx}] ({eid}): commit must be a 40-char lowercase hex SHA (got '{commit}')"
            )

        platforms = entry.get("platforms", [])
        if not isinstance(platforms, list) or not platforms:
            errors.append(f"entry[{idx}] ({eid}): platforms must be a non-empty list")
        elif any(p not in ALLOWED_PLATFORMS for p in platforms):
            errors.append(f"entry[{idx}] ({eid}): invalid platform in {platforms}")

    return errors


def validate_catalog_file(path: str | pathlib.Path) -> list[str]:
    data = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    return validate_catalog(data)
