#!/usr/bin/env python3
class AUFileOrganizer:
    """Smart file auto-organizer for macOS directories such as ~/Downloads."""

    _DEFAULT_RULES = {
        "PDFs": [".pdf"],
        "Images": [".png", ".jpg", ".jpeg", ".gif", ".heic", ".webp"],
        "Documents": [".doc", ".docx", ".txt", ".rtf", ".md", ".pages"],
        "Spreadsheets": [".xls", ".xlsx", ".csv", ".numbers"],
        "Code": [".py", ".js", ".ts", ".swift", ".java", ".c", ".cpp", ".html", ".css"],
        "Videos": [".mp4", ".mov", ".avi", ".mkv"],
        "Audio": [".mp3", ".wav", ".aac", ".m4a", ".flac"],
        "Archives": [".zip", ".tar", ".gz", ".rar", ".7z"],
        "Installers": [".dmg", ".pkg", ".app"],
    }
    _RECENT_THRESHOLD_SECONDS = 300

    def __init__(
        self,
        config_path: str = "~/.offline-ai/organizer_rules.json",
        db_path: str = "~/.offline-ai/organizer.db",
    ):
        """Initialize organizer paths, rules config, and SQLite move-log database."""
        import json
        import os

        self.config_path = os.path.expanduser(config_path)
        self.db_path = os.path.expanduser(db_path)

        os.makedirs(os.path.dirname(self.config_path), exist_ok=True)
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)

        self._init_db()

        if not os.path.exists(self.config_path):
            with open(self.config_path, "w", encoding="utf-8") as fh:
                json.dump(self._DEFAULT_RULES, fh, indent=2)

    def _query_brain(self, prompt, model="au-assistant:latest"):
        """Query the local Ollama LLM endpoint."""
        import json
        import urllib.request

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

    def _init_db(self) -> None:
        """Create SQLite tables for tracking organize batches and file moves."""
        import sqlite3

        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS organize_batches (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    target_dir TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    undone INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS move_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    batch_id INTEGER NOT NULL,
                    source_path TEXT NOT NULL,
                    dest_path TEXT NOT NULL,
                    category TEXT NOT NULL,
                    FOREIGN KEY (batch_id) REFERENCES organize_batches(id)
                )
                """
            )
            conn.commit()

    def _normalize_rules(self, rules: dict) -> dict:
        """Normalize category extension mappings to lowercase with leading dots."""
        normalized = {}
        for category, extensions in rules.items():
            cat_name = str(category).strip()
            if not cat_name or not isinstance(extensions, (list, tuple, set)):
                continue
            clean_exts = []
            for ext in extensions:
                ext_str = str(ext).strip().lower()
                if not ext_str:
                    continue
                if not ext_str.startswith("."):
                    ext_str = "." + ext_str
                if ext_str not in clean_exts:
                    clean_exts.append(ext_str)
            normalized[cat_name] = clean_exts
        return normalized

    def get_rules(self) -> dict:
        """Return current sorting rules from config, falling back to defaults."""
        import json
        import os

        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, "r", encoding="utf-8") as fh:
                    loaded = json.load(fh)
                if isinstance(loaded, dict):
                    return self._normalize_rules(loaded)
            except (OSError, ValueError):
                pass
        return {k: list(v) for k, v in self._DEFAULT_RULES.items()}

    def set_rules(self, rules: dict) -> dict:
        """Validate and persist custom sorting rules to organizer_rules.json."""
        import json
        import os

        if not isinstance(rules, dict):
            return {"success": False, "error": "Rules must be a dictionary"}

        normalized = self._normalize_rules(rules)
        os.makedirs(os.path.dirname(self.config_path), exist_ok=True)
        with open(self.config_path, "w", encoding="utf-8") as fh:
            json.dump(normalized, fh, indent=2)

        return {"success": True, "rules": normalized, "config_path": self.config_path}

    def _build_ext_map(self, rules: dict) -> dict:
        """Build a reverse lookup mapping file extension to category folder name."""
        ext_map = {}
        for category, extensions in rules.items():
            for ext in extensions:
                if ext not in ext_map:
                    ext_map[ext] = category
        return ext_map

    def _match_category(self, filename: str, ext_map: dict) -> str | None:
        """Match a filename against extension rules, supporting multi-dot suffixes."""
        import os

        lower_name = filename.lower()
        multi_dot_exts = sorted(
            (ext for ext in ext_map if ext.count(".") > 1),
            key=len,
            reverse=True,
        )
        for ext in multi_dot_exts:
            if lower_name.endswith(ext) and len(lower_name) > len(ext):
                return ext_map[ext]

        _, ext = os.path.splitext(lower_name)
        return ext_map.get(ext)

    def _unique_path(self, target_path: str) -> str:
        """Return a non-colliding path by appending a numeric suffix if needed."""
        import os

        if not os.path.exists(target_path):
            return target_path

        directory = os.path.dirname(target_path)
        basename = os.path.basename(target_path)
        stem, ext = os.path.splitext(basename)
        counter = 1
        while True:
            candidate = os.path.join(directory, f"{stem}_{counter}{ext}")
            if not os.path.exists(candidate):
                return candidate
            counter += 1

    def _scan_directory(self, directory: str) -> tuple:
        """Scan target directory and classify entries without modifying the filesystem."""
        import os
        import time

        target_dir = os.path.expanduser(directory)
        if not os.path.isdir(target_dir):
            return target_dir, [], 0, f"Directory does not exist: {target_dir}"

        rules = self.get_rules()
        ext_map = self._build_ext_map(rules)
        category_names = set(rules.keys())
        now = time.time()

        items = []
        total_files = 0

        with os.scandir(target_dir) as entries:
            sorted_entries = sorted(entries, key=lambda e: e.name.lower())

        for entry in sorted_entries:
            if entry.name.startswith(".") or entry.is_symlink():
                continue

            is_dir = entry.is_dir()
            matched_category = self._match_category(entry.name, ext_map)

            if is_dir:
                # Allow macOS bundle directories such as .app, skip regular folders.
                if entry.name in category_names or matched_category is None:
                    continue

            total_files += 1

            try:
                mtime = entry.stat().st_mtime
            except OSError as exc:
                items.append(
                    {
                        "file": entry.name,
                        "source": entry.path,
                        "status": "skipped",
                        "reason": str(exc),
                    }
                )
                continue

            if now - mtime < self._RECENT_THRESHOLD_SECONDS:
                items.append(
                    {
                        "file": entry.name,
                        "source": entry.path,
                        "status": "skipped",
                        "reason": "modified within last 5 minutes",
                    }
                )
                continue

            if matched_category is None:
                items.append(
                    {
                        "file": entry.name,
                        "source": entry.path,
                        "status": "skipped",
                        "reason": "no matching rule",
                    }
                )
                continue

            planned_dest = os.path.join(target_dir, matched_category, entry.name)
            items.append(
                {
                    "file": entry.name,
                    "source": entry.path,
                    "destination": planned_dest,
                    "category": matched_category,
                    "status": "move",
                }
            )

        return target_dir, items, total_files, None

    def preview(self, directory: str = "~/Downloads") -> dict:
        """Show what would be organized without moving any files."""
        _, items, total_files, error = self._scan_directory(directory)
        if error:
            return {"actions": [], "total_files": 0, "error": error}

        actions = [
            {
                "file": item["file"],
                "source": item["source"],
                "destination": self._unique_path(item["destination"]),
                "category": item["category"],
            }
            for item in items
            if item["status"] == "move"
        ]
        return {"actions": actions, "total_files": total_files}

    def organize(self, directory: str = "~/Downloads") -> dict:
        """Scan directory and move matching files into categorized subfolders."""
        import os
        import shutil
        import sqlite3
        import time

        target_dir, items, _, error = self._scan_directory(directory)
        if error:
            return {
                "success": False,
                "moved": 0,
                "skipped": 0,
                "details": [],
                "error": error,
            }

        moved = 0
        skipped = 0
        details = []
        moved_records = []

        for item in items:
            if item["status"] == "skipped":
                skipped += 1
                details.append(item)
                continue

            dest_dir = os.path.dirname(item["destination"])
            try:
                os.makedirs(dest_dir, exist_ok=True)
                dest_path = self._unique_path(item["destination"])
                shutil.move(item["source"], dest_path)
            except OSError as exc:
                skipped += 1
                details.append(
                    {
                        "file": item["file"],
                        "source": item["source"],
                        "status": "skipped",
                        "reason": str(exc),
                    }
                )
                continue

            moved += 1
            moved_records.append((item["source"], dest_path, item["category"]))
            details.append(
                {
                    "file": item["file"],
                    "source": item["source"],
                    "destination": dest_path,
                    "category": item["category"],
                    "status": "moved",
                }
            )

        if moved_records:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.execute(
                    "INSERT INTO organize_batches (target_dir, created_at, undone) VALUES (?, ?, 0)",
                    (target_dir, time.time()),
                )
                batch_id = cursor.lastrowid
                conn.executemany(
                    "INSERT INTO move_logs (batch_id, source_path, dest_path, category) VALUES (?, ?, ?, ?)",
                    [(batch_id, src, dst, cat) for src, dst, cat in moved_records],
                )
                conn.commit()

        return {
            "success": True,
            "moved": moved,
            "skipped": skipped,
            "details": details,
        }

    def undo_last(self) -> dict:
        """Undo the most recent organize operation using the SQLite move log."""
        import os
        import shutil
        import sqlite3

        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT id FROM organize_batches WHERE undone = 0 ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if not row:
                return {"undone": 0}

            batch_id = row[0]
            moves = conn.execute(
                "SELECT source_path, dest_path FROM move_logs WHERE batch_id = ? ORDER BY id DESC",
                (batch_id,),
            ).fetchall()

            undone = 0
            for source_path, dest_path in moves:
                if not os.path.exists(dest_path):
                    continue
                os.makedirs(os.path.dirname(source_path), exist_ok=True)
                restore_path = self._unique_path(source_path)
                try:
                    shutil.move(dest_path, restore_path)
                    undone += 1
                    dest_dir = os.path.dirname(dest_path)
                    if os.path.isdir(dest_dir) and not os.listdir(dest_dir):
                        os.rmdir(dest_dir)
                except OSError:
                    continue

            conn.execute(
                "UPDATE organize_batches SET undone = 1 WHERE id = ?",
                (batch_id,),
            )
            conn.commit()

        return {"undone": undone}
