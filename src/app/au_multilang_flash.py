#!/usr/bin/env python3
class AUMultiLangFlashcards:
    """Offline multi-language flashcard generator with macOS pronunciation and bilingual quizzes."""

    _LANGUAGES = (
        {"code": "en", "name": "English", "voice": "Samantha"},
        {"code": "es", "name": "Spanish", "voice": "Monica"},
        {"code": "fr", "name": "French", "voice": "Thomas"},
        {"code": "de", "name": "German", "voice": "Anna"},
        {"code": "hi", "name": "Hindi", "voice": "Lekha"},
        {"code": "ja", "name": "Japanese", "voice": "Kyoko"},
        {"code": "zh", "name": "Chinese", "voice": "Ting-Ting"},
        {"code": "it", "name": "Italian", "voice": "Alice"},
        {"code": "pt", "name": "Portuguese", "voice": "Luciana"},
        {"code": "ko", "name": "Korean", "voice": "Yuna"},
    )

    _VOICE_MAP = {
        "en": "Samantha",
        "es": "Monica",
        "fr": "Thomas",
        "de": "Anna",
        "hi": "Lekha",
        "ja": "Kyoko",
        "zh": "Ting-Ting",
        "it": "Alice",
        "pt": "Luciana",
        "ko": "Yuna",
    }

    _LANGUAGE_ALIASES = {
        "en": "en",
        "english": "en",
        "es": "es",
        "spanish": "es",
        "espanol": "es",
        "español": "es",
        "fr": "fr",
        "french": "fr",
        "francais": "fr",
        "français": "fr",
        "de": "de",
        "german": "de",
        "deutsch": "de",
        "hi": "hi",
        "hindi": "hi",
        "ja": "ja",
        "jp": "ja",
        "japanese": "ja",
        "zh": "zh",
        "cn": "zh",
        "chinese": "zh",
        "mandarin": "zh",
        "it": "it",
        "italian": "it",
        "italiano": "it",
        "pt": "pt",
        "portuguese": "pt",
        "portugues": "pt",
        "português": "pt",
        "ko": "ko",
        "kr": "ko",
        "korean": "ko",
    }

    def __init__(self, db_path: str = None, output_dir: str = None, model: str = "au-assistant:latest"):
        """Initialize paths, model configuration, and SQLite persistence."""
        import os

        self.model = model
        self.db_path = os.path.expanduser(db_path) if db_path else os.path.expanduser("~/.offline-ai/au_multilang_flash.db")
        self.output_dir = os.path.expanduser(output_dir) if output_dir else os.path.expanduser("~/Documents/AU_Notes/Flashcards")

        db_parent = os.path.dirname(self.db_path)
        if db_parent:
            os.makedirs(db_parent, exist_ok=True)
        os.makedirs(self.output_dir, exist_ok=True)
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

    def _get_connection(self):
        import sqlite3

        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _init_db(self):
        conn = self._get_connection()
        try:
            with conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS flashcard_decks (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        topic TEXT NOT NULL,
                        source_lang TEXT NOT NULL,
                        target_lang TEXT NOT NULL,
                        card_count INTEGER NOT NULL,
                        md_path TEXT NOT NULL,
                        tsv_path TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS flashcards (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        deck_id INTEGER NOT NULL,
                        source_term TEXT NOT NULL,
                        translation TEXT NOT NULL,
                        pronunciation TEXT NOT NULL,
                        source_example TEXT NOT NULL,
                        target_example TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        FOREIGN KEY (deck_id) REFERENCES flashcard_decks(id) ON DELETE CASCADE
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS bilingual_quizzes (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        topic TEXT NOT NULL,
                        source_lang TEXT NOT NULL,
                        target_lang TEXT NOT NULL,
                        question_count INTEGER NOT NULL,
                        questions_json TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS pronunciation_logs (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        text TEXT NOT NULL,
                        language TEXT NOT NULL,
                        voice TEXT NOT NULL,
                        success INTEGER NOT NULL,
                        created_at TEXT NOT NULL
                    )
                    """
                )
        finally:
            conn.close()

    def _normalize_language(self, language: str) -> str:
        if not language or not isinstance(language, str):
            return "en"
        cleaned = language.strip().lower()
        if cleaned in self._LANGUAGE_ALIASES:
            return self._LANGUAGE_ALIASES[cleaned]
        base = cleaned.replace("_", "-").split("-")[0]
        if base in self._LANGUAGE_ALIASES:
            return self._LANGUAGE_ALIASES[base]
        return cleaned

    def _slugify(self, text: str) -> str:
        import re

        slug = re.sub(r"[^a-zA-Z0-9]+", "_", text.strip().lower()).strip("_")
        return slug[:48] if slug else "general"

    def _extract_json_payload(self, raw_text: str):
        import json
        import re

        if not raw_text or raw_text.strip() == "Brain unavailable":
            return None

        cleaned = raw_text.strip()
        fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, re.IGNORECASE)
        if fence_match:
            cleaned = fence_match.group(1).strip()

        for candidate in (cleaned, raw_text.strip()):
            try:
                return json.loads(candidate)
            except Exception:
                pass

        for open_ch, close_ch in (("[", "]"), ("{", "}")):
            start = cleaned.find(open_ch)
            end = cleaned.rfind(close_ch)
            if start != -1 and end > start:
                snippet = cleaned[start : end + 1]
                try:
                    return json.loads(snippet)
                except Exception:
                    pass
        return None

    def _normalize_card(self, item: dict) -> dict:
        if not isinstance(item, dict):
            return {}

        lower_map = {str(k).strip().lower(): v for k, v in item.items()}

        def pick(*keys):
            for key in keys:
                val = lower_map.get(key)
                if val is not None and str(val).strip():
                    return str(val).strip()
            return ""

        source_term = pick("source_term", "source", "term", "front", "word", "phrase", "original")
        translation = pick("translation", "target_term", "target", "back", "meaning", "translated")
        pronunciation = pick("pronunciation", "pronunciation_guide", "phonetic", "ipa", "reading")
        source_example = pick("source_example", "example_source", "source_sentence", "example", "sentence")
        target_example = pick("target_example", "example_target", "target_sentence", "translated_example", "example_translation")

        if not source_term or not translation:
            return {}

        return {
            "source_term": source_term,
            "translation": translation,
            "pronunciation": pronunciation or "N/A",
            "source_example": source_example or source_term,
            "target_example": target_example or translation,
        }

    def _parse_flashcards_response(self, raw_text: str, count: int) -> list[dict]:
        import re

        if not raw_text or raw_text.strip() == "Brain unavailable":
            return []

        cards = []
        payload = self._extract_json_payload(raw_text)
        items = None
        if isinstance(payload, list):
            items = payload
        elif isinstance(payload, dict):
            for key in ("flashcards", "cards", "items", "vocabulary", "data"):
                if isinstance(payload.get(key), list):
                    items = payload[key]
                    break

        if items:
            for item in items:
                normalized = self._normalize_card(item)
                if normalized:
                    cards.append(normalized)
                    if len(cards) >= count:
                        return cards

        for line in raw_text.splitlines():
            stripped = re.sub(r"^\s*\d+[\.\)]\s*", "", line.strip())
            if not stripped or "|" not in stripped:
                continue
            parts = [p.strip() for p in stripped.split("|")]
            if len(parts) >= 2 and parts[0] and parts[1]:
                cards.append(
                    {
                        "source_term": parts[0],
                        "translation": parts[1],
                        "pronunciation": parts[2] if len(parts) > 2 and parts[2] else "N/A",
                        "source_example": parts[3] if len(parts) > 3 and parts[3] else parts[0],
                        "target_example": parts[4] if len(parts) > 4 and parts[4] else parts[1],
                    }
                )
                if len(cards) >= count:
                    break

        return cards

    def _sanitize_tsv_cell(self, value: str) -> str:
        return " ".join(str(value).replace("\t", " ").splitlines()).strip()

    def _write_flashcard_files(
        self,
        topic: str,
        source_lang: str,
        target_lang: str,
        cards: list[dict],
        timestamp_str: str,
    ) -> tuple:
        import csv
        import os

        os.makedirs(self.output_dir, exist_ok=True)
        base_name = f"flashcards_{self._slugify(topic)}_{self._slugify(source_lang)}_to_{self._slugify(target_lang)}_{timestamp_str}"
        md_path = os.path.join(self.output_dir, f"{base_name}.md")
        tsv_path = os.path.join(self.output_dir, f"{base_name}.tsv")

        with open(tsv_path, "w", encoding="utf-8", newline="") as tsv_file:
            writer = csv.writer(tsv_file, delimiter="\t", lineterminator="\n")
            writer.writerow(["Source Term", "Translation", "Pronunciation", "Source Example", "Target Example"])
            for card in cards:
                writer.writerow(
                    [
                        self._sanitize_tsv_cell(card["source_term"]),
                        self._sanitize_tsv_cell(card["translation"]),
                        self._sanitize_tsv_cell(card["pronunciation"]),
                        self._sanitize_tsv_cell(card["source_example"]),
                        self._sanitize_tsv_cell(card["target_example"]),
                    ]
                )

        lines = [
            f"# Flashcards: {topic}",
            "",
            f"- **Source Language:** {source_lang}",
            f"- **Target Language:** {target_lang}",
            f"- **Card Count:** {len(cards)}",
            f"- **Generated:** {timestamp_str}",
            "",
            "| # | Source Term | Translation | Pronunciation |",
            "|---|---|---|---|",
        ]
        for idx, card in enumerate(cards, start=1):
            src = card["source_term"].replace("|", "\\|")
            tgt = card["translation"].replace("|", "\\|")
            pron = card["pronunciation"].replace("|", "\\|")
            lines.append(f"| {idx} | {src} | {tgt} | {pron} |")

        lines.append("")
        lines.append("## Detailed Cards")
        lines.append("")
        for idx, card in enumerate(cards, start=1):
            lines.extend(
                [
                    f"### {idx}. {card['source_term']} -> {card['translation']}",
                    f"- **Pronunciation:** {card['pronunciation']}",
                    f"- **{source_lang} Example:** {card['source_example']}",
                    f"- **{target_lang} Example:** {card['target_example']}",
                    "",
                ]
            )

        with open(md_path, "w", encoding="utf-8") as md_file:
            md_file.write("\n".join(lines))

        return md_path, tsv_path

    def generate(self, topic: str, source_lang: str = "English", target_lang: str = "Spanish", count: int = 15) -> dict:
        """Generate bilingual flashcards via the local LLM, export TSV/Markdown, and persist to SQLite."""
        import datetime

        if not topic or not str(topic).strip():
            return {"success": False, "flashcards": [], "file_path": "", "tsv_path": "", "count": 0}

        clean_topic = str(topic).strip()
        clean_source = str(source_lang).strip() or "English"
        clean_target = str(target_lang).strip() or "Spanish"
        target_count = max(1, int(count))

        prompt = (
            f"Create exactly {target_count} bilingual vocabulary flashcards for the topic '{clean_topic}' "
            f"from {clean_source} to {clean_target}.\n"
            "Return ONLY a valid JSON array of objects, with no extra commentary. Each object must have these keys:\n"
            '- "source_term": term or phrase in ' + clean_source + "\n"
            '- "translation": translation in ' + clean_target + "\n"
            '- "pronunciation": clear phonetic pronunciation guide for the ' + clean_target + " translation\n"
            '- "source_example": natural example sentence in ' + clean_source + "\n"
            '- "target_example": matching example sentence in ' + clean_target + "\n"
        )

        raw_response = self._query_brain(prompt, model=self.model)
        cards = self._parse_flashcards_response(raw_response, target_count)
        if not cards:
            return {"success": False, "flashcards": [], "file_path": "", "tsv_path": "", "count": 0}

        now = datetime.datetime.now(datetime.timezone.utc)
        timestamp_slug = now.strftime("%Y%m%d_%H%M%S_%f")
        created_at = now.isoformat()

        md_path, tsv_path = self._write_flashcard_files(
            clean_topic, clean_source, clean_target, cards, timestamp_slug
        )

        conn = self._get_connection()
        try:
            with conn:
                cursor = conn.execute(
                    """
                    INSERT INTO flashcard_decks (topic, source_lang, target_lang, card_count, md_path, tsv_path, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (clean_topic, clean_source, clean_target, len(cards), md_path, tsv_path, created_at),
                )
                deck_id = cursor.lastrowid
                conn.executemany(
                    """
                    INSERT INTO flashcards (deck_id, source_term, translation, pronunciation, source_example, target_example, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            deck_id,
                            c["source_term"],
                            c["translation"],
                            c["pronunciation"],
                            c["source_example"],
                            c["target_example"],
                            created_at,
                        )
                        for c in cards
                    ],
                )
        finally:
            conn.close()

        return {
            "success": True,
            "flashcards": cards,
            "file_path": md_path,
            "tsv_path": tsv_path,
            "count": len(cards),
        }

    def pronounce(self, text: str, language: str = "en") -> dict:
        """Speak the supplied text aloud using macOS `say` with the language-appropriate voice."""
        import datetime
        import shutil
        import subprocess

        lang_code = self._normalize_language(language)
        voice = self._VOICE_MAP.get(lang_code, "Samantha")
        clean_text = str(text).strip() if text is not None else ""

        if not clean_text:
            return {"success": False, "text": "", "language": lang_code, "voice": voice}

        success = False
        say_bin = shutil.which("say")
        if say_bin:
            try:
                result = subprocess.run(
                    [say_bin, "-v", voice, "--", clean_text],
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                success = result.returncode == 0
            except Exception:
                success = False

        conn = self._get_connection()
        try:
            with conn:
                conn.execute(
                    """
                    INSERT INTO pronunciation_logs (text, language, voice, success, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        clean_text,
                        lang_code,
                        voice,
                        1 if success else 0,
                        datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    ),
                )
        finally:
            conn.close()

        return {"success": success, "text": clean_text, "language": lang_code, "voice": voice}

    def _build_fallback_quiz_from_db(self, topic: str, source_lang: str, target_lang: str, limit: int = 10) -> list[dict]:
        conn = self._get_connection()
        try:
            rows = conn.execute(
                """
                SELECT f.source_term, f.translation, f.pronunciation, f.source_example, f.target_example
                FROM flashcards f
                JOIN flashcard_decks d ON d.id = f.deck_id
                WHERE LOWER(d.topic) LIKE ?
                  AND LOWER(d.source_lang) = LOWER(?)
                  AND LOWER(d.target_lang) = LOWER(?)
                ORDER BY f.id DESC
                LIMIT ?
                """,
                (f"%{topic.lower()}%", source_lang, target_lang, limit),
            ).fetchall()
        finally:
            conn.close()

        if not rows:
            return []

        all_translations = [r["translation"] for r in rows]
        questions = []
        for idx, row in enumerate(rows, start=1):
            distractors = [t for t in all_translations if t != row["translation"]][:3]
            options = [row["translation"]] + distractors
            questions.append(
                {
                    "id": idx,
                    "direction": f"{source_lang} -> {target_lang}",
                    "prompt": f"Translate '{row['source_term']}' from {source_lang} to {target_lang}.",
                    "source_text": row["source_term"],
                    "expected_answer": row["translation"],
                    "options": options,
                    "pronunciation": row["pronunciation"],
                }
            )
        return questions

    def _parse_quiz_response(self, raw_text: str, source_lang: str, target_lang: str) -> list[dict]:
        if not raw_text or raw_text.strip() == "Brain unavailable":
            return []

        payload = self._extract_json_payload(raw_text)
        items = None
        if isinstance(payload, list):
            items = payload
        elif isinstance(payload, dict):
            for key in ("questions", "quiz", "items", "data"):
                if isinstance(payload.get(key), list):
                    items = payload[key]
                    break

        if not items:
            return []

        questions = []
        for idx, item in enumerate(items, start=1):
            if not isinstance(item, dict):
                continue
            lower_map = {str(k).strip().lower(): v for k, v in item.items()}
            source_text = str(
                lower_map.get("source_text")
                or lower_map.get("source_term")
                or lower_map.get("term")
                or lower_map.get("question")
                or lower_map.get("prompt")
                or ""
            ).strip()
            expected = str(
                lower_map.get("expected_answer")
                or lower_map.get("answer")
                or lower_map.get("translation")
                or lower_map.get("correct_answer")
                or ""
            ).strip()
            prompt_text = str(lower_map.get("prompt") or lower_map.get("question") or "").strip()
            if not prompt_text and source_text:
                prompt_text = f"Translate '{source_text}' from {source_lang} to {target_lang}."
            if not prompt_text or not expected:
                continue

            raw_options = lower_map.get("options") or lower_map.get("choices") or []
            options = [str(opt).strip() for opt in raw_options if str(opt).strip()] if isinstance(raw_options, list) else []
            direction = str(lower_map.get("direction") or f"{source_lang} -> {target_lang}").strip()
            pronunciation = str(lower_map.get("pronunciation") or "N/A").strip()

            questions.append(
                {
                    "id": idx,
                    "direction": direction,
                    "prompt": prompt_text,
                    "source_text": source_text or prompt_text,
                    "expected_answer": expected,
                    "options": options,
                    "pronunciation": pronunciation,
                }
            )
        return questions

    def quiz_bilingual(self, topic: str, source_lang: str = "English", target_lang: str = "Spanish") -> dict:
        """Generate a bilingual translation quiz for a topic and persist it to SQLite."""
        import datetime
        import json

        if not topic or not str(topic).strip():
            return {"questions": [], "count": 0}

        clean_topic = str(topic).strip()
        clean_source = str(source_lang).strip() or "English"
        clean_target = str(target_lang).strip() or "Spanish"

        prompt = (
            f"Create a 10-question bilingual translation quiz on '{clean_topic}' "
            f"between {clean_source} and {clean_target}.\n"
            "Return ONLY a valid JSON array of objects, with no extra text. Each object must have:\n"
            '- "direction": e.g. "' + f"{clean_source} -> {clean_target}" + '" or "' + f"{clean_target} -> {clean_source}" + '"\n'
            '- "prompt": the translation question\n'
            '- "source_text": the phrase to translate\n'
            '- "expected_answer": the correct translation\n'
            '- "options": list of 4 multiple-choice options including the expected answer\n'
            '- "pronunciation": phonetic pronunciation guide for the target phrase\n'
        )

        raw_response = self._query_brain(prompt, model=self.model)
        questions = self._parse_quiz_response(raw_response, clean_source, clean_target)
        if not questions:
            questions = self._build_fallback_quiz_from_db(clean_topic, clean_source, clean_target)

        if questions:
            conn = self._get_connection()
            try:
                with conn:
                    conn.execute(
                        """
                        INSERT INTO bilingual_quizzes (topic, source_lang, target_lang, question_count, questions_json, created_at)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            clean_topic,
                            clean_source,
                            clean_target,
                            len(questions),
                            json.dumps(questions, ensure_ascii=False),
                            datetime.datetime.now(datetime.timezone.utc).isoformat(),
                        ),
                    )
            finally:
                conn.close()

        return {"questions": questions, "count": len(questions)}

    def supported_languages(self) -> list:
        """Return the list of supported language codes, names, and macOS voices."""
        return [dict(entry) for entry in self._LANGUAGES]
