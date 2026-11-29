#!/usr/bin/env python3
class AUDailyPlanner:
    """Smart daily and weekly study planner for AU offline assistant."""

    def __init__(self, db_path: str = None, notes_dir: str = None):
        """Initialize planner storage paths and ensure database tables exist."""
        import os

        self.base_dir = os.path.expanduser("~/.offline-ai")
        self.db_path = os.path.expanduser(db_path) if db_path else os.path.join(self.base_dir, "planner.db")
        self.plans_dir = (
            os.path.expanduser(notes_dir)
            if notes_dir
            else os.path.expanduser("~/Documents/AU_Notes/Plans")
        )

        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        os.makedirs(self.plans_dir, exist_ok=True)
        self._init_db()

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

    def _connect(self, path: str = None):
        """Open a SQLite connection to the specified database path."""
        import sqlite3

        conn = sqlite3.connect(path or self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        """Create required tables in planner.db if they do not exist."""
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS plans (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    date TEXT NOT NULL,
                    plan_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS exam_dates (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    subject TEXT NOT NULL UNIQUE,
                    date TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def _parse_date(self, date_str: str):
        """Parse a date string in common formats into a datetime.date object."""
        import datetime

        cleaned = str(date_str).strip()
        for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d-%m-%Y", "%m/%d/%Y"):
            try:
                return datetime.datetime.strptime(cleaned, fmt).date()
            except ValueError:
                continue
        raise ValueError(f"Unsupported date format: {date_str}. Expected YYYY-MM-DD.")

    def _table_columns(self, conn, table_name: str) -> list:
        """Return column names for a SQLite table."""
        rows = conn.execute(f'PRAGMA table_info("{table_name}")').fetchall()
        return [row[1] for row in rows]

    def _list_tables(self, conn) -> list:
        """Return non-internal table names in a SQLite database."""
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
        return [row[0] for row in rows]

    def _collect_weak_topics(self) -> list:
        """Read weak topics from ~/.offline-ai/exams.db if present."""
        import os
        import json

        exams_db = os.path.join(self.base_dir, "exams.db")
        if not os.path.exists(exams_db):
            return []

        weak = {}
        try:
            with self._connect(exams_db) as conn:
                tables = self._list_tables(conn)
                if "exam_sessions" in tables:
                    sessions = conn.execute(
                        """
                        SELECT topic, score, total
                        FROM exam_sessions
                        WHERE completed_at IS NOT NULL AND total > 0
                        """
                    ).fetchall()
                    for row in sessions:
                        topic_val = str(row["topic"] or "").strip()
                        if not topic_val:
                            continue
                        pct = (float(row["score"] or 0) / float(row["total"])) * 100.0
                        entry = weak.setdefault(topic_val, {"topic": topic_val, "scores": []})
                        entry["scores"].append(pct)

                for table in tables:
                    if table in ("exam_sessions", "exam_questions"):
                        continue
                    cols = self._table_columns(conn, table)
                    col_set = {c.lower(): c for c in cols}
                    rows = conn.execute(f'SELECT * FROM "{table}"').fetchall()
                    for row in rows:
                        record = {k.lower(): row[k] for k in row.keys()}
                        if "weak_topics" in col_set and record.get("weak_topics"):
                            raw = record["weak_topics"]
                            items = []
                            if isinstance(raw, str):
                                try:
                                    parsed = json.loads(raw)
                                    if isinstance(parsed, list):
                                        items = [str(x) for x in parsed]
                                except Exception:
                                    items = [x.strip() for x in raw.split(",") if x.strip()]
                            for topic in items:
                                weak.setdefault(topic, {"topic": topic, "score": 50.0})

                        topic_col = next(
                            (c for c in ("topic", "subject", "category", "chapter", "title", "name") if c in col_set),
                            None,
                        )
                        if not topic_col:
                            continue
                        topic_val = str(record.get(topic_col) or "").strip()
                        if not topic_val:
                            continue

                        score = None
                        if "score" in record and "total" in record and record["score"] is not None and record["total"]:
                            try:
                                tot = float(record["total"])
                                if tot > 0:
                                    score = (float(record["score"]) / tot) * 100.0
                            except (TypeError, ValueError):
                                score = None
                        elif "correct" in record and "total" in record and record["total"]:
                            try:
                                tot = float(record["total"])
                                if tot > 0:
                                    score = (float(record["correct"] or 0) / tot) * 100.0
                            except (TypeError, ValueError):
                                score = None
                        if score is None:
                            for sc in ("percentage", "accuracy", "pct", "score"):
                                if sc in record and record[sc] is not None:
                                    try:
                                        score = float(record[sc])
                                    except (TypeError, ValueError):
                                        score = None
                                    break
                        if score is None and "is_correct" in record and record["is_correct"] is not None:
                            score = 100.0 if int(record["is_correct"]) else 0.0

                        if score is not None:
                            entry = weak.setdefault(topic_val, {"topic": topic_val, "scores": []})
                            if "scores" in entry:
                                entry["scores"].append(score)
        except Exception:
            return []

        results = []
        for entry in weak.values():
            if "scores" in entry and entry["scores"]:
                avg_score = round(sum(entry["scores"]) / len(entry["scores"]), 1)
                if avg_score < 75.0:
                    results.append({"topic": entry["topic"], "avg_score": avg_score})
            elif "score" in entry:
                results.append({"topic": entry["topic"], "avg_score": entry["score"]})

        results.sort(key=lambda item: item["avg_score"])
        return results[:12]

    def _collect_due_srs(self, target_date: str = None) -> dict:
        """Read SRS cards due on or before target_date from ~/.offline-ai/srs.db."""
        import os
        import datetime

        today_str = target_date or datetime.date.today().isoformat()
        srs_db = os.path.join(self.base_dir, "srs.db")
        summary = {"total_due": 0, "by_subject": {}}
        if not os.path.exists(srs_db):
            return summary

        try:
            with self._connect(srs_db) as conn:
                for table in self._list_tables(conn):
                    cols = [c.lower() for c in self._table_columns(conn, table)]
                    due_col = next(
                        (c for c in ("due_date", "next_review", "due", "due_at", "review_date") if c in cols),
                        None,
                    )
                    if not due_col:
                        continue
                    subject_col = next(
                        (c for c in ("deck", "subject", "topic", "category", "tag", "tags") if c in cols),
                        None,
                    )
                    rows = conn.execute(f'SELECT * FROM "{table}"').fetchall()
                    for row in rows:
                        record = {k.lower(): row[k] for k in row.keys()}
                        due_val = record.get(due_col)
                        if due_val is None or str(due_val).strip() == "":
                            is_due = True
                        else:
                            due_prefix = str(due_val).strip()[:10]
                            is_due = due_prefix <= today_str
                        if is_due:
                            summary["total_due"] += 1
                            subj = str(record.get(subject_col) or "General") if subject_col else "General"
                            subj = subj.strip() or "General"
                            summary["by_subject"][subj] = summary["by_subject"].get(subj, 0) + 1
        except Exception:
            return summary

        return summary

    def _collect_pomodoro_history(self) -> dict:
        """Inspect recent Pomodoro/focus sessions from ~/.offline-ai databases."""
        import os

        candidates = ["study_sessions.db", "pomodoro.db", "focus.db", "timer.db", "study.db", "planner.db"]
        total_sessions = 0
        durations = []
        recent_subjects = {}

        for fname in candidates:
            db_file = os.path.join(self.base_dir, fname)
            if not os.path.exists(db_file):
                continue
            try:
                with self._connect(db_file) as conn:
                    for table in self._list_tables(conn):
                        t_lower = table.lower()
                        if not any(k in t_lower for k in ("pomodoro", "session", "focus", "timer")):
                            continue
                        cols = [c.lower() for c in self._table_columns(conn, table)]
                        dur_col = next(
                            (
                                c
                                for c in (
                                    "duration_min",
                                    "duration_minutes",
                                    "duration",
                                    "minutes",
                                    "focus_minutes",
                                    "length",
                                )
                                if c in cols
                            ),
                            None,
                        )
                        subj_col = next(
                            (c for c in ("topic", "subject", "task", "label", "title") if c in cols),
                            None,
                        )
                        rows = conn.execute(f'SELECT * FROM "{table}" ORDER BY rowid DESC LIMIT 50').fetchall()
                        for row in rows:
                            record = {k.lower(): row[k] for k in row.keys()}
                            if record.get("session_type") and str(record["session_type"]).lower() != "focus":
                                continue
                            total_sessions += 1
                            if dur_col and record.get(dur_col) is not None:
                                try:
                                    mins = float(record[dur_col])
                                    if 5 <= mins <= 180:
                                        durations.append(mins)
                                except (TypeError, ValueError):
                                    pass
                            if subj_col and record.get(subj_col):
                                subj = str(record[subj_col]).strip()
                                if subj:
                                    recent_subjects[subj] = recent_subjects.get(subj, 0) + 1
            except Exception:
                continue

        avg_minutes = round(sum(durations) / len(durations), 1) if durations else 25.0
        return {
            "total_sessions": total_sessions,
            "avg_session_minutes": avg_minutes,
            "recent_subjects": recent_subjects,
        }

    def _merge_exam_dates(self, exam_dates: dict = None) -> list:
        """Merge persisted exam dates with caller-provided exam_dates and compute days_until."""
        import datetime

        today = datetime.date.today()
        merged = {}
        for item in self.get_exam_dates():
            merged[item["subject"]] = item["date"]

        if exam_dates:
            for subject, date_str in exam_dates.items():
                try:
                    parsed = self._parse_date(date_str)
                    merged[str(subject).strip()] = parsed.isoformat()
                except ValueError:
                    continue

        result = []
        for subject, iso_date in merged.items():
            parsed = self._parse_date(iso_date)
            days_until = (parsed - today).days
            if days_until >= 0:
                result.append(
                    {
                        "subject": subject,
                        "date": iso_date,
                        "days_until": days_until,
                    }
                )

        result.sort(key=lambda item: (item["days_until"], item["subject"].lower()))
        return result

    def _extract_json(self, text: str):
        """Extract JSON object or array from an LLM response string."""
        import json
        import re

        if not text or text == "Brain unavailable":
            return None

        cleaned = text.strip()
        fenced = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", cleaned, re.IGNORECASE)
        if fenced:
            cleaned = fenced.group(1).strip()

        try:
            return json.loads(cleaned)
        except Exception:
            pass

        for open_ch, close_ch in (("{", "}"), ("[", "]")):
            start = cleaned.find(open_ch)
            end = cleaned.rfind(close_ch)
            if start != -1 and end > start:
                try:
                    return json.loads(cleaned[start : end + 1])
                except Exception:
                    continue
        return None

    def _format_clock(self, total_minutes: int) -> str:
        """Convert minutes since midnight into HH:MM 24-hour string."""
        mins = total_minutes % (24 * 60)
        return f"{mins // 60:02d}:{mins % 60:02d}"

    def _build_fallback_daily_blocks(
        self,
        available_hours: float,
        exams: list,
        weak_topics: list,
        srs_info: dict,
        pomodoro_info: dict,
        day_offset: int = 0,
    ) -> list:
        """Build a deterministic prioritized study schedule when the LLM is unavailable."""
        total_minutes = max(0, int(round(available_hours * 60)))
        if total_minutes == 0:
            return []

        tasks = []
        due_count = srs_info.get("total_due", 0)
        if due_count > 0 or day_offset > 0:
            srs_mins = min(max(25, min(due_count, 60)), max(25, int(total_minutes * 0.2)))
            srs_subjects = ", ".join(list(srs_info.get("by_subject", {}).keys())[:3]) or "All Decks"
            tasks.append(
                {
                    "subject": "Spaced Repetition",
                    "topic": f"SRS Review ({due_count} cards due: {srs_subjects})" if due_count else "Daily SRS Maintenance",
                    "activity": "Active Recall Flashcards",
                    "priority": "high",
                    "weight": 2.2,
                    "preferred_minutes": srs_mins,
                }
            )

        for wt in weak_topics[:4]:
            score = wt.get("avg_score", 50.0)
            tasks.append(
                {
                    "subject": wt["topic"],
                    "topic": f"Weak Topic Remediation (avg {score}%)",
                    "activity": "Concept Review & Targeted Practice Problems",
                    "priority": "high",
                    "weight": max(1.5, (85.0 - score) / 20.0),
                }
            )

        for ex in exams[:4]:
            days_left = max(1, ex["days_until"] - day_offset)
            urgency = "critical" if days_left <= 3 else ("high" if days_left <= 10 else "medium")
            tasks.append(
                {
                    "subject": ex["subject"],
                    "topic": f"Exam Prep (exam in {max(0, ex['days_until'] - day_offset)} days)",
                    "activity": "Past Papers & Timed Mock Questions" if days_left <= 5 else "Core Syllabus & Practice",
                    "priority": urgency,
                    "weight": 3.0 / (days_left ** 0.5),
                }
            )

        if not tasks:
            tasks = [
                {
                    "subject": "Core Study",
                    "topic": "Deep Concept Mastery",
                    "activity": "Focused Reading & Feynman Summaries",
                    "priority": "high",
                    "weight": 2.0,
                },
                {
                    "subject": "Practice & Recall",
                    "topic": "Problem Solving & Self-Testing",
                    "activity": "Timed Practice Set",
                    "priority": "medium",
                    "weight": 1.5,
                },
                {
                    "subject": "Review & Consolidation",
                    "topic": "Notes Synthesis & Flashcard Creation",
                    "activity": "Spaced Repetition Prep",
                    "priority": "medium",
                    "weight": 1.0,
                },
            ]

        if day_offset > 0 and len(tasks) > 1:
            shift = day_offset % len(tasks)
            tasks = tasks[shift:] + tasks[:shift]

        blocks = []
        remaining = total_minutes
        cursor_min = 9 * 60
        avg_pomo = int(round(pomodoro_info.get("avg_session_minutes", 25.0)))
        ideal_block = 50 if avg_pomo >= 40 else (45 if available_hours >= 3 else 30)

        idx = 0
        total_weight = sum(t["weight"] for t in tasks) or 1.0
        allocations = []
        allocated_sum = 0
        for t in tasks:
            if "preferred_minutes" in t and t["preferred_minutes"] <= remaining:
                mins = t["preferred_minutes"]
            else:
                mins = max(25, int(round((t["weight"] / total_weight) * total_minutes)))
            allocations.append(mins)
            allocated_sum += mins

        scale = total_minutes / allocated_sum if allocated_sum > 0 else 1.0
        study_elapsed = 0
        for i, task in enumerate(tasks):
            if remaining <= 0:
                break
            mins = total_minutes if i == len(tasks) - 1 else min(remaining, max(20, int(round(allocations[i] * scale))))
            if i == len(tasks) - 1:
                mins = remaining

            while mins > 0 and remaining > 0:
                chunk = min(mins, ideal_block, remaining)
                if mins - chunk < 15 and mins <= ideal_block + 15:
                    chunk = mins
                start_str = self._format_clock(cursor_min)
                end_str = self._format_clock(cursor_min + chunk)
                blocks.append(
                    {
                        "start": start_str,
                        "end": end_str,
                        "duration_hours": round(chunk / 60.0, 2),
                        "duration_minutes": chunk,
                        "subject": task["subject"],
                        "topic": task["topic"],
                        "activity": task["activity"],
                        "priority": task["priority"],
                    }
                )
                cursor_min += chunk
                mins -= chunk
                remaining -= chunk
                study_elapsed += chunk
                if remaining > 0:
                    break_mins = 15 if study_elapsed >= 110 else 10
                    if study_elapsed >= 110:
                        study_elapsed = 0
                    cursor_min += break_mins
            idx += 1

        return blocks

    def _normalize_ai_blocks(self, raw_blocks: list, available_hours: float) -> list:
        """Normalize LLM-returned schedule blocks to consistent keys and total duration."""
        if not isinstance(raw_blocks, list) or not raw_blocks:
            return []

        normalized = []
        cursor_min = 9 * 60
        for item in raw_blocks:
            if not isinstance(item, dict):
                continue
            subject = str(item.get("subject") or item.get("title") or "Study Session").strip()
            topic = str(item.get("topic") or item.get("focus") or subject).strip()
            activity = str(item.get("activity") or item.get("method") or "Focused Study").strip()
            priority = str(item.get("priority") or "medium").strip().lower()

            dur_mins = None
            if item.get("duration_minutes") is not None:
                try:
                    dur_mins = int(round(float(item["duration_minutes"])))
                except (TypeError, ValueError):
                    dur_mins = None
            elif item.get("duration_hours") is not None:
                try:
                    dur_mins = int(round(float(item["duration_hours"]) * 60))
                except (TypeError, ValueError):
                    dur_mins = None
            if not dur_mins or dur_mins <= 0:
                dur_mins = 45

            start = str(item.get("start") or self._format_clock(cursor_min)).strip()
            end = str(item.get("end") or self._format_clock(cursor_min + dur_mins)).strip()
            cursor_min += dur_mins + 10

            normalized.append(
                {
                    "start": start,
                    "end": end,
                    "duration_hours": round(dur_mins / 60.0, 2),
                    "duration_minutes": dur_mins,
                    "subject": subject,
                    "topic": topic,
                    "activity": activity,
                    "priority": priority,
                }
            )

        if not normalized:
            return []

        target_mins = max(1, int(round(available_hours * 60)))
        current_mins = sum(b["duration_minutes"] for b in normalized)
        if abs(current_mins - target_mins) > 15 and current_mins > 0:
            ratio = target_mins / current_mins
            running = 0
            for i, b in enumerate(normalized):
                if i == len(normalized) - 1:
                    new_m = max(15, target_mins - running)
                else:
                    new_m = max(15, int(round(b["duration_minutes"] * ratio)))
                    running += new_m
                b["duration_minutes"] = new_m
                b["duration_hours"] = round(new_m / 60.0, 2)

        return normalized

    def _save_plan_record(self, plan_date: str, plan_data: dict):
        """Persist a generated study plan JSON record into planner.db."""
        import json
        import datetime

        now_iso = datetime.datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO plans (date, plan_json, created_at) VALUES (?, ?, ?)",
                (plan_date, json.dumps(plan_data), now_iso),
            )
            conn.commit()

    def _format_daily_markdown(
        self,
        plan_date: str,
        blocks: list,
        breaks: list,
        exams: list,
        weak_topics: list,
        srs_info: dict,
        pomodoro_info: dict,
        total_hours: float,
        strategy_note: str = "",
    ) -> str:
        """Render a daily study plan into clean Markdown."""
        lines = [
            f"# Daily Study Plan — {plan_date}",
            "",
            f"- **Target Study Hours:** {total_hours:.2f} hrs",
            f"- **SRS Cards Due Today:** {srs_info.get('total_due', 0)}",
            f"- **Pomodoro History:** {pomodoro_info.get('total_sessions', 0)} sessions "
            f"(avg {pomodoro_info.get('avg_session_minutes', 25.0)} min)",
            "",
        ]
        if strategy_note:
            lines.extend(["## Strategy", strategy_note, ""])

        if exams:
            lines.append("## Upcoming Exams")
            for ex in exams:
                lines.append(f"- **{ex['subject']}** — {ex['date']} ({ex['days_until']} days left)")
            lines.append("")

        if weak_topics:
            lines.append("## Weak Topics to Prioritize")
            for wt in weak_topics:
                lines.append(f"- **{wt['topic']}** (avg score: {wt['avg_score']}%)")
            lines.append("")

        lines.extend(
            [
                "## Study Blocks",
                "| Time | Duration | Subject | Topic | Activity | Priority |",
                "|------|----------|---------|-------|----------|----------|",
            ]
        )
        for b in blocks:
            lines.append(
                f"| {b['start']} - {b['end']} | {b['duration_minutes']} min | "
                f"{b['subject']} | {b['topic']} | {b['activity']} | {b['priority']} |"
            )
        lines.append("")

        if breaks:
            lines.append("## Recommended Breaks")
            for br in breaks:
                lines.append(
                    f"- **At {br['time_offset']}** ({br['duration_minutes']} min, {br['type']}): {br['suggestion']}"
                )
            lines.append("")

        return "\n".join(lines)

    def _format_weekly_markdown(
        self,
        start_date: str,
        days: list,
        exams: list,
        weak_topics: list,
        srs_info: dict,
        hours_per_day: float,
        strategy_note: str = "",
    ) -> str:
        """Render a 7-day study plan into clean Markdown."""
        lines = [
            f"# Weekly Study Plan — Starting {start_date}",
            "",
            f"- **Daily Study Budget:** {hours_per_day:.2f} hrs/day",
            f"- **SRS Cards Due Today:** {srs_info.get('total_due', 0)}",
            "",
        ]
        if strategy_note:
            lines.extend(["## Weekly Strategy", strategy_note, ""])

        if exams:
            lines.append("## Upcoming Exams")
            for ex in exams:
                lines.append(f"- **{ex['subject']}** — {ex['date']} ({ex['days_until']} days left)")
            lines.append("")

        if weak_topics:
            lines.append("## Focus Weak Topics")
            for wt in weak_topics:
                lines.append(f"- **{wt['topic']}** ({wt['avg_score']}%)")
            lines.append("")

        for day in days:
            lines.extend(
                [
                    f"## {day['day_name']} ({day['date']}) — {day['focus']}",
                    f"Total planned: **{day['total_hours']:.2f} hrs**",
                    "",
                ]
            )
            for b in day["blocks"]:
                lines.append(
                    f"- `{b['start']} - {b['end']}` ({b['duration_minutes']}m) "
                    f"**{b['subject']}**: {b['topic']} — _{b['activity']}_ [{b['priority']}]"
                )
            lines.append("")

        return "\n".join(lines)

    def daily_plan(self, exam_dates: dict = None, available_hours: float = 6.0) -> dict:
        """Generate an optimal daily study plan using exam history, SRS due cards, exams, and Pomodoro history."""
        import os
        import json
        import datetime

        today_str = datetime.date.today().isoformat()
        hours = float(available_hours)
        if hours <= 0:
            return {"success": False, "plan_path": "", "blocks": [], "total_hours": 0.0}

        exams = self._merge_exam_dates(exam_dates)
        weak_topics = self._collect_weak_topics()
        srs_info = self._collect_due_srs(today_str)
        pomodoro_info = self._collect_pomodoro_history()
        breaks = self.suggest_breaks(hours)

        prompt = (
            "Create an optimal daily study schedule as strict JSON.\n"
            f"Date: {today_str}\n"
            f"Available study hours: {hours}\n"
            f"Upcoming exams: {json.dumps(exams)}\n"
            f"Weak topics from exam history: {json.dumps(weak_topics)}\n"
            f"SRS cards due today: {json.dumps(srs_info)}\n"
            f"Previous Pomodoro stats: {json.dumps(pomodoro_info)}\n"
            f"Suggested break cadence: {json.dumps(breaks)}\n"
            'Return JSON object: {"strategy": "...", "blocks": [{"start": "09:00", "end": "09:50", '
            '"duration_minutes": 50, "subject": "...", "topic": "...", "activity": "...", "priority": "high"}]}'
        )
        raw_response = self._query_brain(prompt)
        parsed = self._extract_json(raw_response)

        strategy_note = ""
        blocks = []
        if isinstance(parsed, dict) and isinstance(parsed.get("blocks"), list):
            strategy_note = str(parsed.get("strategy") or "").strip()
            blocks = self._normalize_ai_blocks(parsed["blocks"], hours)
        elif isinstance(parsed, list):
            blocks = self._normalize_ai_blocks(parsed, hours)

        if not blocks:
            blocks = self._build_fallback_daily_blocks(
                hours, exams, weak_topics, srs_info, pomodoro_info, day_offset=0
            )
            if raw_response == "Brain unavailable":
                strategy_note = (
                    "Prioritized SRS due cards first, followed by closest upcoming exams and weak topics "
                    "using Pomodoro-aligned focus blocks."
                )

        total_hours = round(sum(b["duration_minutes"] for b in blocks) / 60.0, 2)
        plan_path = os.path.join(self.plans_dir, f"DailyPlan_{today_str}.md")
        markdown = self._format_daily_markdown(
            today_str, blocks, breaks, exams, weak_topics, srs_info, pomodoro_info, total_hours, strategy_note
        )
        with open(plan_path, "w", encoding="utf-8") as f:
            f.write(markdown)

        self._save_plan_record(
            today_str,
            {
                "type": "daily",
                "date": today_str,
                "total_hours": total_hours,
                "blocks": blocks,
                "breaks": breaks,
                "exams": exams,
                "weak_topics": weak_topics,
                "srs_due": srs_info,
                "strategy": strategy_note,
                "plan_path": plan_path,
            },
        )

        return {
            "success": True,
            "plan_path": plan_path,
            "blocks": blocks,
            "total_hours": total_hours,
        }

    def weekly_plan(self, exam_dates: dict = None, hours_per_day: float = 6.0) -> dict:
        """Generate a 7-day study plan balancing exam countdowns, weak topics, and SRS maintenance."""
        import os
        import json
        import datetime

        today = datetime.date.today()
        today_str = today.isoformat()
        hours = float(hours_per_day)
        if hours <= 0:
            return {"success": False, "plan_path": "", "days": []}

        exams = self._merge_exam_dates(exam_dates)
        weak_topics = self._collect_weak_topics()
        srs_info = self._collect_due_srs(today_str)
        pomodoro_info = self._collect_pomodoro_history()

        prompt = (
            "Create a 7-day study plan as strict JSON.\n"
            f"Start date: {today_str}\n"
            f"Hours per day: {hours}\n"
            f"Upcoming exams: {json.dumps(exams)}\n"
            f"Weak topics: {json.dumps(weak_topics)}\n"
            f"SRS due today: {json.dumps(srs_info)}\n"
            f"Pomodoro history: {json.dumps(pomodoro_info)}\n"
            'Return JSON object: {"strategy": "...", "days": [{"date": "YYYY-MM-DD", "focus": "...", '
            '"blocks": [{"start": "09:00", "end": "09:50", "duration_minutes": 50, '
            '"subject": "...", "topic": "...", "activity": "...", "priority": "high"}]}]}'
        )
        raw_response = self._query_brain(prompt)
        parsed = self._extract_json(raw_response)

        strategy_note = ""
        ai_days_by_date = {}
        if isinstance(parsed, dict):
            strategy_note = str(parsed.get("strategy") or "").strip()
            if isinstance(parsed.get("days"), list):
                for item in parsed["days"]:
                    if isinstance(item, dict) and item.get("date"):
                        ai_days_by_date[str(item["date"]).strip()[:10]] = item

        days = []
        for offset in range(7):
            day_date = today + datetime.timedelta(days=offset)
            iso = day_date.isoformat()
            day_name = day_date.strftime("%A")
            day_hours = round(hours * 0.75, 2) if offset == 6 and hours >= 2 else hours

            ai_entry = ai_days_by_date.get(iso)
            blocks = []
            focus = ""
            if ai_entry and isinstance(ai_entry.get("blocks"), list):
                blocks = self._normalize_ai_blocks(ai_entry["blocks"], day_hours)
                focus = str(ai_entry.get("focus") or "").strip()

            if not blocks:
                blocks = self._build_fallback_daily_blocks(
                    day_hours, exams, weak_topics, srs_info, pomodoro_info, day_offset=offset
                )

            if not focus:
                if offset == 6:
                    focus = "Weekly Consolidation & Light Review"
                elif blocks:
                    primary = next((b["subject"] for b in blocks if b["subject"] != "Spaced Repetition"), blocks[0]["subject"])
                    focus = f"{primary} & Spaced Repetition"
                else:
                    focus = "Balanced Study"

            days.append(
                {
                    "date": iso,
                    "day_name": day_name,
                    "focus": focus,
                    "total_hours": round(sum(b["duration_minutes"] for b in blocks) / 60.0, 2),
                    "blocks": blocks,
                    "breaks": self.suggest_breaks(day_hours),
                }
            )

        if not strategy_note and raw_response == "Brain unavailable":
            strategy_note = (
                "7-day interleaved schedule prioritizing imminent exams and weak topics while reserving Day 7 "
                "for spaced repetition and consolidation."
            )

        plan_path = os.path.join(self.plans_dir, f"WeeklyPlan_{today_str}.md")
        markdown = self._format_weekly_markdown(
            today_str, days, exams, weak_topics, srs_info, hours, strategy_note
        )
        with open(plan_path, "w", encoding="utf-8") as f:
            f.write(markdown)

        self._save_plan_record(
            today_str,
            {
                "type": "weekly",
                "start_date": today_str,
                "hours_per_day": hours,
                "days": days,
                "strategy": strategy_note,
                "plan_path": plan_path,
            },
        )

        return {
            "success": True,
            "plan_path": plan_path,
            "days": days,
        }

    def add_exam_date(self, subject: str, date: str) -> dict:
        """Register or update an upcoming exam date in planner.db."""
        import datetime

        clean_subject = str(subject).strip()
        if not clean_subject:
            raise ValueError("Subject must not be empty.")

        parsed_date = self._parse_date(date)
        iso_date = parsed_date.isoformat()
        now_iso = datetime.datetime.now().isoformat(timespec="seconds")

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO exam_dates (subject, date, created_at)
                VALUES (?, ?, ?)
                ON CONFLICT(subject) DO UPDATE SET
                    date = excluded.date,
                    created_at = excluded.created_at
                """,
                (clean_subject, iso_date, now_iso),
            )
            conn.commit()

        days_until = (parsed_date - datetime.date.today()).days
        return {
            "subject": clean_subject,
            "date": iso_date,
            "days_until": days_until,
        }

    def get_exam_dates(self) -> list:
        """List registered upcoming exams sorted ascending by exam date."""
        import datetime

        today = datetime.date.today()
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT subject, date FROM exam_dates ORDER BY date ASC, subject ASC"
            ).fetchall()

        upcoming = []
        for row in rows:
            try:
                parsed = self._parse_date(row["date"])
            except ValueError:
                continue
            days_until = (parsed - today).days
            if days_until >= 0:
                upcoming.append(
                    {
                        "subject": row["subject"],
                        "date": parsed.isoformat(),
                        "days_until": days_until,
                    }
                )
        return upcoming

    def suggest_breaks(self, study_hours: float) -> list:
        """Suggest an optimal break schedule based on total study duration in hours."""
        total_minutes = int(round(float(study_hours) * 60))
        if total_minutes < 30:
            return []

        breaks = []
        cycle_minutes = 50 if total_minutes >= 90 else 25
        elapsed = 0
        focus_since_long = 0
        break_num = 0

        short_tips = [
            "Stand up, stretch shoulders, and hydrate (20-20-20 eye rest).",
            "Step away from the screen, walk around, and drink water.",
            "Deep breathing and light neck/back stretches.",
        ]
        long_tips = [
            "Take a brisk walk, have a healthy snack, and fully rest your eyes.",
            "Eat a light meal or snack away from your desk and recharge.",
        ]

        while elapsed + cycle_minutes < total_minutes:
            elapsed += cycle_minutes
            focus_since_long += cycle_minutes
            break_num += 1

            is_long = focus_since_long >= 110
            if is_long:
                duration = 20 if total_minutes >= 240 else 15
                btype = "long_break"
                suggestion = long_tips[(break_num - 1) % len(long_tips)]
                focus_since_long = 0
            else:
                duration = 10 if cycle_minutes >= 45 else 5
                btype = "short_break"
                suggestion = short_tips[(break_num - 1) % len(short_tips)]

            hours_mark = elapsed // 60
            mins_mark = elapsed % 60
            breaks.append(
                {
                    "break_number": break_num,
                    "at_minutes": elapsed,
                    "time_offset": f"{hours_mark}h {mins_mark:02d}m",
                    "duration_minutes": duration,
                    "type": btype,
                    "suggestion": suggestion,
                }
            )

        return breaks
