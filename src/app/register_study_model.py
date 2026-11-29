#!/usr/bin/env python3
"""Registers or updates AU's dedicated 'Study' Pipe model inside Open WebUI's database."""

import os
import json
import time
import sqlite3

WEBUI_DB = "/Users/aditya/.local/share/uv/tools/open-webui/lib/python3.11/site-packages/open_webui/data/webui.db"
PIPE_SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "au_study_pipe.py")


def install_study_pipe() -> bool:
    if not os.path.exists(WEBUI_DB):
        print(f"⚠️ Open WebUI DB not found at {WEBUI_DB}")
        return False
    if not os.path.exists(PIPE_SRC):
        print(f"⚠️ Pipe source not found at {PIPE_SRC}")
        return False

    with open(PIPE_SRC, "r", encoding="utf-8") as f:
        pipe_code = f.read()

    now = int(time.time())
    meta_json = json.dumps({
        "description": "AU Study Model — Auto-extracts ALL topics from uploaded files and builds Study Guides, Mock Exams, Flashcards + SRS, Mind Maps, Concept Cards, Audio Lessons & Socratic Coaching.",
        "manifest": {
            "title": "Study",
            "author": "AU Offline AI",
            "version": "7.5.0",
        },
    })

    conn = sqlite3.connect(WEBUI_DB, timeout=10.0)
    try:
        user_row = conn.execute("SELECT id FROM user WHERE role = 'admin' ORDER BY created_at ASC LIMIT 1").fetchone()
        if not user_row:
            user_row = conn.execute("SELECT id FROM user ORDER BY created_at ASC LIMIT 1").fetchone()
        user_id = user_row[0] if user_row else ""

        existing = conn.execute("SELECT id, created_at FROM function WHERE id = ?", ("study",)).fetchone()
        if existing:
            conn.execute(
                """
                UPDATE function
                SET name = ?, type = 'pipe', content = ?, meta = ?, is_active = 1, is_global = 1, updated_at = ?
                WHERE id = ?
                """,
                ("Study", pipe_code, meta_json, now, "study"),
            )
            print("✅ Updated Open WebUI Pipe 'Study' (id='study')")
        else:
            conn.execute(
                """
                INSERT INTO function (id, user_id, name, type, content, meta, valves, is_active, is_global, updated_at, created_at, version_id)
                VALUES (?, ?, ?, 'pipe', ?, ?, '{}', 1, 1, ?, ?, NULL)
                """,
                ("study", user_id, "Study", pipe_code, meta_json, now, now),
            )
            print("✅ Installed Open WebUI Pipe 'Study' (id='study')")

        # Also grant public read access or model entry if needed so non-admin or UI renders cleanly
        conn.commit()
    finally:
        conn.close()
    return True


if __name__ == "__main__":
    install_study_pipe()
