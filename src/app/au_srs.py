#!/usr/bin/env python3
class AUSRSScheduler:
    """SM-2 Spaced Repetition Scheduler backed by SQLite."""

    def __init__(self, db_path: str = None):
        import os

        if db_path is None:
            db_path = os.path.expanduser("~/.offline-ai/srs.db")
        else:
            db_path = os.path.expanduser(db_path)
        self.db_path = db_path
        db_dir = os.path.dirname(self.db_path)
        if db_dir:
            os.makedirs(db_dir, exist_ok=True)
        self._init_db()

    def _connect(self):
        import sqlite3

        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        conn = self._connect()
        try:
            with conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS srs_cards (
                        id TEXT PRIMARY KEY,
                        front TEXT NOT NULL,
                        back TEXT NOT NULL,
                        topic TEXT DEFAULT 'General',
                        ease_factor REAL DEFAULT 2.5,
                        interval_days INT DEFAULT 1,
                        repetitions INT DEFAULT 0,
                        next_review TEXT NOT NULL,
                        last_reviewed TEXT,
                        created_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS srs_reviews (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        card_id TEXT NOT NULL,
                        quality INT NOT NULL,
                        reviewed_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_srs_next_review ON srs_cards(next_review)"
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_srs_topic ON srs_cards(topic)"
                )
        finally:
            conn.close()

    def _query_brain(self, prompt, model="au-assistant:latest"):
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
        except:
            return "Brain unavailable"

    def add_card(self, front: str, back: str, topic: str = "General") -> dict:
        """Add a flashcard to the SRS deck."""
        import uuid
        from datetime import date, datetime

        clean_front = (front or "").strip()
        clean_back = (back or "").strip()
        if not clean_front or not clean_back:
            raise ValueError("Card front and back must be non-empty strings.")
        clean_topic = (topic or "General").strip() or "General"

        card_id = str(uuid.uuid4())
        today_str = date.today().isoformat()
        now_str = datetime.now().isoformat(timespec="seconds")

        conn = self._connect()
        try:
            with conn:
                conn.execute(
                    """
                    INSERT INTO srs_cards (
                        id, front, back, topic, ease_factor, interval_days,
                        repetitions, next_review, last_reviewed, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        card_id,
                        clean_front,
                        clean_back,
                        clean_topic,
                        2.5,
                        1,
                        0,
                        today_str,
                        None,
                        now_str,
                    ),
                )
        finally:
            conn.close()

        return {"card_id": card_id, "front": clean_front, "topic": clean_topic}

    def _parse_tsv(self, content: str) -> list:
        cards = []
        for raw_line in content.splitlines():
            line = raw_line.strip("\r\n")
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            parts = line.split("\t", 1)
            if len(parts) < 2:
                continue
            front = parts[0].strip()
            back = parts[1].strip()
            if (
                not cards
                and front.lower() in ("front", "question")
                and back.lower() in ("back", "answer")
            ):
                continue
            if front and back:
                cards.append((front, back))
        return cards

    def _parse_markdown(self, content: str) -> tuple:
        import re

        topic = None
        cards = []
        q_pattern = re.compile(
            r"^(?:[-*+]\s+|\d+\.\s+)?(?:\*\*|__)?(?:Q\d*|Question)(?:\*\*|__)?\s*:\s*(?:\*\*|__)?(.*)$",
            re.IGNORECASE,
        )
        a_pattern = re.compile(
            r"^(?:[-*+]\s+|\d+\.\s+)?(?:\*\*|__)?(?:A\d*|Answer)(?:\*\*|__)?\s*:\s*(?:\*\*|__)?(.*)$",
            re.IGNORECASE,
        )
        heading_pattern = re.compile(r"^#\s+(.+)$")

        current_q = []
        current_a = []
        mode = None

        def flush_card():
            nonlocal current_q, current_a, mode
            q_text = "\n".join(current_q).strip()
            a_text = "\n".join(current_a).strip()
            if q_text and a_text:
                cards.append((q_text, a_text))
            current_q = []
            current_a = []
            mode = None

        for raw_line in content.splitlines():
            stripped = raw_line.strip()

            if topic is None:
                h_match = heading_pattern.match(stripped)
                if h_match:
                    topic = h_match.group(1).strip()
                    continue

            if stripped in ("---", "***", "___") or stripped.startswith("#"):
                if mode == "a":
                    flush_card()
                elif mode == "q":
                    current_q = []
                    mode = None
                continue

            q_match = q_pattern.match(stripped)
            if q_match:
                if mode == "a":
                    flush_card()
                elif mode == "q":
                    current_q = []
                mode = "q"
                text = q_match.group(1).strip()
                if text:
                    current_q.append(text)
                continue

            a_match = a_pattern.match(stripped)
            if a_match and mode in ("q", "a"):
                mode = "a"
                text = a_match.group(1).strip()
                if text:
                    current_a.append(text)
                continue

            if mode == "q":
                if stripped or current_q:
                    current_q.append(stripped)
            elif mode == "a":
                if stripped or current_a:
                    current_a.append(stripped)

        if mode == "a":
            flush_card()

        return topic, cards

    def import_flashcards(self, flashcard_path: str) -> dict:
        """Import flashcards from a TSV or Markdown Q:/A: file."""
        import os
        import re
        import uuid
        from datetime import date, datetime

        resolved_path = os.path.expanduser(flashcard_path)
        if not os.path.isfile(resolved_path):
            raise FileNotFoundError(f"Flashcard file not found: {flashcard_path}")

        with open(resolved_path, "r", encoding="utf-8") as fh:
            content = fh.read()

        stem = os.path.splitext(os.path.basename(resolved_path))[0]
        default_topic = stem.replace("_", " ").replace("-", " ").strip() or "General"
        ext = os.path.splitext(resolved_path)[1].lower()

        detected_topic = None
        if ext in (".md", ".markdown"):
            detected_topic, cards = self._parse_markdown(content)
            if not cards:
                cards = self._parse_tsv(content)
        elif ext == ".tsv":
            cards = self._parse_tsv(content)
        else:
            has_qa = re.search(
                r"(?im)^(?:[-*+]\s+|\d+\.\s+)?(?:\*\*|__)?(?:Q\d*|Question)(?:\*\*|__)?\s*:",
                content,
            )
            if has_qa:
                detected_topic, cards = self._parse_markdown(content)
            else:
                cards = self._parse_tsv(content)

        topic = detected_topic or default_topic

        if cards:
            today_str = date.today().isoformat()
            now_str = datetime.now().isoformat(timespec="seconds")
            rows = [
                (
                    str(uuid.uuid4()),
                    front,
                    back,
                    topic,
                    2.5,
                    1,
                    0,
                    today_str,
                    None,
                    now_str,
                )
                for front, back in cards
            ]
            conn = self._connect()
            try:
                with conn:
                    conn.executemany(
                        """
                        INSERT INTO srs_cards (
                            id, front, back, topic, ease_factor, interval_days,
                            repetitions, next_review, last_reviewed, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        rows,
                    )
            finally:
                conn.close()

        return {"imported": len(cards), "topic": topic}

    def review_today(self) -> list[dict]:
        """Return all cards due for review today (next_review <= now)."""
        from datetime import datetime

        now_str = datetime.now().isoformat(timespec="seconds")
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT id, front, back, topic, interval_days, ease_factor
                FROM srs_cards
                WHERE next_review <= ?
                ORDER BY next_review ASC, ease_factor ASC, created_at ASC
                """,
                (now_str,),
            ).fetchall()
        finally:
            conn.close()

        return [
            {
                "card_id": row["id"],
                "front": row["front"],
                "back": row["back"],
                "topic": row["topic"],
                "interval_days": int(row["interval_days"]),
                "ease_factor": round(float(row["ease_factor"]), 4),
            }
            for row in rows
        ]

    def grade_card(self, card_id: str, quality: int) -> dict:
        """Apply the SM-2 algorithm to grade a card (quality 0-5)."""
        from datetime import date, datetime, timedelta

        if isinstance(quality, bool) or not isinstance(quality, int) or not (0 <= quality <= 5):
            raise ValueError("quality must be an integer between 0 and 5.")

        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT ease_factor, interval_days, repetitions FROM srs_cards WHERE id = ?",
                (card_id,),
            ).fetchone()
            if row is None:
                raise ValueError(f"Card not found: {card_id}")

            ease_factor = float(row["ease_factor"])
            interval_days = int(row["interval_days"])
            repetitions = int(row["repetitions"])

            if quality < 3:
                new_interval = 1
                new_repetitions = 0
                new_ease_factor = ease_factor
            else:
                if repetitions == 0:
                    new_interval = 1
                elif repetitions == 1:
                    new_interval = 6
                else:
                    new_interval = max(1, round(interval_days * ease_factor))
                q_diff = 5 - quality
                new_ease_factor = max(
                    1.3,
                    ease_factor + (0.1 - q_diff * (0.08 + q_diff * 0.02)),
                )
                new_repetitions = repetitions + 1

            new_ease_factor = round(new_ease_factor, 4)
            next_review = (date.today() + timedelta(days=new_interval)).isoformat()
            now_str = datetime.now().isoformat(timespec="seconds")

            with conn:
                conn.execute(
                    """
                    UPDATE srs_cards
                    SET ease_factor = ?, interval_days = ?, repetitions = ?,
                        next_review = ?, last_reviewed = ?
                    WHERE id = ?
                    """,
                    (
                        new_ease_factor,
                        new_interval,
                        new_repetitions,
                        next_review,
                        now_str,
                        card_id,
                    ),
                )
                conn.execute(
                    "INSERT INTO srs_reviews (card_id, quality, reviewed_at) VALUES (?, ?, ?)",
                    (card_id, quality, now_str),
                )
        finally:
            conn.close()

        return {
            "card_id": card_id,
            "new_interval_days": new_interval,
            "new_ease_factor": new_ease_factor,
            "next_review": next_review,
        }

    def _calculate_streak(self, conn) -> int:
        from datetime import date, timedelta

        review_dates = set()
        for row in conn.execute("SELECT DISTINCT substr(reviewed_at, 1, 10) AS d FROM srs_reviews"):
            if row["d"]:
                review_dates.add(row["d"])
        for row in conn.execute(
            "SELECT DISTINCT substr(last_reviewed, 1, 10) AS d FROM srs_cards WHERE last_reviewed IS NOT NULL"
        ):
            if row["d"]:
                review_dates.add(row["d"])

        if not review_dates:
            return 0

        today = date.today()
        cursor = today if today.isoformat() in review_dates else today - timedelta(days=1)
        if cursor.isoformat() not in review_dates:
            return 0

        streak = 0
        while cursor.isoformat() in review_dates:
            streak += 1
            cursor -= timedelta(days=1)
        return streak

    def stats(self) -> dict:
        """Return deck statistics including counts, topics, average ease, and review streak."""
        from datetime import datetime

        now_str = datetime.now().isoformat(timespec="seconds")
        conn = self._connect()
        try:
            summary = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_cards,
                    SUM(CASE WHEN next_review <= ? THEN 1 ELSE 0 END) AS due_today,
                    SUM(CASE WHEN interval_days >= 21 THEN 1 ELSE 0 END) AS mastered,
                    AVG(ease_factor) AS avg_ease
                FROM srs_cards
                """,
                (now_str,),
            ).fetchone()

            total_cards = int(summary["total_cards"] or 0)
            due_today = int(summary["due_today"] or 0)
            mastered = int(summary["mastered"] or 0)
            learning = total_cards - mastered
            avg_ease = round(float(summary["avg_ease"]), 2) if total_cards > 0 else 0.0

            topic_rows = conn.execute(
                "SELECT topic, COUNT(*) AS cnt FROM srs_cards GROUP BY topic ORDER BY topic ASC"
            ).fetchall()
            topics = {row["topic"]: int(row["cnt"]) for row in topic_rows}

            review_streak = self._calculate_streak(conn)
        finally:
            conn.close()

        return {
            "total_cards": total_cards,
            "due_today": due_today,
            "mastered": mastered,
            "learning": learning,
            "topics": topics,
            "avg_ease": avg_ease,
            "review_streak": review_streak,
        }

    def due_count(self) -> int:
        """Return the number of cards due for review today."""
        from datetime import datetime

        now_str = datetime.now().isoformat(timespec="seconds")
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT COUNT(*) FROM srs_cards WHERE next_review <= ?",
                (now_str,),
            ).fetchone()
        finally:
            conn.close()
        return int(row[0])
