#!/usr/bin/env python3
"""Timed exam simulator with LLM-powered generation and grading for AU."""


class AUExamSimulator:
    """Offline timed exam simulator with SQLite persistence, grading, and analytics."""

    def __init__(self, db_path: str = None):
        """Initialize the exam simulator and ensure database tables exist."""
        import os

        self.db_path = os.path.expanduser(db_path or "~/.offline-ai/exams.db")
        self.notes_dir = os.path.expanduser("~/Documents/AU_Notes/Exams")
        db_dir = os.path.dirname(self.db_path)
        if db_dir:
            os.makedirs(db_dir, exist_ok=True)
        self._init_db()

    def _query_brain(self, prompt, model="au-assistant:latest"):
        import urllib.request, json
        target_model = model
        try:
            with urllib.request.urlopen("http://localhost:11434/api/ps", timeout=2) as ps:
                running = [m.get("name", "") for m in json.loads(ps.read().decode()).get("models", [])]
                for cand in ("au-study:latest", "au-assistant:latest", "au-notebooklm:latest"):
                    if cand in running:
                        target_model = cand
                        break
        except Exception:
            pass
        try:
            data = json.dumps({"model": target_model, "prompt": prompt, "stream": False}).encode()
            req = urllib.request.Request("http://localhost:11434/api/generate", data=data,
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                return json.loads(resp.read().decode()).get("response", "")
        except:
            return "Brain unavailable"

    def _connect(self):
        import sqlite3

        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS exam_sessions (
                    id TEXT PRIMARY KEY,
                    topic TEXT NOT NULL,
                    num_questions INTEGER NOT NULL,
                    time_limit_min INTEGER NOT NULL,
                    started_at TEXT NOT NULL,
                    completed_at TEXT,
                    score INTEGER DEFAULT 0,
                    total INTEGER DEFAULT 0,
                    grade TEXT DEFAULT '',
                    answers_json TEXT DEFAULT '{}'
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS exam_questions (
                    id TEXT PRIMARY KEY,
                    exam_id TEXT NOT NULL,
                    question_num INTEGER NOT NULL,
                    question_text TEXT NOT NULL,
                    options_json TEXT NOT NULL,
                    correct_answer TEXT NOT NULL,
                    student_answer TEXT,
                    is_correct INTEGER DEFAULT 0,
                    points INTEGER DEFAULT 1,
                    FOREIGN KEY (exam_id) REFERENCES exam_sessions(id)
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_exam_questions_exam_id
                ON exam_questions(exam_id)
                """
            )
            conn.commit()

    def _now_utc(self):
        import datetime

        return datetime.datetime.now(datetime.timezone.utc)

    def _parse_iso(self, ts: str):
        import datetime

        if not ts:
            return self._now_utc()
        normalized = ts.strip()
        if normalized.endswith("Z"):
            normalized = normalized[:-1] + "+00:00"
        dt = datetime.datetime.fromisoformat(normalized)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt

    def _extract_json(self, raw_text: str):
        import json
        import re

        if not raw_text or raw_text == "Brain unavailable":
            return None
        cleaned = raw_text.strip()
        fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, re.IGNORECASE)
        if fence_match:
            cleaned = fence_match.group(1).strip()
        try:
            return json.loads(cleaned)
        except Exception:
            pass
        for open_ch, close_ch in (("[", "]"), ("{", "}")):
            start = cleaned.find(open_ch)
            end = cleaned.rfind(close_ch)
            if start != -1 and end > start:
                try:
                    return json.loads(cleaned[start : end + 1])
                except Exception:
                    continue
        return None

    def _compute_grade(self, percentage: float) -> str:
        if percentage >= 90.0:
            return "A"
        if percentage >= 80.0:
            return "B"
        if percentage >= 70.0:
            return "C"
        if percentage >= 60.0:
            return "D"
        return "F"

    def _fallback_questions(self, topic: str, count: int, start_num: int = 1) -> list[dict]:
        clean_topic = (topic or "General Knowledge").strip()
        templates = [
            {
                "question": f"Which statement best describes a core concept of {clean_topic}?",
                "type": "mcq",
                "options": [
                    f"A) Fundamental principles and structured application of {clean_topic}",
                    f"B) Unrelated random guesswork outside {clean_topic}",
                    "C) Avoiding verification or testing completely",
                    "D) Ignoring foundational definitions",
                ],
                "correct_answer": "A",
                "points": 1,
            },
            {
                "question": f"In {clean_topic}, what is the recommended approach before finalizing a solution?",
                "type": "mcq",
                "options": [
                    "A) Skip all validation steps",
                    f"B) Verify assumptions and test edge cases in {clean_topic}",
                    "C) Remove all documentation",
                    "D) Assume inputs never vary",
                ],
                "correct_answer": "B",
                "points": 1,
            },
            {
                "question": f"Explain one key principle or practical use case of {clean_topic}.",
                "type": "short_answer",
                "options": [],
                "correct_answer": f"A clear explanation of a core principle, mechanism, or real-world application of {clean_topic}.",
                "points": 1,
            },
        ]
        result = []
        for idx in range(count):
            tmpl = templates[idx % len(templates)]
            result.append(
                {
                    "num": start_num + idx,
                    "question": tmpl["question"],
                    "type": tmpl["type"],
                    "options": list(tmpl["options"]),
                    "correct_answer": tmpl["correct_answer"],
                    "points": tmpl["points"],
                }
            )
        return result

    def _generate_questions(self, topic: str, num_questions: int, context: str = "") -> list[dict]:
        if num_questions <= 0:
            return []

        ctx_block = (
            f"\nGround the questions directly across ALL sections of this uploaded source material:\n{context[:3200]}\n"
            if context and context.strip()
            else ""
        )
        prompt = (
            f"Create an exam on the topic(s): {topic!r} with exactly {num_questions} questions.\n"
            "Cover multiple concepts evenly (not just a single subtopic).\n"
            f"{ctx_block}"
            "Mix multiple-choice ('mcq', about 70%) and short-answer ('short_answer', about 30%) questions.\n"
            "Return ONLY a valid JSON array where each element has:\n"
            '- "num": integer starting at 1\n'
            '- "question": string\n'
            '- "type": "mcq" or "short_answer"\n'
            '- "options": list of 4 strings like ["A) ...", "B) ...", "C) ...", "D) ..."] for mcq, or [] for short_answer\n'
            '- "correct_answer": letter like "A" (for mcq) or concise expected answer string (for short_answer)\n'
            '- "points": integer (1)\n'
        )
        raw = self._query_brain(prompt)
        parsed = self._extract_json(raw)
        items = []
        if isinstance(parsed, dict) and isinstance(parsed.get("questions"), list):
            items = parsed["questions"]
        elif isinstance(parsed, list):
            items = parsed

        normalized = []
        for item in items:
            if not isinstance(item, dict):
                continue
            q_text = str(item.get("question") or item.get("question_text") or "").strip()
            if not q_text:
                continue
            raw_options = item.get("options")
            options = (
                [str(opt).strip() for opt in raw_options if str(opt).strip()]
                if isinstance(raw_options, list)
                else []
            )
            q_type = str(item.get("type") or "").strip().lower()
            if q_type not in ("mcq", "short_answer"):
                q_type = "mcq" if len(options) >= 2 else "short_answer"
            if q_type == "mcq" and len(options) < 2:
                q_type = "short_answer"
                options = []
            elif q_type == "short_answer":
                options = []

            correct_ans = str(item.get("correct_answer") or item.get("answer") or "").strip()
            if not correct_ans:
                correct_ans = "A" if q_type == "mcq" else f"Key concept of {topic}"

            try:
                points = max(1, int(item.get("points", 1)))
            except Exception:
                points = 1

            normalized.append(
                {
                    "num": len(normalized) + 1,
                    "question": q_text,
                    "type": q_type,
                    "options": options,
                    "correct_answer": correct_ans,
                    "points": points,
                }
            )
            if len(normalized) >= num_questions:
                break

        if len(normalized) < num_questions:
            remaining = num_questions - len(normalized)
            normalized.extend(
                self._fallback_questions(topic, remaining, start_num=len(normalized) + 1)
            )
        return normalized

    def _extract_option_letter(self, text: str) -> str:
        import re

        cleaned = (text or "").strip()
        if not cleaned:
            return ""
        match = re.match(r"^([A-Za-z])(?:\s*[\)\.\:\-]|$)", cleaned)
        if match and (len(cleaned) == 1 or cleaned[1] in ").:- "):
            return match.group(1).upper()
        return ""

    def _grade_mcq(self, student_answer: str, correct_answer: str, options: list[str]) -> bool:
        s_clean = (student_answer or "").strip()
        c_clean = (correct_answer or "").strip()
        if not s_clean or not c_clean:
            return False
        if s_clean.lower() == c_clean.lower():
            return True

        s_letter = self._extract_option_letter(s_clean)
        c_letter = self._extract_option_letter(c_clean)
        if s_letter and c_letter:
            if len(s_clean) == 1 or len(c_clean) == 1:
                return s_letter == c_letter

        if len(s_clean) == 1 and s_letter and options:
            for opt in options:
                if self._extract_option_letter(opt) == s_letter:
                    opt_body = opt.split(")", 1)[-1].split(".", 1)[-1].strip().lower()
                    if opt.strip().lower() == c_clean.lower() or opt_body == c_clean.lower():
                        return True
        if len(c_clean) == 1 and c_letter and options:
            for opt in options:
                if self._extract_option_letter(opt) == c_letter:
                    opt_body = opt.split(")", 1)[-1].split(".", 1)[-1].strip().lower()
                    if opt.strip().lower() == s_clean.lower() or opt_body == s_clean.lower():
                        return True
        return False

    def _grade_short_answer(
        self, question_text: str, correct_answer: str, student_answer: str
    ) -> bool:
        import re

        s_clean = (student_answer or "").strip()
        c_clean = (correct_answer or "").strip()
        if not s_clean:
            return False
        if c_clean and s_clean.lower() == c_clean.lower():
            return True

        prompt = (
            "Grade the student's short answer strictly and fairly.\n"
            f"Question: {question_text}\n"
            f"Expected Answer: {c_clean}\n"
            f"Student Answer: {s_clean}\n"
            'Return ONLY valid JSON: {"is_correct": true} or {"is_correct": false}'
        )
        raw = self._query_brain(prompt)
        if raw and raw != "Brain unavailable":
            parsed = self._extract_json(raw)
            if isinstance(parsed, dict) and "is_correct" in parsed:
                val = parsed["is_correct"]
                if isinstance(val, bool):
                    return val
                if isinstance(val, str):
                    return val.strip().lower() in ("true", "yes", "1", "correct")
            upper_raw = raw.strip().upper()
            if "INCORRECT" in upper_raw or "FALSE" in upper_raw:
                return False
            if "CORRECT" in upper_raw or "TRUE" in upper_raw:
                return True

        if not c_clean:
            return len(s_clean.split()) >= 3

        stopwords = {
            "the", "a", "an", "is", "are", "was", "were", "be", "to", "of",
            "and", "or", "in", "on", "for", "with", "that", "this", "it", "as",
            "by", "from", "at",
        }
        c_tokens = {
            t for t in re.findall(r"[a-z0-9]+", c_clean.lower())
            if t not in stopwords and len(t) > 2
        }
        s_tokens = {
            t for t in re.findall(r"[a-z0-9]+", s_clean.lower())
            if t not in stopwords and len(t) > 2
        }
        if not c_tokens:
            return s_clean.lower() in c_clean.lower() or c_clean.lower() in s_clean.lower()
        overlap = len(c_tokens & s_tokens) / len(c_tokens)
        return overlap >= 0.5

    def _summarize_weak_area_text(self, question_text: str) -> str:
        import re

        cleaned = re.sub(
            r"^(what is|what are|explain|describe|which statement|in [^,]+,)\s+",
            "",
            (question_text or "").strip(),
            flags=re.IGNORECASE,
        )
        cleaned = cleaned.rstrip("?.! ").strip()
        words = cleaned.split()
        if len(words) > 8:
            cleaned = " ".join(words[:8]) + "..."
        return cleaned or "General Review"

    def _identify_weak_areas(self, topic: str, missed_questions: list[dict]) -> list[str]:
        if not missed_questions:
            return []

        q_lines = "\n".join(f"- Q{q['num']}: {q['question']}" for q in missed_questions)
        prompt = (
            f"A student missed these questions on {topic}:\n{q_lines}\n"
            "List 1 to 5 concise weak areas/concepts to review.\n"
            'Return ONLY a JSON array of short strings, e.g. ["Recursion base cases", "Time complexity"].'
        )
        raw = self._query_brain(prompt)
        parsed = self._extract_json(raw)
        if isinstance(parsed, list):
            areas = []
            seen = set()
            for item in parsed:
                label = str(item).strip()
                if label and label.lower() not in seen:
                    seen.add(label.lower())
                    areas.append(label)
            if areas:
                return areas[:5]

        fallback = []
        seen = set()
        for q in missed_questions:
            label = self._summarize_weak_area_text(q["question"])
            if label.lower() not in seen:
                seen.add(label.lower())
                fallback.append(label)
        return fallback[:5]

    def _save_exam_report(self, exam_id: str, topic: str, summary: dict):
        import os

        try:
            os.makedirs(self.notes_dir, exist_ok=True)
            safe_topic = "".join(
                ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in topic.strip()
            ).strip("_") or "exam"
            report_path = os.path.join(self.notes_dir, f"{safe_topic}_{exam_id}.md")
            lines = [
                f"# Exam Report: {topic}",
                "",
                f"- **Exam ID:** `{exam_id}`",
                f"- **Score:** {summary['score']} / {summary['total']} ({summary['percentage']}%)",
                f"- **Grade:** {summary['grade']}",
                f"- **Time Taken:** {summary['time_taken_min']} min",
                "",
                "## Results",
                "",
            ]
            for r in summary["results"]:
                status = "PASS" if r["is_correct"] else "MISS"
                lines.append(
                    f"- **Q{r['num']} [{status}]:** {r['question']} "
                    f"(Your answer: `{r['student_answer']}` | Expected: `{r['correct_answer']}`)"
                )
            if summary["weak_areas"]:
                lines.extend(["", "## Weak Areas", ""])
                for area in summary["weak_areas"]:
                    lines.append(f"- {area}")
            with open(report_path, "w", encoding="utf-8") as fh:
                fh.write("\n".join(lines) + "\n")
        except Exception:
            pass

    def start_exam(
        self, topic: str, num_questions: int = 10, time_limit_min: int = 30, context: str = ""
    ) -> dict:
        """Generate questions, persist a new timed exam session, and return the exam payload."""
        import json
        import uuid

        clean_topic = (topic or "General").strip()
        count = max(1, int(num_questions))
        limit_min = max(1, int(time_limit_min))

        questions = self._generate_questions(clean_topic, count, context=context)
        exam_id = f"exam_{uuid.uuid4().hex[:12]}"
        started_at = self._now_utc().isoformat()
        total_points = sum(q["points"] for q in questions)

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO exam_sessions
                (id, topic, num_questions, time_limit_min, started_at, completed_at, score, total, grade, answers_json)
                VALUES (?, ?, ?, ?, ?, NULL, 0, ?, '', '{}')
                """,
                (exam_id, clean_topic, len(questions), limit_min, started_at, total_points),
            )
            for q in questions:
                q_id = f"q_{uuid.uuid4().hex[:12]}"
                conn.execute(
                    """
                    INSERT INTO exam_questions
                    (id, exam_id, question_num, question_text, options_json, correct_answer, student_answer, is_correct, points)
                    VALUES (?, ?, ?, ?, ?, ?, NULL, 0, ?)
                    """,
                    (
                        q_id,
                        exam_id,
                        q["num"],
                        q["question"],
                        json.dumps(q["options"]),
                        q["correct_answer"],
                        q["points"],
                    ),
                )
            conn.commit()

        public_questions = [
            {
                "num": q["num"],
                "question": q["question"],
                "options": q["options"],
                "type": q["type"],
            }
            for q in questions
        ]
        return {
            "exam_id": exam_id,
            "topic": clean_topic,
            "questions": public_questions,
            "time_limit_min": limit_min,
            "started_at": started_at,
        }

    def submit_answers(self, exam_id: str, answers: dict) -> dict:
        """Grade all answers for an exam session, persist scores and grade, and return results."""
        import json

        answers = answers or {}
        now = self._now_utc()

        with self._connect() as conn:
            session = conn.execute(
                "SELECT * FROM exam_sessions WHERE id = ?", (exam_id,)
            ).fetchone()
            if session is None:
                raise ValueError(f"Exam session not found: {exam_id}")

            rows = conn.execute(
                "SELECT * FROM exam_questions WHERE exam_id = ? ORDER BY question_num ASC",
                (exam_id,),
            ).fetchall()

            results = []
            missed_questions = []
            score = 0
            total = 0

            for row in rows:
                q_num = int(row["question_num"])
                options = json.loads(row["options_json"] or "[]")
                q_type = "mcq" if len(options) > 0 else "short_answer"
                points = int(row["points"] or 1)
                total += points

                raw_ans = answers.get(q_num, answers.get(str(q_num), ""))
                student_ans = "" if raw_ans is None else str(raw_ans).strip()
                correct_ans = str(row["correct_answer"] or "").strip()

                if q_type == "mcq":
                    is_correct = self._grade_mcq(student_ans, correct_ans, options)
                else:
                    is_correct = self._grade_short_answer(
                        row["question_text"], correct_ans, student_ans
                    )

                earned = points if is_correct else 0
                score += earned

                conn.execute(
                    """
                    UPDATE exam_questions
                    SET student_answer = ?, is_correct = ?
                    WHERE id = ?
                    """,
                    (student_ans, 1 if is_correct else 0, row["id"]),
                )

                entry = {
                    "num": q_num,
                    "question": row["question_text"],
                    "type": q_type,
                    "student_answer": student_ans,
                    "correct_answer": correct_ans,
                    "is_correct": bool(is_correct),
                    "points": earned,
                    "max_points": points,
                }
                results.append(entry)
                if not is_correct:
                    missed_questions.append(entry)

            percentage = round((score / total) * 100.0, 2) if total > 0 else 0.0
            grade = self._compute_grade(percentage)
            weak_areas = self._identify_weak_areas(session["topic"], missed_questions)

            started_dt = self._parse_iso(session["started_at"])
            time_taken_min = round(max(0.0, (now - started_dt).total_seconds() / 60.0), 2)
            completed_at = now.isoformat()
            normalized_answers = {str(k): v for k, v in answers.items()}

            conn.execute(
                """
                UPDATE exam_sessions
                SET completed_at = ?, score = ?, total = ?, grade = ?, answers_json = ?
                WHERE id = ?
                """,
                (
                    completed_at,
                    score,
                    total,
                    grade,
                    json.dumps(normalized_answers),
                    exam_id,
                ),
            )
            conn.commit()

        summary = {
            "exam_id": exam_id,
            "score": score,
            "total": total,
            "percentage": percentage,
            "grade": grade,
            "results": results,
            "weak_areas": weak_areas,
            "time_taken_min": time_taken_min,
        }
        self._save_exam_report(exam_id, session["topic"], summary)
        return summary

    def exam_status(self, exam_id: str) -> dict:
        """Return active state, remaining time in minutes, and count of answered questions."""
        import json

        with self._connect() as conn:
            session = conn.execute(
                "SELECT * FROM exam_sessions WHERE id = ?", (exam_id,)
            ).fetchone()
            if session is None:
                return {"active": False, "time_remaining_min": 0.0, "questions_answered": 0}

            answered_row = conn.execute(
                """
                SELECT COUNT(*) AS cnt
                FROM exam_questions
                WHERE exam_id = ? AND student_answer IS NOT NULL AND TRIM(student_answer) != ''
                """,
                (exam_id,),
            ).fetchone()
            questions_answered = int(answered_row["cnt"]) if answered_row else 0

            if questions_answered == 0 and session["answers_json"]:
                try:
                    saved = json.loads(session["answers_json"])
                    if isinstance(saved, dict):
                        questions_answered = sum(
                            1 for v in saved.values() if str(v or "").strip() != ""
                        )
                except Exception:
                    pass

            if session["completed_at"]:
                return {
                    "active": False,
                    "time_remaining_min": 0.0,
                    "questions_answered": questions_answered,
                }

            started_dt = self._parse_iso(session["started_at"])
            elapsed_min = max(0.0, (self._now_utc() - started_dt).total_seconds() / 60.0)
            remaining = round(max(0.0, float(session["time_limit_min"]) - elapsed_min), 2)
            return {
                "active": remaining > 0.0,
                "time_remaining_min": remaining,
                "questions_answered": questions_answered,
            }

    def history(self, limit: int = 10) -> list[dict]:
        """Return recent exam sessions ordered from newest to oldest."""
        safe_limit = max(1, int(limit))
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, topic, num_questions, time_limit_min, started_at, completed_at, score, total, grade
                FROM exam_sessions
                ORDER BY started_at DESC, rowid DESC
                LIMIT ?
                """,
                (safe_limit,),
            ).fetchall()

        items = []
        for row in rows:
            score = int(row["score"] or 0)
            total = int(row["total"] or 0)
            pct = round((score / total) * 100.0, 2) if total > 0 and row["completed_at"] else 0.0
            items.append(
                {
                    "exam_id": row["id"],
                    "topic": row["topic"],
                    "num_questions": int(row["num_questions"]),
                    "time_limit_min": int(row["time_limit_min"]),
                    "started_at": row["started_at"],
                    "completed_at": row["completed_at"],
                    "score": score,
                    "total": total,
                    "percentage": pct,
                    "grade": row["grade"] or "",
                    "status": "completed" if row["completed_at"] else "active",
                }
            )
        return items

    def analytics(self, topic: str = "") -> dict:
        """Compute aggregate performance metrics, trend, and weak areas across completed exams."""
        clean_topic = (topic or "").strip()
        with self._connect() as conn:
            if clean_topic:
                sessions = conn.execute(
                    """
                    SELECT id, topic, score, total, started_at
                    FROM exam_sessions
                    WHERE completed_at IS NOT NULL AND LOWER(topic) LIKE LOWER(?)
                    ORDER BY started_at ASC, rowid ASC
                    """,
                    (f"%{clean_topic}%",),
                ).fetchall()
            else:
                sessions = conn.execute(
                    """
                    SELECT id, topic, score, total, started_at
                    FROM exam_sessions
                    WHERE completed_at IS NOT NULL
                    ORDER BY started_at ASC, rowid ASC
                    """
                ).fetchall()

            if not sessions:
                return {
                    "avg_score": 0.0,
                    "exams_taken": 0,
                    "best_score": 0.0,
                    "worst_score": 0.0,
                    "improvement_trend": "insufficient_data",
                    "weak_areas": [],
                }

            percentages = []
            session_ids = []
            low_topics = []
            for s in sessions:
                session_ids.append(s["id"])
                total = int(s["total"] or 0)
                score = int(s["score"] or 0)
                pct = (score / total) * 100.0 if total > 0 else 0.0
                percentages.append(pct)
                if pct < 70.0:
                    low_topics.append(s["topic"])

            exams_taken = len(percentages)
            avg_score = round(sum(percentages) / exams_taken, 2)
            best_score = round(max(percentages), 2)
            worst_score = round(min(percentages), 2)

            if exams_taken < 2:
                trend = "insufficient_data"
            else:
                mid = exams_taken // 2
                earlier_avg = sum(percentages[:mid]) / mid
                recent_avg = sum(percentages[mid:]) / (exams_taken - mid)
                diff = recent_avg - earlier_avg
                if diff >= 3.0:
                    trend = "improving"
                elif diff <= -3.0:
                    trend = "declining"
                else:
                    trend = "stable"

            placeholders = ",".join("?" for _ in session_ids)
            missed_rows = conn.execute(
                f"""
                SELECT question_text
                FROM exam_questions
                WHERE exam_id IN ({placeholders}) AND is_correct = 0
                ORDER BY rowid DESC
                LIMIT 20
                """,
                session_ids,
            ).fetchall()

        weak_areas = []
        seen = set()
        for t in low_topics:
            if t and t.lower() not in seen:
                seen.add(t.lower())
                weak_areas.append(t)
        for mr in missed_rows:
            label = self._summarize_weak_area_text(mr["question_text"])
            if label.lower() not in seen:
                seen.add(label.lower())
                weak_areas.append(label)
            if len(weak_areas) >= 10:
                break

        return {
            "avg_score": avg_score,
            "exams_taken": exams_taken,
            "best_score": best_score,
            "worst_score": worst_score,
            "improvement_trend": trend,
            "weak_areas": weak_areas,
        }
