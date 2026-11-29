#!/usr/bin/env python3
"""AU Conversational Socratic Tutor Module."""


class AUSocraticTutor:
    """Conversational Socratic tutor using guided questioning and SQLite persistence."""

    def __init__(self, db_path=None, model="au-assistant:latest"):
        """Initialize the Socratic tutor with SQLite storage and default LLM model."""
        import os

        if db_path is None:
            db_dir = os.path.expanduser("~/.offline-ai")
            os.makedirs(db_dir, exist_ok=True)
            self.db_path = os.path.join(db_dir, "socratic.db")
        else:
            parent = os.path.dirname(os.path.abspath(db_path))
            if parent:
                os.makedirs(parent, exist_ok=True)
            self.db_path = db_path

        self.model = model
        self._init_db()

    def _get_conn(self):
        """Return a configured SQLite connection."""
        import sqlite3

        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        """Create required SQLite tables if they do not exist."""
        with self._get_conn() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    topic TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    turns INT DEFAULT 0,
                    correct INT DEFAULT 0,
                    incorrect INT DEFAULT 0,
                    completed_at TEXT,
                    difficulty TEXT DEFAULT 'medium'
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS turns (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    turn_num INT NOT NULL,
                    question TEXT NOT NULL,
                    student_answer TEXT,
                    evaluation TEXT,
                    is_correct INT,
                    hint TEXT,
                    FOREIGN KEY (session_id) REFERENCES sessions(id)
                )
                """
            )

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

    def _parse_json(self, text):
        """Extract and parse a JSON object from LLM text output."""
        import json, re

        if not text or text == "Brain unavailable":
            return None

        cleaned = re.sub(r"```(?:json)?", "", text).replace("```", "").strip()
        try:
            parsed = json.loads(cleaned)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass

        match = re.search(r"\{[\s\S]*\}", cleaned)
        if match:
            try:
                parsed = json.loads(match.group(0))
                if isinstance(parsed, dict):
                    return parsed
            except Exception:
                pass
        return None

    def _normalize_difficulty(self, difficulty):
        """Normalize difficulty label to easy, medium, or hard."""
        val = (difficulty or "medium").strip().lower()
        if val in ("easy", "medium", "hard"):
            return val
        return "medium"

    def _adjust_difficulty(self, current, is_correct):
        """Step difficulty up after a correct answer or down after an incorrect one."""
        levels = ["easy", "medium", "hard"]
        cur = self._normalize_difficulty(current)
        idx = levels.index(cur)
        if is_correct:
            return levels[min(idx + 1, len(levels) - 1)]
        return levels[max(idx - 1, 0)]

    def _fallback_question(self, topic, difficulty, turn_num, was_correct=None):
        """Generate a deterministic Socratic fallback question when the LLM is unavailable."""
        diff = self._normalize_difficulty(difficulty)
        if turn_num == 1:
            prompts = {
                "easy": (
                    f"In your own words, what problem does {topic} try to solve, and where have you seen it used?",
                    f"Think about the core purpose of {topic} before worrying about technical details."
                ),
                "medium": (
                    f"What are the fundamental building blocks or principles behind {topic}, and how do they interact?",
                    f"Focus on the relationship between inputs, rules, and outcomes in {topic}."
                ),
                "hard": (
                    f"What key constraint or assumption makes {topic} work, and what breaks if that assumption fails?",
                    f"Consider boundary conditions or failure cases where {topic} stops behaving as expected."
                ),
            }
            return prompts[diff]

        if was_correct is False:
            return (
                f"Let's step back a bit on {topic}: what is one simple example you already know that illustrates how it behaves?",
                f"Start with the smallest concrete case of {topic} you can picture."
            )

        progressive = [
            (
                f"Good start! Why does that mechanism in {topic} matter in practice, and what would happen without it?",
                f"Compare a system using {topic} against one without it."
            ),
            (
                f"Building on your reasoning, how would you apply {topic} to handle an edge case or unexpected input?",
                f"Test your mental model against an extreme or unusual scenario in {topic}."
            ),
            (
                f"Can you identify a common misconception about {topic} and explain why it is flawed?",
                f"Think about what beginners often confuse when learning {topic}."
            ),
        ]
        return progressive[(turn_num - 2) % len(progressive)]

    def _heuristic_evaluate(self, response, topic):
        """Evaluate an answer locally when the LLM brain is unavailable."""
        text = (response or "").strip()
        lowered = text.lower()
        uncertain_phrases = {
            "", "?", "idk", "i don't know", "i do not know", "no idea",
            "not sure", "skip", "pass", "none", "n/a", "help"
        }
        words = [w for w in text.split() if len(w) > 1]
        if lowered in uncertain_phrases or len(words) < 3:
            return {
                "is_correct": False,
                "evaluation": "Your response is too brief or uncertain to show the underlying reasoning yet.",
                "explanation": f"No worries—let's break {topic} down into smaller pieces rather than jumping straight to the answer.",
                "encouragement": "Every gap we spot is a chance to make the concept click. Let's try an easier angle!",
            }
        return {
            "is_correct": True,
            "evaluation": "Solid reasoning that engages meaningfully with the core idea.",
            "explanation": f"You captured key intuition about {topic}. Let's push your understanding one level deeper.",
            "encouragement": "Great thinking—keep building on that insight!",
        }

    def _save_report_card(self, report):
        """Optionally write a Markdown session report card under ~/Documents/AU_Notes/Socratic."""
        import os, re
        from datetime import datetime

        try:
            notes_dir = os.path.expanduser("~/Documents/AU_Notes/Socratic")
            os.makedirs(notes_dir, exist_ok=True)
            safe_topic = re.sub(r"[^a-zA-Z0-9_-]", "_", report["topic"][:32]).strip("_") or "session"
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            path = os.path.join(notes_dir, f"Socratic_{safe_topic}_{stamp}.md")
            weak_lines = "\n".join(f"- {w}" for w in report["weak_areas"]) if report["weak_areas"] else "- None identified"
            md = (
                f"# Socratic Tutor Report Card: {report['topic']}\n\n"
                f"- **Session ID:** `{report['session_id']}`\n"
                f"- **Total Turns:** {report['total_turns']}\n"
                f"- **Correct:** {report['correct']}\n"
                f"- **Incorrect:** {report['incorrect']}\n"
                f"- **Score:** {report['score_pct']}%\n\n"
                f"## Weak Areas\n{weak_lines}\n\n"
                f"## Recommendation\n{report['recommendation']}\n"
            )
            with open(path, "w", encoding="utf-8") as f:
                f.write(md)
        except Exception:
            pass

    def start(self, topic: str, difficulty: str = "medium") -> dict:
        """Start a Socratic dialogue session and generate the first probing question."""
        import uuid
        from datetime import datetime

        clean_topic = (topic or "").strip()
        if not clean_topic:
            raise ValueError("topic must be a non-empty string")

        diff = self._normalize_difficulty(difficulty)
        session_id = uuid.uuid4().hex[:12]
        turn_id = uuid.uuid4().hex[:12]
        started_at = datetime.now().isoformat()

        prompt = (
            f"You are a Socratic tutor teaching '{clean_topic}' at '{diff}' difficulty.\n"
            "Rules:\n"
            "- NEVER give away answers or lecture directly.\n"
            "- Ask ONE concise, probing leading question that tests conceptual understanding.\n"
            "- Also write ONE subtle hint that nudges the student without revealing the answer.\n"
            'Respond ONLY with valid JSON: {"question": "...", "hint": "..."}'
        )

        raw = self._query_brain(prompt, model=self.model)
        parsed = self._parse_json(raw)

        fallback_q, fallback_h = self._fallback_question(clean_topic, diff, 1)
        if parsed and parsed.get("question"):
            question = str(parsed["question"]).strip()
            hint_text = str(parsed.get("hint") or fallback_h).strip()
        elif raw and raw != "Brain unavailable" and len(raw.strip()) > 10:
            question = raw.strip()
            hint_text = fallback_h
        else:
            question = fallback_q
            hint_text = fallback_h

        with self._get_conn() as conn:
            conn.execute(
                """
                INSERT INTO sessions (id, topic, started_at, turns, correct, incorrect, completed_at, difficulty)
                VALUES (?, ?, ?, 0, 0, 0, NULL, ?)
                """,
                (session_id, clean_topic, started_at, diff),
            )
            conn.execute(
                """
                INSERT INTO turns (id, session_id, turn_num, question, student_answer, evaluation, is_correct, hint)
                VALUES (?, ?, 1, ?, NULL, NULL, NULL, ?)
                """,
                (turn_id, session_id, question, hint_text),
            )

        return {
            "session_id": session_id,
            "topic": clean_topic,
            "question": question,
            "turn": 1,
            "hint": hint_text,
        }

    def answer(self, session_id: str, response: str) -> dict:
        """Evaluate the student's answer, update progress, and pose the next adaptive Socratic question."""
        import uuid

        with self._get_conn() as conn:
            session = conn.execute(
                "SELECT * FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
            if not session:
                raise ValueError(f"Session not found: {session_id}")
            if session["completed_at"] is not None:
                raise ValueError(f"Session already completed: {session_id}")

            current_turn = conn.execute(
                """
                SELECT * FROM turns
                WHERE session_id = ? AND student_answer IS NULL
                ORDER BY turn_num DESC LIMIT 1
                """,
                (session_id,),
            ).fetchone()
            if not current_turn:
                raise ValueError(f"No pending question found for session: {session_id}")

            history_rows = conn.execute(
                """
                SELECT turn_num, question, student_answer, is_correct
                FROM turns
                WHERE session_id = ? AND student_answer IS NOT NULL
                ORDER BY turn_num ASC
                """,
                (session_id,),
            ).fetchall()

        topic = session["topic"]
        current_diff = self._normalize_difficulty(session["difficulty"])
        turn_num = int(current_turn["turn_num"])
        question = current_turn["question"]
        student_answer = (response or "").strip()

        history_lines = []
        for row in history_rows[-4:]:
            status = "correct" if row["is_correct"] else "incorrect"
            history_lines.append(
                f"Turn {row['turn_num']} ({status}): Q: {row['question']} | A: {row['student_answer']}"
            )
        history_block = "\n".join(history_lines) if history_lines else "None yet."

        prompt = (
            f"You are a Socratic tutor on '{topic}' (current difficulty: {current_diff}).\n"
            f"Prior dialogue:\n{history_block}\n\n"
            f"Current Question (Turn {turn_num}): {question}\n"
            f"Student Answer: {student_answer}\n\n"
            "Instructions:\n"
            "- Never directly hand over the full answer if the student is wrong; guide them toward discovering it.\n"
            "- Praise specific accurate reasoning when right.\n"
            "- If is_correct is true, make next_question progressively deeper/harder.\n"
            "- If is_correct is false, make next_question easier and scaffolded with a gentle clue.\n"
            "- Provide next_hint for next_question without revealing the answer.\n"
            "Respond ONLY with valid JSON:\n"
            '{"is_correct": true, "evaluation": "...", "explanation": "...", '
            '"encouragement": "...", "next_question": "...", "next_hint": "..."}'
        )

        raw = self._query_brain(prompt, model=self.model)
        parsed = self._parse_json(raw)

        if parsed and "is_correct" in parsed:
            raw_flag = parsed.get("is_correct")
            if isinstance(raw_flag, bool):
                is_correct = raw_flag
            elif isinstance(raw_flag, (int, float)):
                is_correct = bool(raw_flag)
            else:
                is_correct = str(raw_flag).strip().lower() in ("true", "yes", "1", "correct")

            next_diff = self._adjust_difficulty(current_diff, is_correct)
            fallback_nq, fallback_nh = self._fallback_question(
                topic, next_diff, turn_num + 1, was_correct=is_correct
            )
            evaluation = str(parsed.get("evaluation") or (
                "Correct reasoning." if is_correct else "Needs further refinement."
            )).strip()
            explanation = str(parsed.get("explanation") or (
                "You identified the right principle." if is_correct else "Let's examine the underlying premise more closely."
            )).strip()
            encouragement = str(parsed.get("encouragement") or (
                "Well reasoned! Let's take it a step further." if is_correct else "You're on the right track—let's approach it from a clearer angle."
            )).strip()
            next_question = str(parsed.get("next_question") or fallback_nq).strip()
            next_hint = str(parsed.get("next_hint") or fallback_nh).strip()
        else:
            heuristic = self._heuristic_evaluate(student_answer, topic)
            is_correct = heuristic["is_correct"]
            next_diff = self._adjust_difficulty(current_diff, is_correct)
            next_question, next_hint = self._fallback_question(
                topic, next_diff, turn_num + 1, was_correct=is_correct
            )
            evaluation = heuristic["evaluation"]
            explanation = heuristic["explanation"]
            encouragement = heuristic["encouragement"]

        new_turns = int(session["turns"]) + 1
        new_correct = int(session["correct"]) + (1 if is_correct else 0)
        new_incorrect = int(session["incorrect"]) + (0 if is_correct else 1)
        pct = (new_correct / new_turns) * 100.0 if new_turns > 0 else 0.0
        score_so_far = f"{new_correct}/{new_turns} ({pct:.0f}%)"
        next_turn_num = turn_num + 1
        next_turn_id = uuid.uuid4().hex[:12]

        with self._get_conn() as conn:
            conn.execute(
                """
                UPDATE turns
                SET student_answer = ?, evaluation = ?, is_correct = ?
                WHERE id = ?
                """,
                (student_answer, evaluation, 1 if is_correct else 0, current_turn["id"]),
            )
            conn.execute(
                """
                UPDATE sessions
                SET turns = ?, correct = ?, incorrect = ?, difficulty = ?
                WHERE id = ?
                """,
                (new_turns, new_correct, new_incorrect, next_diff, session_id),
            )
            conn.execute(
                """
                INSERT INTO turns (id, session_id, turn_num, question, student_answer, evaluation, is_correct, hint)
                VALUES (?, ?, ?, ?, NULL, NULL, NULL, ?)
                """,
                (next_turn_id, session_id, next_turn_num, next_question, next_hint),
            )

        return {
            "evaluation": evaluation,
            "is_correct": is_correct,
            "explanation": explanation,
            "next_question": next_question,
            "turn": next_turn_num,
            "score_so_far": score_so_far,
            "encouragement": encouragement,
        }

    def hint(self, session_id: str) -> dict:
        """Get a non-revealing hint for the current question in the session."""
        with self._get_conn() as conn:
            session = conn.execute(
                "SELECT * FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
            if not session:
                raise ValueError(f"Session not found: {session_id}")

            turn_row = conn.execute(
                """
                SELECT * FROM turns
                WHERE session_id = ? AND student_answer IS NULL
                ORDER BY turn_num DESC LIMIT 1
                """,
                (session_id,),
            ).fetchone()
            if not turn_row:
                turn_row = conn.execute(
                    """
                    SELECT * FROM turns
                    WHERE session_id = ?
                    ORDER BY turn_num DESC LIMIT 1
                    """,
                    (session_id,),
                ).fetchone()

        if not turn_row:
            raise ValueError(f"No questions found for session: {session_id}")

        turn_num = int(turn_row["turn_num"])
        hint_text = (turn_row["hint"] or "").strip()

        if not hint_text:
            prompt = (
                f"Topic: {session['topic']}\n"
                f"Question: {turn_row['question']}\n"
                "Give a brief Socratic hint that nudges the student toward the answer WITHOUT revealing the answer. "
                'Respond ONLY with JSON: {"hint": "..."}'
            )
            raw = self._query_brain(prompt, model=self.model)
            parsed = self._parse_json(raw)
            if parsed and parsed.get("hint"):
                hint_text = str(parsed["hint"]).strip()
            elif raw and raw != "Brain unavailable" and len(raw.strip()) > 5:
                hint_text = raw.strip()
            else:
                _, hint_text = self._fallback_question(
                    session["topic"], session["difficulty"], turn_num
                )

            with self._get_conn() as conn:
                conn.execute(
                    "UPDATE turns SET hint = ? WHERE id = ?",
                    (hint_text, turn_row["id"]),
                )

        return {"hint": hint_text, "turn": turn_num}

    def end_session(self, session_id: str) -> dict:
        """End the Socratic session and generate a structured performance report card."""
        from datetime import datetime

        with self._get_conn() as conn:
            session = conn.execute(
                "SELECT * FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
            if not session:
                raise ValueError(f"Session not found: {session_id}")

            answered_rows = conn.execute(
                """
                SELECT turn_num, question, student_answer, evaluation, is_correct
                FROM turns
                WHERE session_id = ? AND student_answer IS NOT NULL
                ORDER BY turn_num ASC
                """,
                (session_id,),
            ).fetchall()

            completed_at = session["completed_at"] or datetime.now().isoformat()
            total_turns = len(answered_rows)
            correct = sum(1 for r in answered_rows if r["is_correct"])
            incorrect = total_turns - correct

            conn.execute(
                """
                UPDATE sessions
                SET turns = ?, correct = ?, incorrect = ?, completed_at = ?
                WHERE id = ?
                """,
                (total_turns, correct, incorrect, completed_at, session_id),
            )

        topic = session["topic"]
        score_pct = round((correct / total_turns) * 100.0, 1) if total_turns > 0 else 0.0

        weak_areas = []
        recommendation = ""

        if total_turns > 0:
            transcript_lines = []
            for r in answered_rows:
                tag = "CORRECT" if r["is_correct"] else "INCORRECT"
                transcript_lines.append(
                    f"Turn {r['turn_num']} [{tag}] Q: {r['question']} | A: {r['student_answer']}"
                )
            prompt = (
                f"Analyze this completed Socratic tutoring session on '{topic}'.\n"
                f"Score: {correct}/{total_turns} ({score_pct}%)\n"
                "Transcript:\n" + "\n".join(transcript_lines) + "\n\n"
                'Respond ONLY with valid JSON: {"weak_areas": ["..."], "recommendation": "..."}'
            )
            raw = self._query_brain(prompt, model=self.model)
            parsed = self._parse_json(raw)
            if parsed:
                raw_weak = parsed.get("weak_areas")
                if isinstance(raw_weak, list):
                    weak_areas = [str(item).strip() for item in raw_weak if str(item).strip()]
                if parsed.get("recommendation"):
                    recommendation = str(parsed["recommendation"]).strip()

        if not weak_areas and incorrect > 0:
            for r in answered_rows:
                if not r["is_correct"]:
                    q_preview = r["question"].strip()
                    if len(q_preview) > 90:
                        q_preview = q_preview[:87] + "..."
                    weak_areas.append(f"Turn {r['turn_num']}: {q_preview}")

        if not recommendation:
            if total_turns == 0:
                recommendation = f"Start answering a few Socratic questions on {topic} to diagnose your strengths and gaps."
            elif score_pct >= 80.0:
                recommendation = f"Strong mastery of {topic}. Try a hard-difficulty session or apply {topic} to edge-case problems."
            elif score_pct >= 50.0:
                recommendation = f"Good foundational grasp of {topic}. Review the missed concepts above and practice explaining why each rule holds."
            else:
                recommendation = f"Revisit the core definitions and first-principles examples of {topic}, then retry at easy difficulty."

        report = {
            "session_id": session_id,
            "topic": topic,
            "total_turns": total_turns,
            "correct": correct,
            "incorrect": incorrect,
            "score_pct": score_pct,
            "weak_areas": weak_areas,
            "recommendation": recommendation,
        }
        self._save_report_card(report)
        return report

    def session_history(self, limit: int = 10) -> list:
        """Return recent Socratic tutoring sessions ordered from newest to oldest."""
        safe_limit = max(1, int(limit))
        with self._get_conn() as conn:
            rows = conn.execute(
                """
                SELECT id, topic, started_at, turns, correct, incorrect, completed_at, difficulty
                FROM sessions
                ORDER BY started_at DESC, rowid DESC
                LIMIT ?
                """,
                (safe_limit,),
            ).fetchall()

        history = []
        for r in rows:
            turns = int(r["turns"] or 0)
            correct = int(r["correct"] or 0)
            incorrect = int(r["incorrect"] or 0)
            score_pct = round((correct / turns) * 100.0, 1) if turns > 0 else 0.0
            history.append(
                {
                    "id": r["id"],
                    "topic": r["topic"],
                    "started_at": r["started_at"],
                    "turns": turns,
                    "correct": correct,
                    "incorrect": incorrect,
                    "completed_at": r["completed_at"],
                    "difficulty": r["difficulty"],
                    "score_pct": score_pct,
                }
            )
        return history
