#!/usr/bin/env python3
"""
AU Photo & Handwriting OCR Engine
Provides 100% offline image and handwriting OCR using Apple Vision Framework
with multi-tier fallbacks, SQLite persistence, structured Markdown note export,
and direct AUProjectHub knowledge base ingestion.
"""


class AUPhotoOCR:
    """Offline OCR engine for handwritten notes and photos on macOS Apple Silicon."""

    SUPPORTED_EXTENSIONS = (".png", ".jpg", ".jpeg", ".heic")

    def __init__(self, db_path: str = "", ocr_tool_path: str = "", notes_dir: str = ""):
        """Initialize paths, output directories, and SQLite persistence."""
        import os

        self.db_path = os.path.abspath(
            os.path.expanduser(db_path or "~/.offline-ai/photo_ocr.db")
        )
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)

        self.notes_dir = os.path.abspath(
            os.path.expanduser(notes_dir or "~/Documents/AU_Notes/OCR_Notes")
        )
        os.makedirs(self.notes_dir, exist_ok=True)

        self.ocr_tool_path = self._resolve_ocr_tool(ocr_tool_path)
        self._init_db()

    def _resolve_ocr_tool(self, explicit_path: str = "") -> str:
        """Locate the compiled tools/au-ocr binary."""
        import os

        if explicit_path:
            return os.path.abspath(os.path.expanduser(explicit_path))

        script_dir = os.path.dirname(os.path.abspath(__file__))
        candidates = [
            os.path.abspath(os.path.join(script_dir, "..", "..", "tools", "au-ocr")),
            os.path.abspath(os.path.join(os.getcwd(), "tools", "au-ocr")),
        ]
        for candidate in candidates:
            if os.path.isfile(candidate):
                return candidate
        return candidates[0]

    def _get_conn(self):
        """Open a SQLite connection with row_factory enabled."""
        import sqlite3

        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        """Create SQLite tables for OCR history and batch runs."""
        with self._get_conn() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS ocr_records (
                    id TEXT PRIMARY KEY,
                    image_path TEXT NOT NULL,
                    text TEXT,
                    word_count INTEGER DEFAULT 0,
                    engine TEXT,
                    note_path TEXT,
                    project_id TEXT,
                    success INTEGER DEFAULT 0,
                    error TEXT,
                    created_at REAL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS ocr_batches (
                    id TEXT PRIMARY KEY,
                    directory TEXT NOT NULL,
                    total_files INTEGER DEFAULT 0,
                    succeeded INTEGER DEFAULT 0,
                    failed INTEGER DEFAULT 0,
                    total_words INTEGER DEFAULT 0,
                    created_at REAL
                )
                """
            )
            conn.commit()

    def _record_ocr(
        self,
        image_path: str,
        text: str,
        word_count: int,
        engine: str,
        success: bool,
        error: str = "",
        note_path: str = "",
        project_id: str = "",
    ) -> str:
        """Persist an OCR invocation record to SQLite."""
        import time
        import uuid

        record_id = f"ocr_{uuid.uuid4().hex[:10]}"
        with self._get_conn() as conn:
            conn.execute(
                """
                INSERT INTO ocr_records (
                    id, image_path, text, word_count, engine,
                    note_path, project_id, success, error, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record_id,
                    image_path,
                    text,
                    word_count,
                    engine,
                    note_path,
                    project_id,
                    1 if success else 0,
                    error,
                    time.time(),
                ),
            )
            conn.commit()
        return record_id

    def _query_brain(self, prompt, model="au-assistant:latest"):
        import urllib.request, json
        try:
            data = json.dumps({"model": model, "prompt": prompt, "stream": False}).encode()
            req = urllib.request.Request("http://localhost:11434/api/generate", data=data,
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=120) as resp:
                return json.loads(resp.read().decode()).get("response", "")
        except:
            return "Brain unavailable"

    def _ocr_with_binary(self, image_path: str) -> tuple:
        """Tier 1: Run compiled Swift Apple Vision binary tools/au-ocr."""
        import os
        import subprocess

        if not self.ocr_tool_path or not os.path.isfile(self.ocr_tool_path):
            return False, "", "au-ocr binary not found"
        if not os.access(self.ocr_tool_path, os.X_OK):
            return False, "", "au-ocr binary is not executable"

        try:
            res = subprocess.run(
                [self.ocr_tool_path, image_path],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if res.returncode == 0:
                return True, res.stdout.strip(), ""
            err = res.stderr.strip() or f"au-ocr exited with code {res.returncode}"
            return False, "", err
        except Exception as exc:
            return False, "", f"au-ocr error: {exc}"

    def _ocr_with_osascript(self, image_path: str) -> tuple:
        """Tier 2: Run Apple Vision VNRecognizeTextRequest via osascript."""
        import subprocess

        osa_script = (
            'use framework "Foundation"\n'
            'use framework "Vision"\n'
            'on run argv\n'
            '    set imagePath to item 1 of argv\n'
            '    set imageURL to current application\'s NSURL\'s fileURLWithPath:imagePath\n'
            '    set textReq to current application\'s VNRecognizeTextRequest\'s alloc()\'s init()\n'
            '    textReq\'s setRecognitionLevel:(current application\'s VNRequestTextRecognitionLevelAccurate)\n'
            '    textReq\'s setUsesLanguageCorrection:true\n'
            '    set reqHandler to current application\'s VNImageRequestHandler\'s alloc()\'s initWithURL:imageURL options:(current application\'s NSDictionary\'s dictionary())\n'
            '    set {ok, err} to reqHandler\'s performRequests:{textReq} |error|:(reference)\n'
            '    if not ok then error (err\'s localizedDescription() as text)\n'
            '    set obsList to textReq\'s results()\n'
            '    set outLines to {}\n'
            '    repeat with obs in obsList\n'
            '        set candidates to obs\'s topCandidates:1\n'
            '        if (count of candidates) > 0 then\n'
            '            set end of outLines to ((item 1 of candidates)\'s |string|() as text)\n'
            '        end if\n'
            '    end repeat\n'
            '    set AppleScript\'s text item delimiters to linefeed\n'
            '    return outLines as text\n'
            'end run'
        )
        try:
            res = subprocess.run(
                ["osascript", "-e", osa_script, image_path],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if res.returncode == 0:
                return True, res.stdout.strip(), ""
            err = res.stderr.strip() or f"osascript exited with code {res.returncode}"
            return False, "", err
        except Exception as exc:
            return False, "", f"osascript Vision error: {exc}"

    def _ocr_with_shortcuts(self, image_path: str) -> tuple:
        """Tier 3: Fallback using Apple Shortcuts CLI (and screencapture if requested)."""
        import os
        import subprocess
        import tempfile

        target_path = image_path
        temp_capture = ""
        try:
            if image_path == "screen":
                fd, temp_capture = tempfile.mkstemp(prefix="au_ocr_screen_", suffix=".png")
                os.close(fd)
                subprocess.run(
                    ["screencapture", "-x", temp_capture],
                    check=True,
                    capture_output=True,
                    timeout=10,
                )
                target_path = temp_capture

            res = subprocess.run(
                ["shortcuts", "run", "OCR Image", "-i", target_path],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if res.returncode == 0:
                return True, res.stdout.strip(), ""
            err = res.stderr.strip() or f"shortcuts exited with code {res.returncode}"
            return False, "", err
        except Exception as exc:
            return False, "", f"shortcuts fallback error: {exc}"
        finally:
            if temp_capture and os.path.exists(temp_capture):
                try:
                    os.remove(temp_capture)
                except OSError:
                    pass

    def ocr_image(self, path: str) -> dict:
        """Extract text from an image using au-ocr, osascript Vision, or shortcuts fallback."""
        import os
        import subprocess
        import tempfile

        if not path or not isinstance(path, str):
            err = "Invalid image path"
            self._record_ocr(str(path), "", 0, "none", False, error=err)
            return {
                "success": False,
                "text": "",
                "word_count": 0,
                "image_path": str(path or ""),
                "error": err,
            }

        temp_screen = ""
        if path.strip().lower() == "screen":
            try:
                fd, temp_screen = tempfile.mkstemp(prefix="au_ocr_screen_", suffix=".png")
                os.close(fd)
                subprocess.run(
                    ["screencapture", "-x", temp_screen],
                    check=True,
                    capture_output=True,
                    timeout=10,
                )
                abs_path = temp_screen
            except Exception as exc:
                err = f"screencapture failed: {exc}"
                self._record_ocr("screen", "", 0, "screencapture", False, error=err)
                return {
                    "success": False,
                    "text": "",
                    "word_count": 0,
                    "image_path": "screen",
                    "error": err,
                }
        else:
            abs_path = os.path.abspath(os.path.expanduser(path))
            if not os.path.isfile(abs_path):
                err = f"Image file not found: {abs_path}"
                self._record_ocr(abs_path, "", 0, "none", False, error=err)
                return {
                    "success": False,
                    "text": "",
                    "word_count": 0,
                    "image_path": abs_path,
                    "error": err,
                }

        errors = []
        engines = (
            ("au-ocr", self._ocr_with_binary),
            ("osascript-vision", self._ocr_with_osascript),
            ("shortcuts", self._ocr_with_shortcuts),
        )

        try:
            for engine_name, fn in engines:
                ok, text, err = fn(abs_path)
                if ok:
                    word_count = len(text.split())
                    self._record_ocr(abs_path, text, word_count, engine_name, True)
                    return {
                        "success": True,
                        "text": text,
                        "word_count": word_count,
                        "image_path": abs_path,
                    }
                if err:
                    errors.append(f"{engine_name}: {err}")

            combined_err = "; ".join(errors) or "All OCR backends failed"
            self._record_ocr(abs_path, "", 0, "failed", False, error=combined_err)
            return {
                "success": False,
                "text": "",
                "word_count": 0,
                "image_path": abs_path,
                "error": combined_err,
            }
        finally:
            if temp_screen and os.path.exists(temp_screen):
                try:
                    os.remove(temp_screen)
                except OSError:
                    pass

    def _format_markdown_notes(self, raw_text: str, note_title: str, image_path: str) -> str:
        """Convert raw OCR text to structured Markdown via local brain with clean fallback."""
        from datetime import datetime
        import os

        captured_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        word_count = len(raw_text.split())
        source_name = os.path.basename(image_path)

        structured_body = ""
        if raw_text.strip():
            prompt = (
                "You are an expert note-taking assistant. Convert the following raw OCR text "
                "from a handwritten note or photo into clean, well-structured Markdown.\n"
                "- Fix obvious OCR character glitches while preserving exact meaning and facts.\n"
                "- Organize into clear headings, bullet points, numbered lists, or code/math blocks where appropriate.\n"
                "- End with a short '## Key Takeaways' section.\n"
                "- Output ONLY the Markdown content.\n\n"
                f"Title: {note_title}\n"
                f"Raw OCR Text:\n{raw_text[:6000]}"
            )
            llm_reply = self._query_brain(prompt)
            if llm_reply and llm_reply.strip() != "Brain unavailable":
                structured_body = llm_reply.strip()

        if not structured_body:
            lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
            if lines:
                formatted_lines = "\n".join(f"- {line}" for line in lines)
            else:
                formatted_lines = "_No readable text detected in image._"
            structured_body = (
                f"## Extracted Content\n\n{formatted_lines}\n\n"
                f"## Raw Text\n\n```text\n{raw_text}\n```"
            )

        return (
            f"# {note_title}\n\n"
            f"- **Source Image:** `{source_name}`\n"
            f"- **Image Path:** `{image_path}`\n"
            f"- **Captured:** {captured_at}\n"
            f"- **Word Count:** {word_count}\n\n"
            f"---\n\n"
            f"{structured_body}\n"
        )

    def ocr_to_notes(self, image_path: str, title: str = "") -> dict:
        """OCR an image, structure into Markdown notes, and save under ~/Documents/AU_Notes/OCR_Notes/."""
        from datetime import datetime
        import os
        import re

        ocr_res = self.ocr_image(image_path)
        if not ocr_res.get("success"):
            return {
                "success": False,
                "text": "",
                "note_path": "",
                "word_count": 0,
                "error": ocr_res.get("error", "OCR failed"),
            }

        raw_title = title.strip() if title and title.strip() else os.path.splitext(os.path.basename(ocr_res["image_path"]))[0]
        safe_title = re.sub(r"[^a-zA-Z0-9_-]+", "_", raw_title).strip("_") or "Untitled"
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        os.makedirs(self.notes_dir, exist_ok=True)
        note_filename = f"OCR_{safe_title}_{timestamp}.md"
        note_path = os.path.join(self.notes_dir, note_filename)

        markdown_doc = self._format_markdown_notes(
            ocr_res["text"],
            title.strip() or raw_title,
            ocr_res["image_path"],
        )

        with open(note_path, "w", encoding="utf-8") as f:
            f.write(markdown_doc)

        self._record_ocr(
            ocr_res["image_path"],
            ocr_res["text"],
            ocr_res["word_count"],
            "ocr_to_notes",
            True,
            note_path=note_path,
        )

        return {
            "success": True,
            "text": ocr_res["text"],
            "note_path": note_path,
            "word_count": ocr_res["word_count"],
        }

    def ocr_to_project(self, image_path: str, project_id: str) -> dict:
        """OCR an image and ingest its extracted text into an AUProjectHub project."""
        import os
        import sys

        if not project_id or not isinstance(project_id, str):
            return {
                "success": False,
                "text": "",
                "project_id": str(project_id or ""),
                "chunks_indexed": 0,
                "error": "project_id is required",
            }

        ocr_res = self.ocr_image(image_path)
        if not ocr_res.get("success"):
            return {
                "success": False,
                "text": "",
                "project_id": project_id,
                "chunks_indexed": 0,
                "error": ocr_res.get("error", "OCR failed"),
            }

        text = ocr_res["text"]
        if not text.strip():
            return {
                "success": False,
                "text": "",
                "project_id": project_id,
                "chunks_indexed": 0,
                "error": "No readable text detected in image",
            }

        script_dir = os.path.dirname(os.path.abspath(__file__))
        if script_dir not in sys.path:
            sys.path.insert(0, script_dir)

        from au_projects import AUProjectHub

        hub = AUProjectHub()
        source_title = f"OCR: {os.path.basename(ocr_res['image_path'])}"
        add_res = hub.add_source(
            project_id,
            "text",
            source_path_or_url=ocr_res["image_path"],
            title=source_title,
            content=text,
        )

        chunks_indexed = 1
        if isinstance(add_res, dict):
            chunks_indexed = int(add_res.get("chunks_count", 1) or 1)
            source_id = add_res.get("id")
            if source_id and hasattr(hub, "_get_conn"):
                try:
                    with hub._get_conn() as conn:
                        row = conn.execute(
                            "SELECT COUNT(*) AS cnt FROM source_chunks WHERE source_id = ?",
                            (source_id,),
                        ).fetchone()
                        if row is not None:
                            chunks_indexed = int(row["cnt"])
                except Exception:
                    pass

        self._record_ocr(
            ocr_res["image_path"],
            text,
            ocr_res["word_count"],
            "ocr_to_project",
            True,
            project_id=project_id,
        )

        return {
            "success": True,
            "text": text,
            "project_id": project_id,
            "chunks_indexed": chunks_indexed,
        }

    def batch_ocr(self, directory: str) -> dict:
        """OCR all supported image files (.png, .jpg, .jpeg, .heic) in a directory."""
        import os
        import time
        import uuid

        dir_path = os.path.abspath(os.path.expanduser(directory or ""))
        if not os.path.isdir(dir_path):
            return {
                "success": False,
                "directory": dir_path,
                "total_files": 0,
                "succeeded": 0,
                "failed": 0,
                "total_words": 0,
                "combined_text": "",
                "results": [],
                "error": f"Directory not found: {dir_path}",
            }

        image_files = []
        for entry in sorted(os.listdir(dir_path)):
            full_path = os.path.join(dir_path, entry)
            if os.path.isfile(full_path) and os.path.splitext(entry)[1].lower() in self.SUPPORTED_EXTENSIONS:
                image_files.append(full_path)

        results = []
        text_blocks = []
        succeeded = 0
        failed = 0
        total_words = 0

        for img_path in image_files:
            res = self.ocr_image(img_path)
            results.append(res)
            if res.get("success"):
                succeeded += 1
                total_words += int(res.get("word_count", 0))
                if res.get("text"):
                    text_blocks.append(f"--- {os.path.basename(img_path)} ---\n{res['text']}")
            else:
                failed += 1

        combined_text = "\n\n".join(text_blocks)
        batch_id = f"batch_{uuid.uuid4().hex[:10]}"
        with self._get_conn() as conn:
            conn.execute(
                """
                INSERT INTO ocr_batches (
                    id, directory, total_files, succeeded, failed, total_words, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (batch_id, dir_path, len(image_files), succeeded, failed, total_words, time.time()),
            )
            conn.commit()

        return {
            "success": succeeded > 0 or len(image_files) == 0,
            "directory": dir_path,
            "total_files": len(image_files),
            "succeeded": succeeded,
            "failed": failed,
            "total_words": total_words,
            "combined_text": combined_text,
            "results": results,
        }

    def get_history(self, limit: int = 20) -> list:
        """Return recent OCR records from SQLite persistence."""
        with self._get_conn() as conn:
            rows = conn.execute(
                """
                SELECT id, image_path, word_count, engine, note_path, project_id, success, error, created_at
                FROM ocr_records
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (max(1, int(limit)),),
            ).fetchall()
            return [dict(r) for r in rows]
