#!/usr/bin/env python3
"""AU Screen Recorder and Tutorial Maker for macOS."""


class AUScreenRecorder:
    """Screen recording, screenshot sequence capture, HTML tutorial generation, and voice narration for macOS."""

    def __init__(self, output_dir: str = None, db_path: str = None):
        """Initialize recorder paths, output directory, and SQLite persistence."""
        import os

        self.output_dir = os.path.expanduser(output_dir or "~/Documents/AU_Notes/Recordings")
        os.makedirs(self.output_dir, exist_ok=True)

        db_dir = os.path.expanduser("~/.offline-ai")
        os.makedirs(db_dir, exist_ok=True)
        self.db_path = os.path.expanduser(db_path or os.path.join(db_dir, "screen_recorder.db"))

        self._process = None
        self._current_recording_path = None
        self._recording_started_at = None
        self._recording_start_ts = None
        self._recording_id = None

        self._init_db()

    def _get_conn(self):
        """Create and return a SQLite database connection."""
        import sqlite3

        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        """Initialize SQLite tables for recordings, screenshots, tutorials, and narrations."""
        with self._get_conn() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS recordings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    recording_path TEXT NOT NULL,
                    duration_requested INTEGER,
                    duration_actual REAL,
                    audio INTEGER DEFAULT 0,
                    status TEXT NOT NULL,
                    started_at TEXT,
                    ended_at TEXT,
                    narration_path TEXT,
                    created_at REAL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS screenshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    screenshot_path TEXT NOT NULL,
                    sequence_id TEXT,
                    step_index INTEGER,
                    caption TEXT,
                    created_at REAL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS tutorials (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    tutorial_path TEXT NOT NULL,
                    steps_count INTEGER DEFAULT 0,
                    steps_json TEXT,
                    created_at REAL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS narrations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    recording_path TEXT,
                    narration_path TEXT NOT NULL,
                    merged_path TEXT,
                    text_content TEXT,
                    created_at REAL
                )
                """
            )
            conn.commit()

    def _query_brain(self, prompt, model="au-assistant:latest"):
        """Query local Ollama model and return response text."""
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

    def start(self, duration: int = 60, audio: bool = False) -> dict:
        """Start screen recording using macOS screencapture -v in a subprocess."""
        import os
        import subprocess
        import time
        from datetime import datetime

        if self._process is not None and self._process.poll() is None:
            return {
                "success": False,
                "recording_path": self._current_recording_path or "",
                "duration": int(duration),
                "started_at": self._recording_started_at or "",
                "error": "A recording is already in progress",
            }

        os.makedirs(self.output_dir, exist_ok=True)
        now = datetime.now()
        timestamp = now.strftime("%Y%m%d_%H%M%S")
        started_at = now.isoformat()
        recording_path = os.path.join(self.output_dir, f"Recording_{timestamp}.mov")

        cmd = ["screencapture", "-v", "-C"]
        if audio:
            cmd.append("-g")
        cmd.extend(["-T", str(int(duration)), recording_path])

        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
        except Exception as exc:
            with self._get_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO recordings (
                        recording_path, duration_requested, audio, status, started_at, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (recording_path, int(duration), 1 if audio else 0, "failed", started_at, time.time()),
                )
                conn.commit()
            return {
                "success": False,
                "recording_path": recording_path,
                "duration": int(duration),
                "started_at": started_at,
                "error": str(exc),
            }

        start_ts = time.time()
        self._process = proc
        self._current_recording_path = recording_path
        self._recording_started_at = started_at
        self._recording_start_ts = start_ts

        with self._get_conn() as conn:
            cursor = conn.execute(
                """
                INSERT INTO recordings (
                    recording_path, duration_requested, audio, status, started_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (recording_path, int(duration), 1 if audio else 0, "recording", started_at, start_ts),
            )
            self._recording_id = cursor.lastrowid
            conn.commit()

        return {
            "success": True,
            "recording_path": recording_path,
            "duration": int(duration),
            "started_at": started_at,
        }

    def stop(self) -> dict:
        """Stop the current screen recording by sending SIGINT to the screencapture process."""
        import signal
        import subprocess
        import time
        from datetime import datetime

        if self._process is None:
            return {
                "success": False,
                "recording_path": self._current_recording_path or "",
                "duration_actual": 0.0,
                "error": "No active recording",
            }

        recording_path = self._current_recording_path or ""
        start_ts = self._recording_start_ts or time.time()
        proc = self._process
        rec_id = self._recording_id
        success = True

        try:
            if proc.poll() is None:
                proc.send_signal(signal.SIGINT)
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.terminate()
                    proc.wait(timeout=5)
        except Exception:
            success = False

        duration_actual = round(max(0.0, time.time() - start_ts), 2)
        ended_at = datetime.now().isoformat()

        if rec_id is not None:
            with self._get_conn() as conn:
                conn.execute(
                    """
                    UPDATE recordings
                    SET duration_actual = ?, status = ?, ended_at = ?
                    WHERE id = ?
                    """,
                    (duration_actual, "stopped" if success else "failed", ended_at, rec_id),
                )
                conn.commit()

        self._process = None
        self._current_recording_path = None
        self._recording_started_at = None
        self._recording_start_ts = None
        self._recording_id = None

        return {
            "success": success,
            "recording_path": recording_path,
            "duration_actual": duration_actual,
        }

    def screenshot_sequence(self, count: int = 5, interval: float = 2.0) -> dict:
        """Capture N screenshots separated by interval seconds and save them to Recordings."""
        import os
        import subprocess
        import time
        import uuid
        from datetime import datetime

        os.makedirs(self.output_dir, exist_ok=True)
        total = max(0, int(count))
        delay = max(0.0, float(interval))
        sequence_id = f"seq_{uuid.uuid4().hex[:8]}"
        screenshots = []

        for idx in range(1, total + 1):
            ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:18]
            shot_path = os.path.join(self.output_dir, f"Screenshot_{ts}_{idx:02d}.png")
            try:
                res = subprocess.run(
                    ["screencapture", "-x", shot_path],
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                if res.returncode == 0:
                    screenshots.append(shot_path)
                    with self._get_conn() as conn:
                        conn.execute(
                            """
                            INSERT INTO screenshots (
                                screenshot_path, sequence_id, step_index, caption, created_at
                            ) VALUES (?, ?, ?, ?, ?)
                            """,
                            (shot_path, sequence_id, idx, f"Sequence capture {idx}/{total}", time.time()),
                        )
                        conn.commit()
            except Exception:
                pass

            if idx < total and delay > 0:
                time.sleep(delay)

        return {
            "success": len(screenshots) == total and total > 0,
            "screenshots": screenshots,
            "count": len(screenshots),
        }

    def create_tutorial(self, title: str, steps: list) -> dict:
        """Capture a screenshot for each step, annotate it, and generate an HTML tutorial page."""
        import base64
        import html
        import json
        import os
        import re
        import subprocess
        import time
        import uuid
        from datetime import datetime

        os.makedirs(self.output_dir, exist_ok=True)
        clean_title = (title or "Tutorial").strip()
        safe_title = re.sub(r"[^a-zA-Z0-9_-]+", "_", clean_title).strip("_") or "Tutorial"
        now = datetime.now()
        timestamp = now.strftime("%Y%m%d_%H%M%S")
        sequence_id = f"tut_{uuid.uuid4().hex[:8]}"

        tutorial_filename = f"Tutorial_{safe_title}_{timestamp}.html"
        tutorial_path = os.path.join(self.output_dir, tutorial_filename)

        step_items = []
        raw_steps = list(steps or [])

        for idx, step in enumerate(raw_steps, start=1):
            if isinstance(step, dict):
                step_text = str(step.get("text") or step.get("instruction") or step.get("title") or step)
            else:
                step_text = str(step)

            shot_filename = f"Tutorial_{safe_title}_{timestamp}_step_{idx:02d}.png"
            shot_path = os.path.join(self.output_dir, shot_filename)
            captured = False

            try:
                res = subprocess.run(
                    ["screencapture", "-x", shot_path],
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                captured = res.returncode == 0
            except Exception:
                captured = False

            with self._get_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO screenshots (
                        screenshot_path, sequence_id, step_index, caption, created_at
                    ) VALUES (?, ?, ?, ?, ?)
                    """,
                    (shot_path, sequence_id, idx, step_text, time.time()),
                )
                conn.commit()

            img_src = shot_filename
            if os.path.exists(shot_path):
                try:
                    with open(shot_path, "rb") as img_f:
                        encoded = base64.b64encode(img_f.read()).decode("ascii")
                    img_src = f"data:image/png;base64,{encoded}"
                except Exception:
                    img_src = shot_filename

            step_items.append(
                {
                    "index": idx,
                    "text": step_text,
                    "shot_path": shot_path,
                    "shot_filename": shot_filename,
                    "img_src": img_src,
                    "captured": captured,
                }
            )

        step_cards_html = []
        for item in step_items:
            escaped_text = html.escape(item["text"])
            escaped_src = html.escape(item["img_src"])
            escaped_file = html.escape(item["shot_filename"])
            idx = item["index"]
            step_cards_html.append(
                f"""
        <section class="step-card" id="step-{idx}">
          <div class="step-header">
            <span class="step-badge">Step {idx}</span>
            <p class="step-instruction">{escaped_text}</p>
          </div>
          <figure class="screenshot-frame">
            <div class="annotation-banner">
              <span class="annotation-tag">Step {idx}</span>
              <span class="annotation-text">{escaped_text}</span>
            </div>
            <img src="{escaped_src}" alt="Step {idx}: {escaped_text}" loading="lazy">
            <figcaption>Capture file: {escaped_file}</figcaption>
          </figure>
        </section>"""
            )

        escaped_title = html.escape(clean_title)
        generated_at = now.strftime("%Y-%m-%d %H:%M:%S")
        steps_count = len(step_items)
        cards_markup = "\n".join(step_cards_html) if step_cards_html else "<p class=\"empty\">No steps provided.</p>"

        html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{escaped_title} — AU Tutorial</title>
  <style>
    :root {{
      --bg: #0f1117;
      --surface: #171b24;
      --surface-2: #1f2533;
      --border: #2c3446;
      --text: #e6edf5;
      --muted: #9aa7b8;
      --accent: #4f9cf9;
      --accent-soft: rgba(79, 156, 249, 0.16);
    }}
    * {{
      box-sizing: border-box;
      margin: 0;
      padding: 0;
    }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.6;
      padding: 36px 20px 64px;
    }}
    .container {{
      max-width: 960px;
      margin: 0 auto;
    }}
    header.hero {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 16px;
      padding: 28px 32px;
      margin-bottom: 28px;
    }}
    .pill {{
      display: inline-block;
      padding: 4px 12px;
      border-radius: 999px;
      background: var(--accent-soft);
      color: var(--accent);
      font-size: 12px;
      font-weight: 600;
      letter-spacing: 0.04em;
      text-transform: uppercase;
      margin-bottom: 10px;
    }}
    h1 {{
      font-size: 28px;
      font-weight: 700;
      margin-bottom: 8px;
    }}
    .meta {{
      color: var(--muted);
      font-size: 14px;
    }}
    .step-card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 16px;
      padding: 24px;
      margin-bottom: 24px;
    }}
    .step-header {{
      display: flex;
      align-items: flex-start;
      gap: 14px;
      margin-bottom: 16px;
    }}
    .step-badge {{
      flex-shrink: 0;
      background: var(--accent);
      color: #09111d;
      font-weight: 700;
      font-size: 13px;
      padding: 5px 12px;
      border-radius: 999px;
    }}
    .step-instruction {{
      font-size: 17px;
      font-weight: 500;
      color: var(--text);
    }}
    .screenshot-frame {{
      position: relative;
      background: var(--surface-2);
      border: 1px solid var(--border);
      border-radius: 12px;
      overflow: hidden;
    }}
    .annotation-banner {{
      display: flex;
      align-items: center;
      gap: 10px;
      padding: 10px 14px;
      background: rgba(15, 17, 23, 0.88);
      border-bottom: 1px solid var(--border);
      font-size: 13px;
    }}
    .annotation-tag {{
      background: var(--accent-soft);
      color: var(--accent);
      padding: 2px 8px;
      border-radius: 6px;
      font-weight: 600;
      white-space: nowrap;
    }}
    .annotation-text {{
      color: var(--text);
    }}
    .screenshot-frame img {{
      display: block;
      width: 100%;
      height: auto;
      background: #0b0d12;
    }}
    figcaption {{
      padding: 8px 14px;
      font-size: 12px;
      color: var(--muted);
      border-top: 1px solid var(--border);
    }}
    .empty {{
      color: var(--muted);
      text-align: center;
      padding: 32px;
    }}
    footer {{
      text-align: center;
      color: var(--muted);
      font-size: 12px;
      margin-top: 28px;
    }}
  </style>
</head>
<body>
  <div class="container">
    <header class="hero">
      <span class="pill">AU Interactive Tutorial</span>
      <h1>{escaped_title}</h1>
      <p class="meta">{steps_count} step(s) • Generated locally on {generated_at}</p>
    </header>
    <main>
{cards_markup}
    </main>
    <footer>
      Created by AU Screen Recorder • Stored in ~/Documents/AU_Notes/Recordings/
    </footer>
  </div>
</body>
</html>
"""

        try:
            with open(tutorial_path, "w", encoding="utf-8") as fh:
                fh.write(html_doc)
        except Exception as exc:
            return {
                "success": False,
                "tutorial_path": tutorial_path,
                "steps_count": steps_count,
                "error": str(exc),
            }

        with self._get_conn() as conn:
            conn.execute(
                """
                INSERT INTO tutorials (title, tutorial_path, steps_count, steps_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    clean_title,
                    tutorial_path,
                    steps_count,
                    json.dumps([item["text"] for item in step_items]),
                    time.time(),
                ),
            )
            conn.commit()

        return {
            "success": True,
            "tutorial_path": tutorial_path,
            "steps_count": steps_count,
        }

    def add_narration(self, recording_path: str, text: str) -> dict:
        """Generate narration audio (.aiff) using macOS say and merge or save alongside recording."""
        import os
        import re
        import shutil
        import subprocess
        import time
        from datetime import datetime

        os.makedirs(self.output_dir, exist_ok=True)
        base = os.path.splitext(os.path.basename(recording_path or "Recording"))[0]
        safe_base = re.sub(r"[^a-zA-Z0-9_-]+", "_", base).strip("_") or "Recording"
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        narration_path = os.path.join(self.output_dir, f"{safe_base}_narration_{timestamp}.aiff")

        try:
            res = subprocess.run(
                ["say", "-o", narration_path, str(text or "")],
                capture_output=True,
                text=True,
                timeout=120,
            )
        except Exception as exc:
            return {
                "success": False,
                "narration_path": narration_path,
                "error": str(exc),
            }

        if res.returncode != 0:
            return {
                "success": False,
                "narration_path": narration_path,
                "error": (res.stderr or "").strip() or "say command failed",
            }

        merged_path = None
        ffmpeg_bin = shutil.which("ffmpeg")
        if (
            ffmpeg_bin
            and recording_path
            and os.path.exists(recording_path)
            and os.path.exists(narration_path)
        ):
            candidate_merged = os.path.join(self.output_dir, f"{safe_base}_narrated_{timestamp}.mov")
            try:
                merge_res = subprocess.run(
                    [
                        ffmpeg_bin,
                        "-y",
                        "-i",
                        recording_path,
                        "-i",
                        narration_path,
                        "-c:v",
                        "copy",
                        "-c:a",
                        "aac",
                        "-shortest",
                        candidate_merged,
                    ],
                    capture_output=True,
                    text=True,
                    timeout=180,
                )
                if merge_res.returncode == 0 and os.path.exists(candidate_merged):
                    merged_path = candidate_merged
            except Exception:
                merged_path = None

        with self._get_conn() as conn:
            conn.execute(
                """
                INSERT INTO narrations (
                    recording_path, narration_path, merged_path, text_content, created_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (recording_path, narration_path, merged_path, str(text or ""), time.time()),
            )
            if recording_path:
                conn.execute(
                    "UPDATE recordings SET narration_path = ? WHERE recording_path = ?",
                    (narration_path, recording_path),
                )
            conn.commit()

        result = {
            "success": True,
            "narration_path": narration_path,
        }
        if merged_path:
            result["merged_path"] = merged_path
        return result

    def list_recordings(self, limit: int = 20) -> list:
        """Return recent recording metadata records from SQLite."""
        with self._get_conn() as conn:
            rows = conn.execute(
                """
                SELECT id, recording_path, duration_requested, duration_actual, audio,
                       status, started_at, ended_at, narration_path, created_at
                FROM recordings
                ORDER BY id DESC
                LIMIT ?
                """,
                (int(limit),),
            ).fetchall()
        return [dict(row) for row in rows]

    def list_tutorials(self, limit: int = 20) -> list:
        """Return recent generated tutorial metadata records from SQLite."""
        with self._get_conn() as conn:
            rows = conn.execute(
                """
                SELECT id, title, tutorial_path, steps_count, steps_json, created_at
                FROM tutorials
                ORDER BY id DESC
                LIMIT ?
                """,
                (int(limit),),
            ).fetchall()
        return [dict(row) for row in rows]
