#!/usr/bin/env python3
"""AU Pomodoro study timer with macOS notifications and SQLite persistence."""


class AUPomodoroTimer:
    """Pomodoro study timer with macOS notifications, SQLite session tracking, and study analytics."""

    def __init__(self, db_path: str = None):
        """Initialize the Pomodoro timer and ensure the SQLite database exists."""
        import os

        if db_path is None:
            self.db_path = os.path.expanduser("~/.offline-ai/study_sessions.db")
        else:
            self.db_path = os.path.expanduser(db_path)

        db_dir = os.path.dirname(self.db_path)
        if db_dir:
            os.makedirs(db_dir, exist_ok=True)

        self.notes_dir = os.path.expanduser("~/Documents/AU_Notes/Pomodoro")
        self._init_db()

    def _get_conn(self):
        """Open a SQLite connection with row factory enabled."""
        import sqlite3

        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        """Create required database tables if they do not exist."""
        with self._get_conn() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS pomodoro_sessions (
                    id TEXT PRIMARY KEY,
                    topic TEXT NOT NULL,
                    duration_min INTEGER NOT NULL,
                    started_at TEXT NOT NULL,
                    ended_at TEXT,
                    completed INTEGER DEFAULT 0,
                    session_type TEXT DEFAULT 'focus'
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS daily_stats (
                    date TEXT PRIMARY KEY,
                    total_sessions INTEGER DEFAULT 0,
                    completed_sessions INTEGER DEFAULT 0,
                    total_minutes REAL DEFAULT 0.0,
                    updated_at TEXT
                )
                """
            )
            conn.commit()

    def _query_brain(self, prompt, model="au-assistant:latest"):
        """Query the local Ollama LLM endpoint using the standard AU pattern."""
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

    def _notify(self, title: str, message: str):
        """Send a macOS Notification Center alert via osascript."""
        import subprocess

        safe_message = str(message).replace("\\", "\\\\").replace('"', '\\"')
        safe_title = str(title).replace("\\", "\\\\").replace('"', '\\"')
        script = f'display notification "{safe_message}" with title "{safe_title}"'
        try:
            subprocess.run(
                ["osascript", "-e", script],
                capture_output=True,
                text=True,
                timeout=5,
            )
        except Exception:
            pass

    def _update_daily_stats(self, conn, date_str: str, elapsed_min: float, completed: bool, now_iso: str):
        """Insert or update aggregated daily study statistics."""
        completed_inc = 1 if completed else 0
        conn.execute(
            """
            INSERT INTO daily_stats (date, total_sessions, completed_sessions, total_minutes, updated_at)
            VALUES (?, 1, ?, ?, ?)
            ON CONFLICT(date) DO UPDATE SET
                total_sessions = total_sessions + 1,
                completed_sessions = completed_sessions + ?,
                total_minutes = ROUND(total_minutes + ?, 2),
                updated_at = ?
            """,
            (date_str, completed_inc, round(elapsed_min, 2), now_iso, completed_inc, elapsed_min, now_iso),
        )

    def start(self, topic: str = "Study", duration_min: int = 25, session_type: str = "focus") -> dict:
        """Start a Pomodoro session, send a macOS notification, and persist the session start."""
        import uuid
        from datetime import datetime, timedelta

        clean_topic = (topic or "Study").strip() or "Study"
        duration_val = max(1, int(duration_min))
        clean_type = (session_type or "focus").strip() or "focus"

        # Close any dangling active session before starting a new one
        active_status = self.status()
        if active_status.get("active"):
            self.stop()

        now = datetime.now()
        ends = now + timedelta(minutes=duration_val)
        session_id = f"pom_{uuid.uuid4().hex[:10]}"
        started_at = now.isoformat(timespec="seconds")
        ends_at = ends.isoformat(timespec="seconds")

        with self._get_conn() as conn:
            conn.execute(
                """
                INSERT INTO pomodoro_sessions (id, topic, duration_min, started_at, ended_at, completed, session_type)
                VALUES (?, ?, ?, ?, NULL, 0, ?)
                """,
                (session_id, clean_topic, duration_val, started_at, clean_type),
            )
            conn.commit()

        self._notify("🍅 Pomodoro Started", f"Focus on: {clean_topic}")

        return {
            "session_id": session_id,
            "topic": clean_topic,
            "duration_min": duration_val,
            "started_at": started_at,
            "ends_at": ends_at,
        }

    def stop(self) -> dict:
        """End the active Pomodoro session, calculate elapsed time, and send a notification."""
        from datetime import datetime

        with self._get_conn() as conn:
            row = conn.execute(
                """
                SELECT id, topic, duration_min, started_at
                FROM pomodoro_sessions
                WHERE ended_at IS NULL
                ORDER BY started_at DESC
                LIMIT 1
                """
            ).fetchone()

            if row is None:
                return {
                    "session_id": "",
                    "elapsed_min": 0.0,
                    "completed": False,
                }

            now = datetime.now()
            started_dt = datetime.fromisoformat(row["started_at"])
            elapsed_sec = max(0.0, (now - started_dt).total_seconds())
            elapsed_min = round(elapsed_sec / 60.0, 2)
            completed = elapsed_min >= float(row["duration_min"])
            now_iso = now.isoformat(timespec="seconds")

            conn.execute(
                """
                UPDATE pomodoro_sessions
                SET ended_at = ?, completed = ?
                WHERE id = ?
                """,
                (now_iso, 1 if completed else 0, row["id"]),
            )
            self._update_daily_stats(
                conn,
                started_dt.date().isoformat(),
                elapsed_min,
                completed,
                now_iso,
            )
            conn.commit()

        if completed:
            self._notify(
                "🍅 Pomodoro Complete!",
                f"Completed {row['topic']} ({elapsed_min:.1f} min)",
            )
        else:
            self._notify(
                "🍅 Pomodoro Stopped",
                f"Ended {row['topic']} after {elapsed_min:.1f} min",
            )

        return {
            "session_id": row["id"],
            "elapsed_min": elapsed_min,
            "completed": bool(completed),
        }

    def status(self) -> dict:
        """Check whether a Pomodoro session is active and report elapsed and remaining minutes."""
        from datetime import datetime

        with self._get_conn() as conn:
            row = conn.execute(
                """
                SELECT id, topic, duration_min, started_at
                FROM pomodoro_sessions
                WHERE ended_at IS NULL
                ORDER BY started_at DESC
                LIMIT 1
                """
            ).fetchone()

        if row is None:
            return {
                "active": False,
                "topic": "",
                "elapsed_min": 0.0,
                "remaining_min": 0.0,
            }

        now = datetime.now()
        started_dt = datetime.fromisoformat(row["started_at"])
        elapsed_min = round(max(0.0, (now - started_dt).total_seconds() / 60.0), 2)
        remaining_min = round(max(0.0, float(row["duration_min"]) - elapsed_min), 2)

        return {
            "active": True,
            "topic": row["topic"],
            "elapsed_min": elapsed_min,
            "remaining_min": remaining_min,
        }

    def stats(self, days: int = 7) -> dict:
        """Compute study statistics, topic totals, daily breakdown, and streak over the past N days."""
        from datetime import datetime, timedelta

        window_days = max(1, int(days))
        today = datetime.now().date()
        start_date = today - timedelta(days=window_days - 1)
        start_iso = start_date.isoformat()

        with self._get_conn() as conn:
            window_rows = conn.execute(
                """
                SELECT id, topic, duration_min, started_at, ended_at, completed
                FROM pomodoro_sessions
                WHERE ended_at IS NOT NULL AND substr(started_at, 1, 10) >= ?
                ORDER BY started_at ASC
                """,
                (start_iso,),
            ).fetchall()

            all_date_rows = conn.execute(
                """
                SELECT DISTINCT substr(started_at, 1, 10) AS session_date
                FROM pomodoro_sessions
                WHERE ended_at IS NOT NULL
                ORDER BY session_date DESC
                """
            ).fetchall()

        total_sessions = len(window_rows)
        total_minutes = 0.0
        topics = {}
        daily_map = {}

        for row in window_rows:
            started_dt = datetime.fromisoformat(row["started_at"])
            ended_dt = datetime.fromisoformat(row["ended_at"])
            elapsed_min = max(0.0, (ended_dt - started_dt).total_seconds() / 60.0)
            total_minutes += elapsed_min

            topic_name = row["topic"]
            if topic_name not in topics:
                topics[topic_name] = {"sessions": 0, "minutes": 0.0}
            topics[topic_name]["sessions"] += 1
            topics[topic_name]["minutes"] = round(topics[topic_name]["minutes"] + elapsed_min, 2)

            day_key = started_dt.date().isoformat()
            if day_key not in daily_map:
                daily_map[day_key] = {
                    "date": day_key,
                    "sessions": 0,
                    "completed": 0,
                    "minutes": 0.0,
                }
            daily_map[day_key]["sessions"] += 1
            if row["completed"]:
                daily_map[day_key]["completed"] += 1
            daily_map[day_key]["minutes"] = round(daily_map[day_key]["minutes"] + elapsed_min, 2)

        total_minutes = round(total_minutes, 2)
        avg_session_min = round(total_minutes / total_sessions, 2) if total_sessions > 0 else 0.0
        daily_breakdown = [daily_map[d] for d in sorted(daily_map.keys())]

        active_dates = set()
        for r in all_date_rows:
            if r["session_date"]:
                active_dates.add(r["session_date"])

        streak_days = 0
        cursor_date = today if today.isoformat() in active_dates else (today - timedelta(days=1))
        while cursor_date.isoformat() in active_dates:
            streak_days += 1
            cursor_date -= timedelta(days=1)

        return {
            "total_sessions": total_sessions,
            "total_minutes": total_minutes,
            "avg_session_min": avg_session_min,
            "topics": topics,
            "daily_breakdown": daily_breakdown,
            "streak_days": streak_days,
        }

    def history(self, limit: int = 20) -> list:
        """Return recent Pomodoro sessions ordered from most recent to oldest."""
        from datetime import datetime

        max_rows = max(1, int(limit))
        with self._get_conn() as conn:
            rows = conn.execute(
                """
                SELECT id, topic, duration_min, started_at, ended_at, completed, session_type
                FROM pomodoro_sessions
                ORDER BY started_at DESC
                LIMIT ?
                """,
                (max_rows,),
            ).fetchall()

        results = []
        now = datetime.now()
        for row in rows:
            started_dt = datetime.fromisoformat(row["started_at"])
            if row["ended_at"]:
                ended_dt = datetime.fromisoformat(row["ended_at"])
                elapsed_min = round(max(0.0, (ended_dt - started_dt).total_seconds() / 60.0), 2)
            else:
                elapsed_min = round(max(0.0, (now - started_dt).total_seconds() / 60.0), 2)

            results.append(
                {
                    "id": row["id"],
                    "topic": row["topic"],
                    "duration_min": row["duration_min"],
                    "started_at": row["started_at"],
                    "ended_at": row["ended_at"],
                    "completed": bool(row["completed"]),
                    "session_type": row["session_type"],
                    "elapsed_min": elapsed_min,
                }
            )
        return results

    def export_report(self, days: int = 7) -> str:
        """Export a Markdown study report to ~/Documents/AU_Notes/Pomodoro and return its path."""
        import os
        from datetime import datetime

        os.makedirs(self.notes_dir, exist_ok=True)
        summary = self.stats(days=days)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filepath = os.path.join(self.notes_dir, f"Pomodoro_Report_{timestamp}.md")

        lines = [
            f"# 🍅 AU Pomodoro Study Report (Last {days} Days)",
            "",
            f"- **Total Sessions:** {summary['total_sessions']}",
            f"- **Total Study Time:** {summary['total_minutes']} min",
            f"- **Average Session:** {summary['avg_session_min']} min",
            f"- **Current Streak:** {summary['streak_days']} day(s)",
            "",
            "## Topics",
        ]
        if summary["topics"]:
            for topic_name, info in summary["topics"].items():
                lines.append(f"- **{topic_name}:** {info['sessions']} session(s), {info['minutes']} min")
        else:
            lines.append("- No sessions recorded in this period.")

        with open(filepath, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

        return filepath


if __name__ == "__main__":
    import json

    timer = AUPomodoroTimer()
    print(json.dumps(timer.status(), indent=2))
