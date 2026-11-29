#!/usr/bin/env python3
"""Offline clipboard history manager with full-text search for AU."""


class AUClipboardManager:
    """Manages macOS clipboard history in SQLite with type detection and search."""

    def __init__(self, db_path: str | None = None):
        """Initialize the clipboard manager and ensure the SQLite schema exists."""
        import os

        if db_path is None:
            db_path = os.path.expanduser("~/.offline-ai/clipboard.db")
        self.db_path = db_path
        os.makedirs(os.path.dirname(os.path.abspath(self.db_path)), exist_ok=True)
        self._init_db()

    def _get_conn(self):
        """Open a SQLite connection configured with Row factory."""
        import sqlite3

        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        """Create clipboard_history table and FTS5 search index if missing."""
        with self._get_conn() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS clipboard_history (
                    id INTEGER PRIMARY KEY,
                    content TEXT,
                    content_type TEXT,
                    source_app TEXT,
                    timestamp TEXT,
                    word_count INT,
                    char_count INT
                )
                """
            )
            conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS clipboard_fts USING fts5(
                    content,
                    content_type,
                    source_app,
                    content='clipboard_history',
                    content_rowid='id'
                )
                """
            )
            conn.execute(
                """
                CREATE TRIGGER IF NOT EXISTS clipboard_ai AFTER INSERT ON clipboard_history BEGIN
                    INSERT INTO clipboard_fts(rowid, content, content_type, source_app)
                    VALUES (new.id, new.content, new.content_type, new.source_app);
                END
                """
            )
            conn.execute(
                """
                CREATE TRIGGER IF NOT EXISTS clipboard_ad AFTER DELETE ON clipboard_history BEGIN
                    INSERT INTO clipboard_fts(clipboard_fts, rowid, content, content_type, source_app)
                    VALUES ('delete', old.id, old.content, old.content_type, old.source_app);
                END
                """
            )
            conn.execute(
                """
                CREATE TRIGGER IF NOT EXISTS clipboard_au AFTER UPDATE ON clipboard_history BEGIN
                    INSERT INTO clipboard_fts(clipboard_fts, rowid, content, content_type, source_app)
                    VALUES ('delete', old.id, old.content, old.content_type, old.source_app);
                    INSERT INTO clipboard_fts(rowid, content, content_type, source_app)
                    VALUES (new.id, new.content, new.content_type, new.source_app);
                END
                """
            )
            conn.commit()

    def _query_brain(self, prompt, model="au-assistant:latest"):
        """Query the local Ollama LLM endpoint with a prompt."""
        import urllib.request, json

        try:
            data = json.dumps({"model": model, "prompt": prompt, "stream": False}).encode()
            req = urllib.request.Request(
                "http://localhost:11434/api/generate",
                data=data,
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=120) as resp:
                return json.loads(resp.read().decode()).get("response", "")
        except Exception:
            return "Brain unavailable"

    def _preview(self, content: str, max_len: int = 100) -> str:
        """Build a compact single-line preview string from clipboard content."""
        if not content:
            return ""
        collapsed = " ".join(content.splitlines()).strip()
        if len(collapsed) <= max_len:
            return collapsed
        return collapsed[: max_len - 3] + "..."

    def _get_frontmost_app(self) -> str:
        """Best-effort detection of the active macOS application name."""
        import subprocess

        try:
            res = subprocess.run(
                [
                    "osascript",
                    "-e",
                    'tell application "System Events" to get name of first application process whose frontmost is true',
                ],
                capture_output=True,
                text=True,
                timeout=2,
            )
            if res.returncode == 0:
                app = res.stdout.strip()
                if app:
                    return app
        except Exception:
            pass
        return "Unknown"

    def _detect_content_type(self, content: str) -> str:
        """Classify clipboard content as url, path, code, or text."""
        import json
        import re

        stripped = content.strip()
        if not stripped:
            return "text"

        single_line = "\n" not in stripped and "\r" not in stripped

        if single_line:
            if re.match(r"^(https?|ftp|file)://\S+$", stripped, re.IGNORECASE):
                return "url"
            if re.match(r"^www\.[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(/\S*)?$", stripped, re.IGNORECASE):
                return "url"

            if not stripped.startswith(("//", "/*")):
                if re.match(r"^(~/?|/|\./|\.\./)[^\r\n]*$", stripped) and "://" not in stripped:
                    if len(stripped) <= 512 and not stripped.endswith((";", "{", "}")):
                        return "path"
                if re.match(r"^[A-Za-z]:\\[^\r\n]+$", stripped):
                    return "path"

        if (stripped.startswith("{") and stripped.endswith("}")) or (
            stripped.startswith("[") and stripped.endswith("]")
        ):
            try:
                parsed = json.loads(stripped)
                if isinstance(parsed, (dict, list)):
                    return "code"
            except Exception:
                pass

        code_patterns = [
            r"^\s*#!/",
            r"^\s*(def|class|async\s+def|import|from\s+\S+\s+import)\b",
            r"^\s*(function|const|let|var|export|interface|type)\b",
            r"^\s*(public|private|protected|func|struct|enum|package|fn|impl)\b",
            r"^\s*#include\b",
            r"^\s*(SELECT|INSERT\s+INTO|UPDATE|DELETE\s+FROM|CREATE\s+TABLE)\b",
            r"(=>|->|::|===|!==|&&|\|\|)",
            r"^\s*<[a-zA-Z][^>]*>.*</[a-zA-Z][^>]*>\s*$",
            r";\s*$",
            r"\{\s*$",
        ]
        hits = 0
        lines = stripped.splitlines()
        for pat in code_patterns:
            if re.search(pat, stripped, re.MULTILINE | re.IGNORECASE):
                hits += 1

        if hits >= 2:
            return "code"
        if hits == 1 and (len(lines) >= 2 or re.match(r"^\s*(def|class|import|from|SELECT|#!/|#include)\b", stripped)):
            return "code"

        return "text"

    def _row_to_entry(self, row) -> dict:
        """Convert a SQLite Row into the standard entry dictionary."""
        return {
            "id": row["id"],
            "content_preview": self._preview(row["content"] or ""),
            "content_type": row["content_type"] or "text",
            "timestamp": row["timestamp"] or "",
            "char_count": row["char_count"] or 0,
        }

    def capture(self) -> dict:
        """Read current clipboard via pbpaste and store in DB if different from last entry."""
        import subprocess
        from datetime import datetime

        try:
            res = subprocess.run(
                ["pbpaste"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=5,
            )
            if res.returncode != 0:
                return {"captured": False, "content_preview": "", "content_type": "text", "id": 0}
            content = res.stdout
        except Exception:
            return {"captured": False, "content_preview": "", "content_type": "text", "id": 0}

        if not content:
            return {"captured": False, "content_preview": "", "content_type": "text", "id": 0}

        with self._get_conn() as conn:
            last = conn.execute(
                "SELECT id, content, content_type FROM clipboard_history ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if last is not None and last["content"] == content:
                return {
                    "captured": False,
                    "content_preview": self._preview(content),
                    "content_type": last["content_type"] or "text",
                    "id": last["id"],
                }

            content_type = self._detect_content_type(content)
            source_app = self._get_frontmost_app()
            timestamp = datetime.now().isoformat(timespec="seconds")
            word_count = len(content.split())
            char_count = len(content)

            cur = conn.execute(
                """
                INSERT INTO clipboard_history
                    (content, content_type, source_app, timestamp, word_count, char_count)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (content, content_type, source_app, timestamp, word_count, char_count),
            )
            conn.commit()
            entry_id = cur.lastrowid

        return {
            "captured": True,
            "content_preview": self._preview(content),
            "content_type": content_type,
            "id": entry_id,
        }

    def history(self, limit: int = 20) -> list[dict]:
        """Return recent clipboard entries ordered from newest to oldest."""
        safe_limit = max(0, int(limit))
        if safe_limit == 0:
            return []
        with self._get_conn() as conn:
            rows = conn.execute(
                """
                SELECT id, content, content_type, timestamp, char_count
                FROM clipboard_history
                ORDER BY id DESC
                LIMIT ?
                """,
                (safe_limit,),
            ).fetchall()
        return [self._row_to_entry(row) for row in rows]

    def search(self, query: str, limit: int = 10) -> list[dict]:
        """Full-text search across clipboard history using FTS5 with LIKE fallback."""
        import re

        if not query or not query.strip():
            return []
        safe_limit = max(0, int(limit))
        if safe_limit == 0:
            return []

        results = []
        seen_ids = set()
        tokens = re.findall(r"[A-Za-z0-9_]+", query)

        with self._get_conn() as conn:
            if tokens:
                fts_query = " ".join(f'"{tok}"*' for tok in tokens)
                try:
                    fts_rows = conn.execute(
                        """
                        SELECT h.id, h.content, h.content_type, h.timestamp, h.char_count
                        FROM clipboard_fts f
                        JOIN clipboard_history h ON h.id = f.rowid
                        WHERE clipboard_fts MATCH ?
                        ORDER BY bm25(clipboard_fts), h.id DESC
                        LIMIT ?
                        """,
                        (fts_query, safe_limit),
                    ).fetchall()
                    for row in fts_rows:
                        if row["id"] not in seen_ids:
                            seen_ids.add(row["id"])
                            results.append(self._row_to_entry(row))
                except Exception:
                    pass

            if len(results) < safe_limit:
                escaped = query.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                like_pattern = f"%{escaped}%"
                like_rows = conn.execute(
                    """
                    SELECT id, content, content_type, timestamp, char_count
                    FROM clipboard_history
                    WHERE content LIKE ? ESCAPE '\\'
                       OR content_type LIKE ? ESCAPE '\\'
                       OR source_app LIKE ? ESCAPE '\\'
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (like_pattern, like_pattern, like_pattern, safe_limit),
                ).fetchall()
                for row in like_rows:
                    if row["id"] not in seen_ids:
                        seen_ids.add(row["id"])
                        results.append(self._row_to_entry(row))
                        if len(results) >= safe_limit:
                            break

        return results[:safe_limit]

    def restore(self, entry_id: int) -> dict:
        """Copy a specific history entry back to the macOS clipboard via pbcopy."""
        import subprocess

        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT content FROM clipboard_history WHERE id = ?",
                (int(entry_id),),
            ).fetchone()

        if row is None or row["content"] is None:
            return {"success": False, "content_preview": ""}

        content = row["content"]
        preview = self._preview(content)
        try:
            subprocess.run(
                ["pbcopy"],
                input=content,
                text=True,
                encoding="utf-8",
                check=True,
                timeout=5,
            )
            return {"success": True, "content_preview": preview}
        except Exception:
            return {"success": False, "content_preview": preview}

    def clear(self, days_old: int = 30) -> dict:
        """Delete clipboard history entries older than N days."""
        from datetime import datetime, timedelta

        cutoff = (datetime.now() - timedelta(days=days_old)).isoformat(timespec="seconds")
        with self._get_conn() as conn:
            cur = conn.execute(
                "DELETE FROM clipboard_history WHERE timestamp < ?",
                (cutoff,),
            )
            deleted = cur.rowcount
            conn.commit()
        return {"deleted_count": max(0, deleted)}

    def stats(self) -> dict:
        """Return summary statistics for stored clipboard history."""
        with self._get_conn() as conn:
            agg = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_entries,
                    COALESCE(SUM(char_count), 0) AS total_chars,
                    MIN(timestamp) AS oldest_entry,
                    MAX(timestamp) AS newest_entry
                FROM clipboard_history
                """
            ).fetchone()
            type_rows = conn.execute(
                """
                SELECT content_type, COUNT(*) AS cnt
                FROM clipboard_history
                GROUP BY content_type
                """
            ).fetchall()

        breakdown = {row["content_type"] or "text": row["cnt"] for row in type_rows}
        return {
            "total_entries": agg["total_entries"] or 0,
            "types_breakdown": breakdown,
            "total_chars": agg["total_chars"] or 0,
            "oldest_entry": agg["oldest_entry"] or "",
            "newest_entry": agg["newest_entry"] or "",
        }
