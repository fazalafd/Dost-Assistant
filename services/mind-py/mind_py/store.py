"""Lean SQLite + FTS5 cross-session memory and local knowledge graph for Dost."""
from __future__ import annotations

import json
import pathlib
import sqlite3
from datetime import datetime, timezone
from typing import Any


SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    ts TEXT NOT NULL
);

CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(
    content,
    session_id UNINDEXED,
    role UNINDEXED,
    content='messages',
    content_rowid='id'
);

CREATE TRIGGER IF NOT EXISTS messages_ai AFTER INSERT ON messages BEGIN
    INSERT INTO messages_fts(rowid, content, session_id, role)
    VALUES (new.id, new.content, new.session_id, new.role);
END;

CREATE TRIGGER IF NOT EXISTS messages_ad AFTER DELETE ON messages BEGIN
    INSERT INTO messages_fts(messages_fts, rowid, content, session_id, role)
    VALUES('delete', old.id, old.content, old.session_id, old.role);
END;

CREATE TABLE IF NOT EXISTS kg_entities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    entity_type TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS kg_edges (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    src_id INTEGER NOT NULL REFERENCES kg_entities(id) ON DELETE CASCADE,
    dst_id INTEGER NOT NULL REFERENCES kg_entities(id) ON DELETE CASCADE,
    relation TEXT NOT NULL,
    weight REAL NOT NULL DEFAULT 1.0,
    updated_at TEXT NOT NULL,
    UNIQUE(src_id, dst_id, relation)
);
"""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class MindStore:
    """Single-file SQLite store combining Hermes FTS5 search and Jarvis knowledge graph."""

    def __init__(self, db_path: str | pathlib.Path) -> None:
        self.db_path = pathlib.Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA_SQL)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "MindStore":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    # ---- Session transcripts & FTS5 ----

    def add_message(
        self,
        session_id: str,
        role: str,
        content: str,
        ts: str | None = None,
    ) -> int:
        cur = self.conn.execute(
            "INSERT INTO messages(session_id, role, content, ts) VALUES (?, ?, ?, ?)",
            (session_id, role, content, ts or _now_iso()),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def ingest_jsonl_transcript(
        self,
        jsonl_path: str | pathlib.Path,
        session_id: str | None = None,
    ) -> int:
        path = pathlib.Path(jsonl_path)
        sid = session_id or path.stem
        count = 0
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                rec = json.loads(line)
                if not isinstance(rec, dict):
                    continue
                role = str(rec.get("role", "user"))
                content = str(rec.get("content", ""))
                ts = str(rec.get("ts") or _now_iso())
                if content:
                    self.conn.execute(
                        "INSERT INTO messages(session_id, role, content, ts) VALUES (?, ?, ?, ?)",
                        (sid, role, content, ts),
                    )
                    count += 1
        self.conn.commit()
        return count

    @staticmethod
    def _sanitize_fts_query(query: str) -> str:
        """Converts arbitrary user search text into a safe FTS5 MATCH expression."""
        cleaned = (query or "").strip()
        if not cleaned:
            return ""
        # Quote each whitespace-delimited token so FTS5 operators/punctuation
        # (-, :, *, unbalanced quotes, NOT/OR/AND) cannot trigger syntax errors.
        tokens = [tok.replace('"', '""') for tok in cleaned.split() if tok]
        return " ".join(f'"{tok}"' for tok in tokens)

    def search_fts(self, query: str, limit: int = 10) -> list[dict[str, Any]]:
        cleaned = (query or "").strip()
        if not cleaned:
            return []
        safe_limit = max(1, int(limit))
        sql = """
            SELECT m.id, m.session_id, m.role, m.content, m.ts,
                   bm25(messages_fts) AS rank
            FROM messages_fts
            JOIN messages m ON m.id = messages_fts.rowid
            WHERE messages_fts MATCH ?
            ORDER BY rank
            LIMIT ?
            """
        try:
            rows = self.conn.execute(sql, (cleaned, safe_limit)).fetchall()
        except sqlite3.OperationalError:
            safe_query = self._sanitize_fts_query(cleaned)
            if not safe_query:
                return []
            rows = self.conn.execute(sql, (safe_query, safe_limit)).fetchall()
        return [dict(r) for r in rows]

    # ---- Jarvis-style Local Knowledge Graph ----

    def upsert_entity(
        self,
        name: str,
        entity_type: str,
        metadata: dict[str, Any] | None = None,
    ) -> int:
        now = _now_iso()
        meta_str = json.dumps(metadata or {}, sort_keys=True)
        self.conn.execute(
            """
            INSERT INTO kg_entities(name, entity_type, metadata_json, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(name) DO UPDATE SET
                entity_type = excluded.entity_type,
                metadata_json = excluded.metadata_json,
                updated_at = excluded.updated_at
            """,
            (name, entity_type, meta_str, now),
        )
        self.conn.commit()
        row = self.conn.execute(
            "SELECT id FROM kg_entities WHERE name = ?", (name,)
        ).fetchone()
        return int(row["id"])

    def link_entities(
        self,
        src_name: str,
        relation: str,
        dst_name: str,
        src_type: str = "concept",
        dst_type: str = "concept",
        weight: float = 1.0,
    ) -> None:
        src_id = self.upsert_entity(src_name, src_type)
        dst_id = self.upsert_entity(dst_name, dst_type)
        self.conn.execute(
            """
            INSERT INTO kg_edges(src_id, dst_id, relation, weight, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(src_id, dst_id, relation) DO UPDATE SET
                weight = excluded.weight,
                updated_at = excluded.updated_at
            """,
            (src_id, dst_id, relation, weight, _now_iso()),
        )
        self.conn.commit()

    def neighbors(self, entity_name: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            """
            SELECT dst.name AS target, dst.entity_type AS target_type,
                   e.relation, e.weight
            FROM kg_edges e
            JOIN kg_entities src ON src.id = e.src_id
            JOIN kg_entities dst ON dst.id = e.dst_id
            WHERE src.name = ?
            ORDER BY e.weight DESC, dst.name ASC
            """,
            (entity_name,),
        ).fetchall()
        return [dict(r) for r in rows]
