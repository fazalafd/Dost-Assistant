"""Safe auto-authored SKILL.md draft writer (never auto-activates skills)."""
from __future__ import annotations

import pathlib
import re
import shutil
from datetime import datetime, timezone


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    if not slug:
        raise ValueError("Skill name must contain at least one alphanumeric character")
    return slug


def write_draft_skill(
    skills_root: str | pathlib.Path,
    name: str,
    description: str,
    steps: list[str],
    source_session: str = "manual",
) -> pathlib.Path:
    """Writes a reusable SKILL.md strictly into skills/drafts/<slug>/SKILL.md."""
    slug = _slugify(name)
    draft_dir = pathlib.Path(skills_root) / "drafts" / slug
    draft_dir.mkdir(parents=True, exist_ok=True)
    skill_path = draft_dir / "SKILL.md"

    now = datetime.now(timezone.utc).isoformat()
    step_lines = "\n".join(f"{i}. {step.strip()}" for i, step in enumerate(steps, 1))
    content = (
        "---\n"
        f"name: {slug}\n"
        f"description: {description.strip()}\n"
        "status: draft\n"
        f"source_session: {source_session}\n"
        f"created_at: {now}\n"
        "---\n\n"
        f"# {name.strip()}\n\n"
        "## Procedure\n\n"
        f"{step_lines}\n"
    )
    skill_path.write_text(content, encoding="utf-8")
    return skill_path


def promote_draft_skill(
    skills_root: str | pathlib.Path,
    slug: str,
    approved_by: str,
) -> pathlib.Path:
    """Moves a reviewed draft into skills/active/<slug>/SKILL.md."""
    if not approved_by.strip():
        raise ValueError("Promoting a draft SKILL.md requires explicit approved_by attribution")

    root = pathlib.Path(skills_root)
    clean_slug = _slugify(slug)
    src_dir = root / "drafts" / clean_slug
    src_file = src_dir / "SKILL.md"
    if not src_file.is_file():
        raise FileNotFoundError(f"Draft skill not found: {src_file}")

    dst_dir = root / "active" / clean_slug
    if dst_dir.exists():
        shutil.rmtree(dst_dir)
    dst_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src_dir, dst_dir)

    dst_file = dst_dir / "SKILL.md"
    text = dst_file.read_text(encoding="utf-8")
    text = text.replace("status: draft", f"status: active\napproved_by: {approved_by.strip()}", 1)
    dst_file.write_text(text, encoding="utf-8")
    return dst_file
