#!/usr/bin/env python3
"""Interactive HTML5 study progress dashboard for AU offline AI assistant."""


class AUDashboard:
    """Aggregates AU study databases and generates an interactive HTML5 dashboard."""

    def __init__(self, db_dir=None, output_dir=None):
        """Initialize dashboard paths for AU SQLite databases and HTML output."""
        import os

        self.db_dir = os.path.expanduser(db_dir or "~/.offline-ai")
        self.output_dir = os.path.expanduser(
            output_dir or "~/Documents/AU_Notes/Dashboard"
        )
        os.makedirs(self.db_dir, exist_ok=True)
        os.makedirs(self.output_dir, exist_ok=True)

    def _query_brain(self, prompt, model="au-assistant:latest"):
        """Query local Ollama model and return response text."""
        import urllib.request
        import json

        try:
            data = json.dumps(
                {"model": model, "prompt": prompt, "stream": False}
            ).encode()
            req = urllib.request.Request(
                "http://localhost:11434/api/generate",
                data=data,
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=120) as resp:
                return json.loads(resp.read().decode()).get("response", "")
        except Exception:
            return "Brain unavailable"

    def _connect_db(self, db_path):
        """Open a SQLite connection if the database file exists."""
        import os
        import sqlite3

        if not os.path.isfile(db_path):
            return None
        try:
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            return conn
        except Exception:
            return None

    def _get_schema_map(self, conn):
        """Return a mapping of table names to ordered lowercase column names."""
        schema = {}
        try:
            cur = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
            tables = [row[0] for row in cur.fetchall()]
            for table in tables:
                safe_table = table.replace('"', '""')
                info = conn.execute(f'PRAGMA table_info("{safe_table}")').fetchall()
                schema[table] = [col[1].lower() for col in info]
        except Exception:
            return {}
        return schema

    def _pick_table(self, schema, candidates):
        """Select the best matching table name from schema given preferred names."""
        lower_map = {t.lower(): t for t in schema}
        for name in candidates:
            if name in lower_map:
                return lower_map[name]
        for t in schema:
            tl = t.lower()
            for name in candidates:
                if name in tl:
                    return t
        return next(iter(schema), None)

    def _pick_col(self, cols, candidates):
        """Select the first matching column name from a list of lowercase columns."""
        col_set = set(cols)
        for cand in candidates:
            if cand in col_set:
                return cand
        for col in cols:
            for cand in candidates:
                if cand in col:
                    return col
        return None

    def _parse_datetime(self, val):
        """Parse common date/datetime strings or Unix timestamps into a datetime object."""
        import datetime

        if val is None or val == "":
            return None
        if isinstance(val, (int, float)):
            try:
                if val > 1e12:
                    val = val / 1000.0
                return datetime.datetime.fromtimestamp(val)
            except Exception:
                return None
        text = str(val).strip()
        if not text:
            return None
        try:
            num = float(text)
            if num > 1e12:
                num = num / 1000.0
            if num > 1e8:
                return datetime.datetime.fromtimestamp(num)
        except ValueError:
            pass
        cleaned = text.replace("Z", "+00:00")
        try:
            dt = datetime.datetime.fromisoformat(cleaned)
            if dt.tzinfo is not None:
                dt = dt.astimezone().replace(tzinfo=None)
            return dt
        except ValueError:
            pass
        for fmt in (
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d %H:%M",
            "%Y-%m-%d",
            "%Y/%m/%d %H:%M:%S",
            "%Y/%m/%d",
            "%d-%m-%Y",
            "%m/%d/%Y",
        ):
            try:
                return datetime.datetime.strptime(text[:19], fmt)
            except ValueError:
                continue
        return None

    def _duration_to_hours(self, raw_val, col_name):
        """Convert a numeric duration value into hours based on column naming."""
        if raw_val is None:
            return 0.0
        try:
            val = float(raw_val)
        except (TypeError, ValueError):
            return 0.0
        if val <= 0:
            return 0.0
        name = (col_name or "").lower()
        if "sec" in name:
            return val / 3600.0
        if "hour" in name or name == "hrs":
            return val
        return val / 60.0

    def _compute_streaks(self, active_dates, today):
        """Compute current and longest consecutive-day streaks from a set of dates."""
        import datetime

        if not active_dates:
            return 0, 0

        sorted_dates = sorted(active_dates)
        longest = 1
        run = 1
        for idx in range(1, len(sorted_dates)):
            if (sorted_dates[idx] - sorted_dates[idx - 1]).days == 1:
                run += 1
                if run > longest:
                    longest = run
            else:
                run = 1

        current = 0
        cursor = today if today in active_dates else today - datetime.timedelta(days=1)
        if cursor in active_dates:
            while cursor in active_dates:
                current += 1
                cursor -= datetime.timedelta(days=1)

        return current, longest

    def _load_study_sessions(self):
        """Load study hours, 14-day history, Pomodoro streak, and topics from study_sessions.db."""
        import datetime
        import os

        today = datetime.date.today()
        start_day = today - datetime.timedelta(days=13)
        daily_map = {
            (start_day + datetime.timedelta(days=i)).isoformat(): 0.0
            for i in range(14)
        }
        result = {
            "total_hours": 0.0,
            "total_sessions": 0,
            "daily_hours": [
                {"date": d, "hours": 0.0} for d in sorted(daily_map.keys())
            ],
            "study_streak": 0,
            "longest_streak": 0,
            "topics": {},
            "recent_sessions": [],
        }

        db_path = os.path.join(self.db_dir, "study_sessions.db")
        conn = self._connect_db(db_path)
        if conn is None:
            return result

        try:
            schema = self._get_schema_map(conn)
            table = self._pick_table(
                schema,
                [
                    "study_sessions",
                    "pomodoro_sessions",
                    "sessions",
                    "focus_sessions",
                    "pomodoros",
                ],
            )
            if not table:
                return result

            cols = schema[table]
            date_col = self._pick_col(
                cols,
                [
                    "started_at",
                    "start_time",
                    "session_date",
                    "created_at",
                    "timestamp",
                    "date",
                    "ended_at",
                ],
            )
            dur_col = self._pick_col(
                cols,
                [
                    "duration_min",
                    "duration_minutes",
                    "duration_mins",
                    "minutes",
                    "duration_seconds",
                    "duration_hours",
                    "hours",
                    "duration",
                ],
            )
            end_col = self._pick_col(cols, ["ended_at", "end_time", "completed_at"])
            topic_col = self._pick_col(
                cols, ["topic", "subject", "task", "title", "category", "label"]
            )
            type_col = self._pick_col(
                cols, ["session_type", "type", "mode", "kind", "is_pomodoro"]
            )
            status_col = self._pick_col(cols, ["status", "completed"])

            safe_table = table.replace('"', '""')
            rows = conn.execute(f'SELECT * FROM "{safe_table}"').fetchall()

            pomodoro_dates = set()
            total_hours = 0.0
            recent = []

            for row in rows:
                row_dict = {k.lower(): row[k] for k in row.keys()}
                sess_type = (
                    str(row_dict.get(type_col, "") or "").strip().lower()
                    if type_col
                    else ""
                )
                is_break = "break" in sess_type
                if is_break:
                    continue

                if status_col:
                    st_val = row_dict.get(status_col)
                    if isinstance(st_val, str) and st_val.strip().lower() in (
                        "cancelled",
                        "abandoned",
                        "skipped",
                    ):
                        continue

                dt = self._parse_datetime(row_dict.get(date_col)) if date_col else None
                end_dt = (
                    self._parse_datetime(row_dict.get(end_col))
                    if end_col and end_col != date_col
                    else None
                )
                if dt and end_dt and end_dt > dt:
                    hours = (end_dt - dt).total_seconds() / 3600.0
                else:
                    hours = self._duration_to_hours(
                        row_dict.get(dur_col) if dur_col else 25,
                        dur_col or "minutes",
                    )
                    if hours <= 0 and dur_col is None:
                        hours = 25.0 / 60.0

                day_str = dt.date().isoformat() if dt else None

                total_hours += hours
                result["total_sessions"] += 1

                if dt:
                    is_pomo = True
                    if type_col and sess_type in ("0", "false", "no"):
                        is_pomo = False
                    if is_pomo:
                        pomodoro_dates.add(dt.date())
                    if day_str in daily_map:
                        daily_map[day_str] += hours

                topic = (
                    str(row_dict.get(topic_col) or "").strip()
                    if topic_col
                    else ""
                )
                if not topic:
                    topic = "General Study"
                if topic not in result["topics"]:
                    result["topics"][topic] = {"sessions": 0, "hours": 0.0}
                result["topics"][topic]["sessions"] += 1
                result["topics"][topic]["hours"] += hours

                recent.append(
                    {
                        "date": dt.strftime("%Y-%m-%d %H:%M") if dt else "Unknown",
                        "sort_key": dt.isoformat() if dt else "",
                        "topic": topic,
                        "hours": round(hours, 2),
                        "type": sess_type or "pomodoro",
                    }
                )

            cur_streak, long_streak = self._compute_streaks(pomodoro_dates, today)
            recent.sort(key=lambda x: x["sort_key"], reverse=True)

            result["total_hours"] = round(total_hours, 2)
            result["daily_hours"] = [
                {"date": d, "hours": round(daily_map[d], 2)}
                for d in sorted(daily_map.keys())
            ]
            result["study_streak"] = cur_streak
            result["longest_streak"] = long_streak
            result["recent_sessions"] = recent[:10]
            return result
        finally:
            conn.close()

    def _extract_exam_score(self, row_dict, cols):
        """Extract normalized percentage score (0-100) from an exam row."""
        pct_col = self._pick_col(
            cols, ["percentage", "score_pct", "percent", "pct", "accuracy"]
        )
        if pct_col and row_dict.get(pct_col) is not None:
            try:
                val = float(row_dict[pct_col])
                return max(0.0, min(100.0, val * 100.0 if 0 < val <= 1.0 else val))
            except (TypeError, ValueError):
                pass

        score_col = self._pick_col(cols, ["score", "points", "correct", "grade"])
        total_col = self._pick_col(
            cols, ["total_questions", "max_score", "total", "out_of", "possible"]
        )
        if score_col and row_dict.get(score_col) is not None:
            try:
                score_val = float(row_dict[score_col])
                if total_col and row_dict.get(total_col):
                    total_val = float(row_dict[total_col])
                    if total_val > 0 and score_val <= total_val:
                        return max(0.0, min(100.0, (score_val / total_val) * 100.0))
                return max(0.0, min(100.0, score_val))
            except (TypeError, ValueError):
                pass
        return None

    def _load_exams(self):
        """Load exam count, average score, chronological scores, and topics from exams.db."""
        import os

        result = {
            "exams_taken": 0,
            "avg_score": 0.0,
            "scores": [],
            "topics": {},
        }
        db_path = os.path.join(self.db_dir, "exams.db")
        conn = self._connect_db(db_path)
        if conn is None:
            return result

        try:
            schema = self._get_schema_map(conn)
            table = self._pick_table(
                schema,
                [
                    "exam_results",
                    "exams",
                    "attempts",
                    "quiz_results",
                    "quizzes",
                    "results",
                    "scores",
                ],
            )
            if not table:
                return result

            cols = schema[table]
            date_col = self._pick_col(
                cols,
                [
                    "taken_at",
                    "completed_at",
                    "submitted_at",
                    "created_at",
                    "timestamp",
                    "date",
                ],
            )
            topic_col = self._pick_col(
                cols,
                ["topic", "subject", "exam_name", "quiz_name", "title", "category"],
            )

            safe_table = table.replace('"', '""')
            rows = conn.execute(f'SELECT * FROM "{safe_table}"').fetchall()

            entries = []
            has_completed_col = "completed_at" in cols
            has_total_col = "total" in cols
            for idx, row in enumerate(rows):
                row_dict = {k.lower(): row[k] for k in row.keys()}
                if (
                    has_completed_col
                    and row_dict.get("completed_at") is None
                    and (not has_total_col or not row_dict.get("total"))
                ):
                    continue
                score = self._extract_exam_score(row_dict, cols)
                if score is None:
                    continue

                dt = self._parse_datetime(row_dict.get(date_col)) if date_col else None
                topic = (
                    str(row_dict.get(topic_col) or "").strip()
                    if topic_col
                    else ""
                )
                if not topic:
                    topic = "General Exam"

                entries.append(
                    {
                        "date": dt.strftime("%Y-%m-%d") if dt else f"Exam {idx + 1}",
                        "sort_key": dt.isoformat() if dt else f"{idx:06d}",
                        "topic": topic,
                        "score": round(score, 1),
                    }
                )

                if topic not in result["topics"]:
                    result["topics"][topic] = {"exams": 0, "scores": []}
                result["topics"][topic]["exams"] += 1
                result["topics"][topic]["scores"].append(score)

            entries.sort(key=lambda x: x["sort_key"])
            result["exams_taken"] = len(entries)
            if entries:
                result["avg_score"] = round(
                    sum(e["score"] for e in entries) / len(entries), 1
                )
            result["scores"] = [
                {"date": e["date"], "topic": e["topic"], "score": e["score"]}
                for e in entries
            ]
            return result
        finally:
            conn.close()

    def _load_srs(self):
        """Load flashcard mastery breakdown (mastered, learning, new) from srs.db."""
        import datetime
        import os

        result = {
            "cards_mastered": 0,
            "cards_learning": 0,
            "cards_new": 0,
            "total_cards": 0,
            "due_today": 0,
        }
        db_path = os.path.join(self.db_dir, "srs.db")
        conn = self._connect_db(db_path)
        if conn is None:
            return result

        try:
            schema = self._get_schema_map(conn)
            table = self._pick_table(
                schema, ["srs_cards", "cards", "flashcards", "items", "decks"]
            )
            if not table:
                return result

            cols = schema[table]
            status_col = self._pick_col(
                cols, ["status", "state", "mastery", "level"]
            )
            reps_col = self._pick_col(
                cols, ["repetitions", "reps", "review_count", "streak", "box"]
            )
            interval_col = self._pick_col(
                cols, ["interval_days", "interval", "days"]
            )
            reviewed_col = self._pick_col(
                cols, ["last_reviewed", "reviewed_at", "last_review"]
            )
            due_col = self._pick_col(
                cols, ["next_review", "due_date", "due_at", "due"]
            )
            mastered_col = self._pick_col(cols, ["is_mastered", "mastered"])

            safe_table = table.replace('"', '""')
            rows = conn.execute(f'SELECT * FROM "{safe_table}"').fetchall()
            today = datetime.date.today()

            for row in rows:
                row_dict = {k.lower(): row[k] for k in row.keys()}
                category = None

                if mastered_col and row_dict.get(mastered_col):
                    category = "mastered"

                if category is None and status_col:
                    st = str(row_dict.get(status_col) or "").strip().lower()
                    if st in ("mastered", "mature", "known", "graduated"):
                        category = "mastered"
                    elif st in ("learning", "relearning", "review", "active"):
                        category = "learning"
                    elif st in ("new", "unseen", "unstudied"):
                        category = "new"

                if category is None:
                    reps = 0
                    interval = 0.0
                    if reps_col and row_dict.get(reps_col) is not None:
                        try:
                            reps = int(row_dict[reps_col])
                        except (TypeError, ValueError):
                            reps = 0
                    if interval_col and row_dict.get(interval_col) is not None:
                        try:
                            interval = float(row_dict[interval_col])
                        except (TypeError, ValueError):
                            interval = 0.0
                    has_reviewed = (
                        bool(row_dict.get(reviewed_col)) if reviewed_col else False
                    )

                    if interval >= 21 or reps >= 4:
                        category = "mastered"
                    elif reps > 0 or has_reviewed or (not reviewed_col and interval > 1):
                        category = "learning"
                    else:
                        category = "new"

                result[f"cards_{category}"] += 1
                result["total_cards"] += 1

                if due_col and row_dict.get(due_col) is not None:
                    due_dt = self._parse_datetime(row_dict.get(due_col))
                    if due_dt and due_dt.date() <= today:
                        result["due_today"] += 1

            return result
        finally:
            conn.close()

    def _scan_all_databases(self):
        """Inspect all SQLite databases inside db_dir and collect table row counts."""
        import os

        databases = {}
        if not os.path.isdir(self.db_dir):
            return databases

        for fname in sorted(os.listdir(self.db_dir)):
            if not fname.endswith(".db"):
                continue
            full_path = os.path.join(self.db_dir, fname)
            if not os.path.isfile(full_path):
                continue
            conn = self._connect_db(full_path)
            if conn is None:
                continue
            try:
                schema = self._get_schema_map(conn)
                tables = {}
                total_rows = 0
                for table in schema:
                    safe_table = table.replace('"', '""')
                    try:
                        count = conn.execute(
                            f'SELECT COUNT(*) FROM "{safe_table}"'
                        ).fetchone()[0]
                    except Exception:
                        count = 0
                    tables[table] = count
                    total_rows += count
                size_kb = round(os.path.getsize(full_path) / 1024.0, 1)
                databases[fname] = {
                    "tables": tables,
                    "total_rows": total_rows,
                    "size_kb": size_kb,
                }
            finally:
                conn.close()
        return databases

    def _merge_topics(self, study_topics, exam_topics):
        """Combine topic metrics across study sessions and exams."""
        all_names = set(study_topics.keys()) | set(exam_topics.keys())
        merged = []
        for name in all_names:
            st = study_topics.get(name, {})
            ex = exam_topics.get(name, {})
            sessions = st.get("sessions", 0)
            hours = round(st.get("hours", 0.0), 2)
            exams = ex.get("exams", 0)
            scores = ex.get("scores", [])
            avg_sc = round(sum(scores) / len(scores), 1) if scores else None
            activity_count = sessions + exams
            merged.append(
                {
                    "topic": name,
                    "sessions": sessions,
                    "hours": hours,
                    "exams": exams,
                    "avg_score": avg_sc,
                    "activity_count": activity_count,
                }
            )
        merged.sort(
            key=lambda x: (x["activity_count"], x["hours"], x["topic"]), reverse=True
        )
        return merged

    def _record_generation(self, html_path, stats):
        """Persist dashboard generation metadata into ~/.offline-ai/dashboard.db."""
        import json
        import os
        import sqlite3

        db_path = os.path.join(self.db_dir, "dashboard.db")
        try:
            conn = sqlite3.connect(db_path)
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS dashboard_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    generated_at TEXT NOT NULL,
                    html_path TEXT NOT NULL,
                    total_study_hours REAL DEFAULT 0.0,
                    cards_mastered INTEGER DEFAULT 0,
                    exams_taken INTEGER DEFAULT 0,
                    avg_score REAL DEFAULT 0.0,
                    study_streak INTEGER DEFAULT 0,
                    stats_json TEXT
                )
                """
            )
            conn.execute(
                """
                INSERT INTO dashboard_runs (
                    generated_at, html_path, total_study_hours,
                    cards_mastered, exams_taken, avg_score, study_streak, stats_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    stats["generated_at"],
                    html_path,
                    stats["total_study_hours"],
                    stats["cards_mastered"],
                    stats["exams_taken"],
                    stats["avg_score"],
                    stats["study_streak"],
                    json.dumps(stats),
                ),
            )
            conn.commit()
            conn.close()
        except Exception:
            pass

    def _build_study_hours_svg(self, daily_hours):
        """Render a 14-day vertical bar chart of daily study hours as inline SVG."""
        import html

        width = 640
        height = 260
        pad_l, pad_r, pad_t, pad_b = 46, 20, 24, 48
        plot_w = width - pad_l - pad_r
        plot_h = height - pad_t - pad_b

        max_val = max((d["hours"] for d in daily_hours), default=0.0)
        y_max = max(1.0, float(int(max_val) + 1))

        parts = [
            f'<svg viewBox="0 0 {width} {height}" class="chart-svg" role="img" '
            'aria-label="Study Hours Last 14 Days">'
        ]

        for step in range(5):
            frac = step / 4.0
            y = pad_t + plot_h * (1.0 - frac)
            label_val = y_max * frac
            parts.append(
                f'<line x1="{pad_l}" y1="{y:.1f}" x2="{width - pad_r}" y2="{y:.1f}" '
                'stroke="#0f3460" stroke-dasharray="3,3" stroke-width="1" />'
            )
            parts.append(
                f'<text x="{pad_l - 8}" y="{y + 4:.1f}" text-anchor="end" '
                'fill="#94a3b8" font-size="11">'
                f"{label_val:.1f}h</text>"
            )

        count = max(len(daily_hours), 1)
        slot_w = plot_w / count
        bar_w = max(10.0, slot_w * 0.62)

        for idx, item in enumerate(daily_hours):
            hrs = item["hours"]
            date_lbl = item["date"][5:]
            bar_h = (hrs / y_max) * plot_h if y_max > 0 else 0.0
            x = pad_l + idx * slot_w + (slot_w - bar_w) / 2.0
            y = pad_t + plot_h - bar_h
            fill = "#e94560" if hrs > 0 else "#0f3460"
            opacity = "0.95" if hrs > 0 else "0.45"
            tip = html.escape(f"{item['date']}: {hrs:.2f} hrs", quote=True)

            parts.append(
                f'<rect class="svg-tip" data-tip="{tip}" x="{x:.1f}" y="{y:.1f}" '
                f'width="{bar_w:.1f}" height="{max(bar_h, 2.0):.1f}" rx="4" '
                f'fill="{fill}" opacity="{opacity}">'
                f"<title>{tip}</title></rect>"
            )
            if hrs > 0:
                parts.append(
                    f'<text x="{x + bar_w / 2:.1f}" y="{max(pad_t + 10, y - 5):.1f}" '
                    'text-anchor="middle" fill="#e2e8f0" font-size="10">'
                    f"{hrs:.1f}</text>"
                )
            if idx % 2 == 0 or count <= 7:
                parts.append(
                    f'<text x="{x + bar_w / 2:.1f}" y="{height - 16}" '
                    'text-anchor="middle" fill="#94a3b8" font-size="10">'
                    f"{html.escape(date_lbl)}</text>"
                )

        if max_val == 0:
            parts.append(
                f'<text x="{width / 2:.1f}" y="{pad_t + plot_h / 2:.1f}" '
                'text-anchor="middle" fill="#94a3b8" font-size="13">'
                "No study sessions logged in the last 14 days</text>"
            )

        parts.append("</svg>")
        return "\n".join(parts)

    def _build_quiz_scores_svg(self, quiz_scores):
        """Render a line chart of exam scores over time as inline SVG."""
        import html

        width = 640
        height = 260
        pad_l, pad_r, pad_t, pad_b = 46, 24, 24, 48
        plot_w = width - pad_l - pad_r
        plot_h = height - pad_t - pad_b

        parts = [
            f'<svg viewBox="0 0 {width} {height}" class="chart-svg" role="img" '
            'aria-label="Quiz Scores Trend">'
        ]

        for val in (0, 25, 50, 75, 100):
            y = pad_t + plot_h * (1.0 - val / 100.0)
            parts.append(
                f'<line x1="{pad_l}" y1="{y:.1f}" x2="{width - pad_r}" y2="{y:.1f}" '
                'stroke="#0f3460" stroke-dasharray="3,3" stroke-width="1" />'
            )
            parts.append(
                f'<text x="{pad_l - 8}" y="{y + 4:.1f}" text-anchor="end" '
                f'fill="#94a3b8" font-size="11">{val}%</text>'
            )

        if not quiz_scores:
            parts.append(
                f'<text x="{width / 2:.1f}" y="{pad_t + plot_h / 2:.1f}" '
                'text-anchor="middle" fill="#94a3b8" font-size="13">'
                "No exam results recorded yet</text></svg>"
            )
            return "\n".join(parts)

        points = []
        n = len(quiz_scores)
        for idx, item in enumerate(quiz_scores):
            x = pad_l + (plot_w / 2.0 if n == 1 else (idx / (n - 1)) * plot_w)
            y = pad_t + plot_h * (1.0 - max(0.0, min(100.0, item["score"])) / 100.0)
            points.append((x, y, item))

        if n > 1:
            poly_pts = " ".join(f"{x:.1f},{y:.1f}" for x, y, _ in points)
            area_pts = (
                f"{points[0][0]:.1f},{pad_t + plot_h:.1f} "
                + poly_pts
                + f" {points[-1][0]:.1f},{pad_t + plot_h:.1f}"
            )
            parts.append(
                f'<polygon points="{area_pts}" fill="#e94560" opacity="0.16" />'
            )
            parts.append(
                f'<polyline points="{poly_pts}" fill="none" stroke="#e94560" '
                'stroke-width="3" stroke-linecap="round" stroke-linejoin="round" />'
            )

        label_step = max(1, n // 6)
        for idx, (x, y, item) in enumerate(points):
            tip = html.escape(
                f"{item['date']} | {item['topic']}: {item['score']:.1f}%", quote=True
            )
            parts.append(
                f'<circle class="svg-tip" data-tip="{tip}" cx="{x:.1f}" cy="{y:.1f}" '
                'r="5.5" fill="#e94560" stroke="#16213e" stroke-width="2">'
                f"<title>{tip}</title></circle>"
            )
            if idx % label_step == 0 or idx == n - 1:
                lbl = item["date"][-5:] if len(item["date"]) >= 5 else item["date"]
                parts.append(
                    f'<text x="{x:.1f}" y="{height - 16}" text-anchor="middle" '
                    f'fill="#94a3b8" font-size="10">{html.escape(lbl)}</text>'
                )

        parts.append("</svg>")
        return "\n".join(parts)

    def _build_flashcard_pie_svg(self, mastered, learning, new_cards):
        """Render a pie chart of flashcard mastery states as inline SVG."""
        import html
        import math

        width = 420
        height = 240
        cx, cy, r = 120, 120, 86
        total = mastered + learning + new_cards

        slices = [
            ("Mastered", mastered, "#2ec4b6"),
            ("Learning", learning, "#e94560"),
            ("New", new_cards, "#3b82f6"),
        ]

        parts = [
            f'<svg viewBox="0 0 {width} {height}" class="chart-svg" role="img" '
            'aria-label="Flashcard Mastery Breakdown">'
        ]

        if total == 0:
            parts.append(
                f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="#0f3460" opacity="0.55" />'
            )
            parts.append(
                f'<text x="{cx}" y="{cy + 4}" text-anchor="middle" '
                'fill="#94a3b8" font-size="12">No Cards</text>'
            )
        else:
            angle = -math.pi / 2.0
            for label, count, color in slices:
                if count <= 0:
                    continue
                frac = count / float(total)
                pct = frac * 100.0
                tip = html.escape(f"{label}: {count} ({pct:.1f}%)", quote=True)
                if frac >= 0.9999:
                    parts.append(
                        f'<circle class="svg-tip" data-tip="{tip}" cx="{cx}" cy="{cy}" '
                        f'r="{r}" fill="{color}"><title>{tip}</title></circle>'
                    )
                else:
                    end_angle = angle + frac * 2.0 * math.pi
                    x1 = cx + r * math.cos(angle)
                    y1 = cy + r * math.sin(angle)
                    x2 = cx + r * math.cos(end_angle)
                    y2 = cy + r * math.sin(end_angle)
                    large_arc = 1 if frac > 0.5 else 0
                    d = (
                        f"M {cx} {cy} L {x1:.2f} {y1:.2f} "
                        f"A {r} {r} 0 {large_arc} 1 {x2:.2f} {y2:.2f} Z"
                    )
                    parts.append(
                        f'<path class="svg-tip" data-tip="{tip}" d="{d}" '
                        f'fill="{color}" stroke="#16213e" stroke-width="2">'
                        f"<title>{tip}</title></path>"
                    )
                    angle = end_angle

        lx = 235
        ly = 62
        for idx, (label, count, color) in enumerate(slices):
            y = ly + idx * 44
            pct = (count / float(total) * 100.0) if total > 0 else 0.0
            parts.append(
                f'<rect x="{lx}" y="{y}" width="14" height="14" rx="3" fill="{color}" />'
            )
            parts.append(
                f'<text x="{lx + 22}" y="{y + 12}" fill="#e2e8f0" font-size="13" '
                f'font-weight="600">{label}</text>'
            )
            parts.append(
                f'<text x="{lx + 22}" y="{y + 28}" fill="#94a3b8" font-size="11">'
                f"{count} cards ({pct:.1f}%)</text>"
            )

        parts.append("</svg>")
        return "\n".join(parts)

    def _build_topics_svg(self, topics):
        """Render a horizontal bar chart of top topics covered as inline SVG."""
        import html

        top_items = topics[:8]
        width = 640
        row_h = 34
        pad_l, pad_r, pad_t, pad_b = 160, 54, 16, 16
        height = max(180, pad_t + pad_b + len(top_items) * row_h)
        plot_w = width - pad_l - pad_r

        parts = [
            f'<svg viewBox="0 0 {width} {height}" class="chart-svg" role="img" '
            'aria-label="Topics Covered">'
        ]

        if not top_items:
            parts.append(
                f'<text x="{width / 2:.1f}" y="{height / 2:.1f}" '
                'text-anchor="middle" fill="#94a3b8" font-size="13">'
                "No topics recorded from exams or study sessions yet</text></svg>"
            )
            return "\n".join(parts)

        max_act = max(item["activity_count"] for item in top_items) or 1
        for idx, item in enumerate(top_items):
            y = pad_t + idx * row_h
            bar_h = 20
            bar_w = max(8.0, (item["activity_count"] / float(max_act)) * plot_w)
            topic_name = item["topic"]
            short_name = (
                topic_name[:20] + "..." if len(topic_name) > 22 else topic_name
            )
            tip_parts = [f"{topic_name}: {item['sessions']} sessions ({item['hours']}h)"]
            if item["exams"] > 0:
                tip_parts.append(
                    f"{item['exams']} exams (avg {item['avg_score']}%)"
                )
            tip = html.escape(" | ".join(tip_parts), quote=True)

            parts.append(
                f'<text x="{pad_l - 10}" y="{y + 15}" text-anchor="end" '
                'fill="#cbd5e1" font-size="12">'
                f"{html.escape(short_name)}</text>"
            )
            parts.append(
                f'<rect x="{pad_l}" y="{y + 2}" width="{plot_w}" height="{bar_h}" '
                'rx="4" fill="#0f3460" opacity="0.45" />'
            )
            parts.append(
                f'<rect class="svg-tip" data-tip="{tip}" x="{pad_l}" y="{y + 2}" '
                f'width="{bar_w:.1f}" height="{bar_h}" rx="4" fill="#e94560">'
                f"<title>{tip}</title></rect>"
            )
            parts.append(
                f'<text x="{pad_l + bar_w + 8:.1f}" y="{y + 16}" '
                'fill="#e2e8f0" font-size="11">'
                f"{item['activity_count']}</text>"
            )

        parts.append("</svg>")
        return "\n".join(parts)

    def _build_html(self, stats, generated_date):
        """Build the complete responsive HTML5 dashboard document."""
        import html

        study_svg = self._build_study_hours_svg(stats["study_hours_last_14_days"])
        quiz_svg = self._build_quiz_scores_svg(stats["quiz_scores"])
        pie_svg = self._build_flashcard_pie_svg(
            stats["cards_mastered"], stats["cards_learning"], stats["cards_new"]
        )
        topics_svg = self._build_topics_svg(stats["topics"])

        db_rows_html = []
        for db_name, info in stats["databases"].items():
            table_summary = ", ".join(
                f"{html.escape(t)} ({c})" for t, c in info["tables"].items()
            ) or "empty"
            db_rows_html.append(
                "<tr>"
                f"<td><code>{html.escape(db_name)}</code></td>"
                f"<td>{info['total_rows']}</td>"
                f"<td>{info['size_kb']} KB</td>"
                f"<td>{table_summary}</td>"
                "</tr>"
            )
        if not db_rows_html:
            db_rows_html.append(
                '<tr><td colspan="4" class="muted">No SQLite databases found in ~/.offline-ai/</td></tr>'
            )

        exam_rows_html = []
        for ex in reversed(stats["quiz_scores"][-10:]):
            exam_rows_html.append(
                "<tr>"
                f"<td>{html.escape(ex['date'])}</td>"
                f"<td>{html.escape(ex['topic'])}</td>"
                f'<td><span class="badge">{ex["score"]:.1f}%</span></td>'
                "</tr>"
            )
        if not exam_rows_html:
            exam_rows_html.append(
                '<tr><td colspan="3" class="muted">No exams recorded yet</td></tr>'
            )

        session_rows_html = []
        for sess in stats["recent_sessions"]:
            session_rows_html.append(
                "<tr>"
                f"<td>{html.escape(sess['date'])}</td>"
                f"<td>{html.escape(sess['topic'])}</td>"
                f"<td>{sess['hours']:.2f} hrs</td>"
                f"<td>{html.escape(sess['type'])}</td>"
                "</tr>"
            )
        if not session_rows_html:
            session_rows_html.append(
                '<tr><td colspan="4" class="muted">No study sessions recorded yet</td></tr>'
            )

        streak = stats["study_streak"]
        longest = stats["longest_streak"]
        streak_label = "day" if streak == 1 else "days"

        return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>AU Study Dashboard — {html.escape(generated_date)}</title>
<style>
  :root {{
    --bg: #1a1a2e;
    --card: #16213e;
    --accent: #0f3460;
    --highlight: #e94560;
    --text: #f1f5f9;
    --muted: #94a3b8;
    --border: #1e3a5f;
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    background: var(--bg);
    color: var(--text);
    line-height: 1.5;
    padding: 24px;
  }}
  .container {{
    max-width: 1280px;
    margin: 0 auto;
  }}
  header {{
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 16px;
    background: linear-gradient(135deg, var(--card), var(--accent));
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 22px 28px;
    margin-bottom: 24px;
  }}
  header h1 {{
    font-size: 1.55rem;
    font-weight: 700;
    letter-spacing: -0.02em;
  }}
  .streak-pill {{
    display: inline-flex;
    align-items: center;
    gap: 10px;
    background: rgba(233, 69, 96, 0.16);
    border: 1px solid var(--highlight);
    color: #fff;
    padding: 10px 18px;
    border-radius: 999px;
    font-weight: 600;
  }}
  .streak-num {{
    color: var(--highlight);
    font-size: 1.25rem;
    font-weight: 800;
  }}
  .stats-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
    gap: 16px;
    margin-bottom: 24px;
  }}
  .stat-card {{
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 18px 20px;
    transition: transform 0.15s ease, border-color 0.15s ease;
  }}
  .stat-card:hover {{
    transform: translateY(-2px);
    border-color: var(--highlight);
  }}
  .stat-label {{
    color: var(--muted);
    font-size: 0.85rem;
    text-transform: uppercase;
    letter-spacing: 0.05em;
  }}
  .stat-value {{
    font-size: 2rem;
    font-weight: 800;
    color: #fff;
    margin-top: 6px;
  }}
  .stat-sub {{
    color: var(--highlight);
    font-size: 0.82rem;
    margin-top: 4px;
  }}
  .charts-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(460px, 1fr));
    gap: 20px;
    margin-bottom: 24px;
  }}
  .card {{
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 20px;
  }}
  .card-header {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 14px;
    border-bottom: 1px solid var(--accent);
    padding-bottom: 10px;
  }}
  .card-header h2 {{
    font-size: 1.05rem;
    font-weight: 700;
  }}
  .card-tag {{
    background: var(--accent);
    color: #cbd5e1;
    padding: 3px 10px;
    border-radius: 999px;
    font-size: 0.75rem;
  }}
  .chart-svg {{
    width: 100%;
    height: auto;
    display: block;
  }}
  .svg-tip {{
    cursor: pointer;
    transition: opacity 0.15s ease;
  }}
  .svg-tip:hover {{
    opacity: 0.78;
  }}
  .tabs {{
    display: flex;
    gap: 8px;
    flex-wrap: wrap;
  }}
  .tab-btn {{
    background: var(--accent);
    color: var(--text);
    border: 1px solid transparent;
    padding: 6px 14px;
    border-radius: 8px;
    cursor: pointer;
    font-size: 0.85rem;
    font-weight: 600;
  }}
  .tab-btn.active {{
    background: var(--highlight);
    color: #fff;
  }}
  .tab-panel {{
    display: none;
    overflow-x: auto;
    margin-top: 12px;
  }}
  .tab-panel.active {{
    display: block;
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 0.9rem;
  }}
  th, td {{
    text-align: left;
    padding: 10px 12px;
    border-bottom: 1px solid var(--accent);
  }}
  th {{
    color: var(--muted);
    font-weight: 600;
    font-size: 0.8rem;
    text-transform: uppercase;
  }}
  .badge {{
    background: rgba(233, 69, 96, 0.2);
    border: 1px solid var(--highlight);
    color: #fff;
    padding: 2px 8px;
    border-radius: 6px;
    font-weight: 600;
    font-size: 0.82rem;
  }}
  .muted {{
    color: var(--muted);
    text-align: center;
  }}
  #tooltip {{
    position: fixed;
    pointer-events: none;
    background: #0f3460;
    color: #fff;
    border: 1px solid var(--highlight);
    padding: 6px 10px;
    border-radius: 8px;
    font-size: 0.82rem;
    box-shadow: 0 8px 20px rgba(0, 0, 0, 0.45);
    opacity: 0;
    transition: opacity 0.1s ease;
    z-index: 999;
  }}
  @media (max-width: 640px) {{
    body {{ padding: 12px; }}
    .charts-grid {{ grid-template-columns: 1fr; }}
    header {{ padding: 16px; }}
    header h1 {{ font-size: 1.2rem; }}
  }}
</style>
</head>
<body>
<div id="tooltip"></div>
<div class="container">
  <header>
    <div>
      <h1>📊 AU Study Dashboard — Generated {html.escape(generated_date)}</h1>
      <p style="color: var(--muted); font-size: 0.9rem; margin-top: 4px;">
        Offline AI Study Progress Analytics · {len(stats["databases"])} SQLite Databases Aggregated
      </p>
    </div>
    <div class="streak-pill" title="Consecutive days with at least 1 Pomodoro session">
      <span>🔥 Study Streak</span>
      <span class="streak-num">{streak} {streak_label}</span>
      <span style="color: var(--muted); font-size: 0.8rem;">(Best: {longest})</span>
    </div>
  </header>

  <section class="stats-grid">
    <div class="stat-card">
      <div class="stat-label">Total Study Hours</div>
      <div class="stat-value">{stats["total_study_hours"]:.1f}h</div>
      <div class="stat-sub">{stats["total_sessions"]} completed sessions</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">Cards Mastered</div>
      <div class="stat-value">{stats["cards_mastered"]}</div>
      <div class="stat-sub">{stats["total_cards"]} total flashcards · {stats["due_today"]} due</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">Exams Taken</div>
      <div class="stat-value">{stats["exams_taken"]}</div>
      <div class="stat-sub">{len(stats["topics"])} topics covered</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">Avg Score</div>
      <div class="stat-value">{stats["avg_score"]:.1f}%</div>
      <div class="stat-sub">Across all graded exams</div>
    </div>
  </section>

  <section class="charts-grid">
    <div class="card">
      <div class="card-header">
        <h2>Study Hours (Last 14 Days)</h2>
        <span class="card-tag">study_sessions.db</span>
      </div>
      {study_svg}
    </div>

    <div class="card">
      <div class="card-header">
        <h2>Quiz Scores Trend</h2>
        <span class="card-tag">exams.db</span>
      </div>
      {quiz_svg}
    </div>

    <div class="card">
      <div class="card-header">
        <h2>Flashcard Mastery</h2>
        <span class="card-tag">srs.db</span>
      </div>
      {pie_svg}
    </div>

    <div class="card">
      <div class="card-header">
        <h2>Topics Covered</h2>
        <span class="card-tag">Exams + Sessions</span>
      </div>
      {topics_svg}
    </div>
  </section>

  <section class="card">
    <div class="card-header">
      <h2>Detailed Activity &amp; Database Explorer</h2>
      <div class="tabs">
        <button class="tab-btn active" data-tab="tab-sessions">Recent Sessions</button>
        <button class="tab-btn" data-tab="tab-exams">Recent Exams</button>
        <button class="tab-btn" data-tab="tab-dbs">All AU Databases ({len(stats["databases"])})</button>
      </div>
    </div>

    <div id="tab-sessions" class="tab-panel active">
      <table>
        <thead><tr><th>Date</th><th>Topic</th><th>Duration</th><th>Type</th></tr></thead>
        <tbody>{"".join(session_rows_html)}</tbody>
      </table>
    </div>

    <div id="tab-exams" class="tab-panel">
      <table>
        <thead><tr><th>Date</th><th>Topic</th><th>Score</th></tr></thead>
        <tbody>{"".join(exam_rows_html)}</tbody>
      </table>
    </div>

    <div id="tab-dbs" class="tab-panel">
      <table>
        <thead><tr><th>Database</th><th>Total Rows</th><th>Size</th><th>Tables</th></tr></thead>
        <tbody>{"".join(db_rows_html)}</tbody>
      </table>
    </div>
  </section>
</div>

<script>
(function () {{
  var tip = document.getElementById("tooltip");
  document.querySelectorAll(".svg-tip").forEach(function (el) {{
    el.addEventListener("mousemove", function (e) {{
      var text = el.getAttribute("data-tip");
      if (!text) return;
      tip.textContent = text;
      tip.style.left = (e.clientX + 12) + "px";
      tip.style.top = (e.clientY - 28) + "px";
      tip.style.opacity = "1";
    }});
    el.addEventListener("mouseleave", function () {{
      tip.style.opacity = "0";
    }});
  }});

  document.querySelectorAll(".tab-btn").forEach(function (btn) {{
    btn.addEventListener("click", function () {{
      var target = btn.getAttribute("data-tab");
      document.querySelectorAll(".tab-btn").forEach(function (b) {{
        b.classList.remove("active");
      }});
      document.querySelectorAll(".tab-panel").forEach(function (p) {{
        p.classList.remove("active");
      }});
      btn.classList.add("active");
      var panel = document.getElementById(target);
      if (panel) panel.classList.add("active");
    }});
  }});
}})();
</script>
</body>
</html>
"""

    def generate(self, auto_open: bool = True):
        """Aggregate all AU SQLite databases, render the HTML5 dashboard, and optionally open it."""
        import datetime
        import os
        import subprocess

        study = self._load_study_sessions()
        exams = self._load_exams()
        srs = self._load_srs()
        databases = self._scan_all_databases()
        topics = self._merge_topics(study["topics"], exams["topics"])

        now = datetime.datetime.now()
        generated_date = now.strftime("%Y-%m-%d")

        stats = {
            "total_study_hours": study["total_hours"],
            "total_sessions": study["total_sessions"],
            "study_hours_last_14_days": study["daily_hours"],
            "study_streak": study["study_streak"],
            "longest_streak": study["longest_streak"],
            "recent_sessions": study["recent_sessions"],
            "cards_mastered": srs["cards_mastered"],
            "cards_learning": srs["cards_learning"],
            "cards_new": srs["cards_new"],
            "total_cards": srs["total_cards"],
            "due_today": srs["due_today"],
            "exams_taken": exams["exams_taken"],
            "avg_score": exams["avg_score"],
            "quiz_scores": exams["scores"],
            "topics": topics,
            "databases": databases,
            "generated_at": now.isoformat(timespec="seconds"),
        }

        html_path = os.path.join(self.output_dir, "au_dashboard.html")
        html_content = self._build_html(stats, generated_date)
        with open(html_path, "w", encoding="utf-8") as fh:
            fh.write(html_content)

        self._record_generation(html_path, stats)

        if auto_open:
            try:
                subprocess.run(["open", html_path], check=False)
            except Exception:
                pass

        return {
            "success": True,
            "html_path": html_path,
            "stats": stats,
        }
