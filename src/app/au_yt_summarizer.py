#!/usr/bin/env python3
class AUTranscriptSummarizer:
    """Offline YouTube, podcast, audio, and transcript summarizer for AU."""

    def __init__(self, model: str = "au-assistant:latest", db_path: str = None, output_dir: str = None):
        """Initialize paths, directories, and SQLite persistence."""
        import os

        self.model = model
        self.db_path = os.path.expanduser(db_path or "~/.offline-ai/yt_summarizer.db")
        self.output_dir = os.path.expanduser(output_dir or "~/Documents/AU_Notes/Summaries")
        db_dir = os.path.dirname(self.db_path)
        if db_dir:
            os.makedirs(db_dir, exist_ok=True)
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
        """Return a configured sqlite3 connection."""
        import sqlite3

        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        """Create SQLite tables for summaries and flashcards if missing."""
        conn = self._get_connection()
        try:
            with conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS summaries (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        source_type TEXT NOT NULL,
                        source_ref TEXT,
                        title TEXT NOT NULL,
                        summary TEXT NOT NULL,
                        key_points TEXT NOT NULL,
                        action_items TEXT NOT NULL,
                        flashcard_concepts TEXT NOT NULL,
                        file_path TEXT NOT NULL,
                        transcript TEXT,
                        created_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS flashcards (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        topic TEXT NOT NULL,
                        question TEXT NOT NULL,
                        answer TEXT NOT NULL,
                        summary_id INTEGER,
                        created_at TEXT NOT NULL,
                        FOREIGN KEY (summary_id) REFERENCES summaries(id)
                    )
                    """
                )
        finally:
            conn.close()

    def _save_summary_record(
        self,
        source_type: str,
        source_ref: str,
        title: str,
        summary: str,
        key_points: list,
        action_items: list,
        flashcard_concepts: list,
        file_path: str,
        transcript: str,
    ) -> int:
        """Persist a summary record to SQLite and return its row ID."""
        import datetime
        import json

        now = datetime.datetime.now().isoformat(timespec="seconds")
        conn = self._get_connection()
        try:
            with conn:
                cursor = conn.execute(
                    """
                    INSERT INTO summaries (
                        source_type, source_ref, title, summary,
                        key_points, action_items, flashcard_concepts,
                        file_path, transcript, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        source_type,
                        source_ref,
                        title,
                        summary,
                        json.dumps(key_points, ensure_ascii=False),
                        json.dumps(action_items, ensure_ascii=False),
                        json.dumps(flashcard_concepts, ensure_ascii=False),
                        file_path,
                        transcript,
                        now,
                    ),
                )
                return cursor.lastrowid
        finally:
            conn.close()

    def _save_flashcard_records(self, topic: str, flashcards: list[dict], summary_id: int = None):
        """Persist extracted flashcards to SQLite."""
        import datetime

        now = datetime.datetime.now().isoformat(timespec="seconds")
        conn = self._get_connection()
        try:
            with conn:
                conn.executemany(
                    """
                    INSERT INTO flashcards (topic, question, answer, summary_id, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    [
                        (topic, card.get("question", ""), card.get("answer", ""), summary_id, now)
                        for card in flashcards
                        if card.get("question") and card.get("answer")
                    ],
                )
        finally:
            conn.close()

    def _sanitize_filename(self, text: str) -> str:
        """Convert an arbitrary title into a safe filename fragment."""
        import re

        cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", (text or "").strip())
        cleaned = re.sub(r"\s+", "_", cleaned)
        cleaned = re.sub(r"_+", "_", cleaned).strip("._")
        return (cleaned[:80] if cleaned else "Transcript")

    def _extract_video_id(self, url: str) -> str:
        """Extract a YouTube video ID from common YouTube URL formats."""
        import re
        import urllib.parse

        if not url:
            return ""
        parsed = urllib.parse.urlparse(url.strip())
        host = (parsed.netloc or "").lower()
        path = parsed.path or ""

        if "youtu.be" in host:
            vid = path.strip("/").split("/")[0]
            if re.fullmatch(r"[A-Za-z0-9_-]{6,20}", vid):
                return vid

        if "youtube.com" in host or "youtube-nocookie.com" in host:
            qs = urllib.parse.parse_qs(parsed.query)
            if "v" in qs and qs["v"]:
                return qs["v"][0]
            for prefix in ("/shorts/", "/embed/", "/live/", "/v/"):
                if path.startswith(prefix):
                    vid = path[len(prefix):].split("/")[0]
                    if vid:
                        return vid

        match = re.search(r"(?:v=|youtu\.be/|shorts/|embed/)([A-Za-z0-9_-]{6,20})", url)
        return match.group(1) if match else ""

    def _clean_subtitle_text(self, raw_sub: str) -> str:
        """Strip VTT/SRT timestamps, markup, and duplicate progressive lines."""
        import html
        import re

        if not raw_sub:
            return ""

        lines = []
        last_line = ""
        for raw_line in raw_sub.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if line.startswith(("WEBVTT", "Kind:", "Language:", "NOTE", "STYLE", "REGION")):
                continue
            if "-->" in line:
                continue
            if re.fullmatch(r"\d+", line):
                continue

            cleaned = re.sub(r"<[^>]+>", "", line)
            cleaned = html.unescape(cleaned).strip()
            cleaned = re.sub(r"\s+", " ", cleaned)
            if not cleaned or cleaned == last_line:
                continue
            lines.append(cleaned)
            last_line = cleaned

        return "\n".join(lines)

    def _fetch_youtube_title(self, url: str, video_id: str) -> str:
        """Best-effort retrieval of YouTube video title via yt-dlp or page metadata."""
        import html
        import re
        import shutil
        import subprocess
        import urllib.request

        if shutil.which("yt-dlp"):
            try:
                proc = subprocess.run(
                    ["yt-dlp", "--get-title", "--no-warnings", url],
                    capture_output=True,
                    text=True,
                    timeout=20,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    return proc.stdout.strip().splitlines()[0].strip()
            except Exception:
                pass

        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "Mozilla/5.0"},
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                body = resp.read(200000).decode("utf-8", errors="ignore")
            match = re.search(r"<title>(.*?)</title>", body, re.IGNORECASE | re.DOTALL)
            if match:
                page_title = html.unescape(match.group(1)).strip()
                page_title = re.sub(r"\s*-\s*YouTube\s*$", "", page_title).strip()
                if page_title:
                    return page_title
        except Exception:
            pass

        return f"YouTube_{video_id}" if video_id else "YouTube Video"

    def _fetch_transcript_ytdlp(self, url: str) -> str:
        """Try fetching English subtitles using yt-dlp subprocess."""
        import glob
        import os
        import shutil
        import subprocess
        import tempfile

        if not shutil.which("yt-dlp"):
            return ""

        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                proc = subprocess.run(
                    [
                        "yt-dlp",
                        "--write-auto-sub",
                        "--skip-download",
                        "--sub-lang",
                        "en",
                        "-o",
                        "temp",
                        url,
                    ],
                    cwd=tmpdir,
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                if proc.returncode != 0:
                    # Retry allowing manual subtitles if auto-subs were unavailable
                    subprocess.run(
                        [
                            "yt-dlp",
                            "--write-sub",
                            "--write-auto-sub",
                            "--skip-download",
                            "--sub-lang",
                            "en",
                            "-o",
                            "temp",
                            url,
                        ],
                        cwd=tmpdir,
                        capture_output=True,
                        text=True,
                        timeout=60,
                    )

                candidates = sorted(
                    glob.glob(os.path.join(tmpdir, "temp*"))
                )
                for path in candidates:
                    if os.path.isfile(path) and path.lower().endswith((".vtt", ".srt", ".ttml", ".txt")):
                        with open(path, "r", encoding="utf-8", errors="ignore") as f:
                            cleaned = self._clean_subtitle_text(f.read())
                        if cleaned:
                            return cleaned
        except Exception:
            return ""

        return ""

    def _fetch_transcript_api(self, video_id: str) -> str:
        """Try fetching transcript using youtube_transcript_api if installed."""
        if not video_id:
            return ""
        try:
            from youtube_transcript_api import YouTubeTranscriptApi
        except ImportError:
            return ""

        try:
            entries = None
            if hasattr(YouTubeTranscriptApi, "get_transcript"):
                entries = YouTubeTranscriptApi.get_transcript(video_id, languages=["en", "en-US", "en-GB"])
            else:
                api = YouTubeTranscriptApi()
                fetched = api.fetch(video_id, languages=["en", "en-US", "en-GB"])
                entries = list(fetched)

            parts = []
            for item in entries or []:
                if isinstance(item, dict):
                    txt = item.get("text", "")
                else:
                    txt = getattr(item, "text", "")
                txt = str(txt).strip()
                if txt:
                    parts.append(txt)
            return "\n".join(parts)
        except Exception:
            return ""

    def _prepare_transcript_for_llm(self, text: str, max_chars: int = 12000) -> str:
        """Condense overly long transcripts via chunked brain summaries so prompts fit local RAM."""
        cleaned = (text or "").strip()
        if len(cleaned) <= max_chars:
            return cleaned

        chunk_size = 7500
        chunks = [cleaned[i : i + chunk_size] for i in range(0, len(cleaned), chunk_size)]
        partial_notes = []
        for idx, chunk in enumerate(chunks, start=1):
            prompt = (
                f"Summarize section {idx} of {len(chunks)} of this transcript into concise, "
                "information-dense bullet points preserving key facts, terms, and action items.\n\n"
                f"TRANSCRIPT SECTION:\n{chunk}"
            )
            resp = self._query_brain(prompt, model=self.model)
            if resp == "Brain unavailable":
                return cleaned[:max_chars]
            partial_notes.append(f"Section {idx}:\n{resp.strip()}")

        combined = "\n\n".join(partial_notes)
        return combined[:max_chars]

    def _parse_json_response(self, raw: str, expected_type: type):
        """Extract JSON object or array from an LLM response, stripping fences if present."""
        import json
        import re

        if not raw:
            return None

        text = raw.strip()
        fence_match = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL | re.IGNORECASE)
        if fence_match:
            text = fence_match.group(1).strip()

        try:
            parsed = json.loads(text)
            if isinstance(parsed, expected_type):
                return parsed
        except Exception:
            pass

        open_ch, close_ch = ("{", "}") if expected_type is dict else ("[", "]")
        start = text.find(open_ch)
        end = text.rfind(close_ch)
        if start != -1 and end > start:
            try:
                parsed = json.loads(text[start : end + 1])
                if isinstance(parsed, expected_type):
                    return parsed
            except Exception:
                pass

        return None

    def _parse_summary_fallback(self, raw: str) -> dict:
        """Parse non-JSON summary output into summary, key_points, action_items, and flashcard_concepts."""
        import re

        sections = {
            "summary": [],
            "key_points": [],
            "action_items": [],
            "flashcard_concepts": [],
        }
        current = "summary"
        for line in (raw or "").splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            lower = re.sub(r"^[#*\-\d.\s]+", "", stripped).lower()
            if lower.startswith(("summary", "overview")):
                current = "summary"
                after = stripped.split(":", 1)[1].strip() if ":" in stripped else ""
                if after:
                    sections[current].append(after)
                continue
            if lower.startswith(("key points", "key takeaways", "takeaways", "highlights")):
                current = "key_points"
                continue
            if lower.startswith(("action items", "next steps", "actions")):
                current = "action_items"
                continue
            if lower.startswith(("flashcard", "concepts", "study concepts")):
                current = "flashcard_concepts"
                continue

            item = re.sub(r"^(?:[-*•]|\d+[.)])\s+", "", stripped)
            if item:
                sections[current].append(item)

        summary_text = " ".join(sections["summary"]).strip()
        if not summary_text:
            summary_text = (raw or "").strip()

        return {
            "summary": summary_text,
            "key_points": sections["key_points"],
            "action_items": sections["action_items"],
            "flashcard_concepts": sections["flashcard_concepts"],
        }

    def _normalize_str_list(self, value) -> list:
        """Normalize a field into a clean list of non-empty strings."""
        if isinstance(value, list):
            return [str(v).strip() for v in value if str(v).strip()]
        if isinstance(value, str) and value.strip():
            return [line.strip("-*• \t") for line in value.splitlines() if line.strip()]
        return []

    def _save_markdown_summary(
        self,
        title: str,
        summary: str,
        key_points: list,
        action_items: list,
        flashcard_concepts: list,
        source_ref: str = "",
    ) -> str:
        """Write a formatted markdown summary note to ~/Documents/AU_Notes/Summaries/."""
        import datetime
        import os

        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_title = self._sanitize_filename(title)
        filename = f"Summary_{safe_title}_{timestamp}.md"
        file_path = os.path.join(self.output_dir, filename)

        lines = [
            f"# {title}",
            "",
            f"- **Generated:** {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        ]
        if source_ref:
            lines.append(f"- **Source:** {source_ref}")
        lines.extend(["", "## Summary", "", summary or "No summary generated.", ""])

        lines.append("## Key Points")
        lines.append("")
        if key_points:
            lines.extend([f"- {pt}" for pt in key_points])
        else:
            lines.append("- None identified.")
        lines.append("")

        lines.append("## Action Items")
        lines.append("")
        if action_items:
            lines.extend([f"- [ ] {item}" for item in action_items])
        else:
            lines.append("- None identified.")
        lines.append("")

        lines.append("## Flashcard-Worthy Concepts")
        lines.append("")
        if flashcard_concepts:
            lines.extend([f"- {concept}" for concept in flashcard_concepts])
        else:
            lines.append("- None identified.")
        lines.append("")

        with open(file_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))

        return file_path

    def _summarize_with_brain(
        self,
        text: str,
        title: str = "Transcript",
        source_type: str = "transcript",
        source_ref: str = "",
    ) -> dict:
        """Core summarization pipeline shared by transcript, YouTube, and audio methods."""
        prepared = self._prepare_transcript_for_llm(text)
        prompt = (
            "Analyze the following transcript and respond ONLY with a valid JSON object "
            "using these exact keys:\n"
            '- "summary": concise, clear paragraph summarizing the content\n'
            '- "key_points": list of 4-8 concise key takeaway strings\n'
            '- "action_items": list of concrete action item strings (empty list if none)\n'
            '- "flashcard_concepts": list of important concepts/terms worth making flashcards for\n\n'
            f"Title: {title}\n\n"
            f"Transcript:\n{prepared}"
        )

        raw = self._query_brain(prompt, model=self.model)
        if raw == "Brain unavailable" or not raw.strip():
            return {
                "success": False,
                "summary": "Brain unavailable",
                "key_points": [],
                "action_items": [],
                "flashcard_concepts": [],
                "file_path": "",
            }

        parsed = self._parse_json_response(raw, dict)
        if parsed is None:
            parsed = self._parse_summary_fallback(raw)

        summary_text = str(parsed.get("summary", "")).strip() or raw.strip()
        key_points = self._normalize_str_list(parsed.get("key_points"))
        action_items = self._normalize_str_list(parsed.get("action_items"))
        flashcard_concepts = self._normalize_str_list(parsed.get("flashcard_concepts"))

        file_path = self._save_markdown_summary(
            title=title,
            summary=summary_text,
            key_points=key_points,
            action_items=action_items,
            flashcard_concepts=flashcard_concepts,
            source_ref=source_ref,
        )

        self._save_summary_record(
            source_type=source_type,
            source_ref=source_ref,
            title=title,
            summary=summary_text,
            key_points=key_points,
            action_items=action_items,
            flashcard_concepts=flashcard_concepts,
            file_path=file_path,
            transcript=text,
        )

        return {
            "success": True,
            "summary": summary_text,
            "key_points": key_points,
            "action_items": action_items,
            "flashcard_concepts": flashcard_concepts,
            "file_path": file_path,
        }

    def summarize_youtube(self, url: str) -> dict:
        """Fetch a YouTube transcript via yt-dlp or youtube-transcript-api and summarize it."""
        if not url or not isinstance(url, str) or not url.strip():
            return {
                "success": False,
                "title": "",
                "summary": "Please provide a valid YouTube URL.",
                "key_points": [],
                "file_path": "",
            }

        clean_url = url.strip()
        video_id = self._extract_video_id(clean_url)
        title = self._fetch_youtube_title(clean_url, video_id)

        transcript = self._fetch_transcript_ytdlp(clean_url)
        if not transcript:
            transcript = self._fetch_transcript_api(video_id)

        if not transcript:
            return {
                "success": False,
                "title": title,
                "summary": (
                    "Could not fetch YouTube transcript automatically (yt-dlp and "
                    "youtube-transcript-api were unavailable or no English captions exist). "
                    "Please copy the transcript from YouTube and paste it manually into "
                    "summarize_transcript(text, title)."
                ),
                "key_points": [],
                "file_path": "",
            }

        result = self._summarize_with_brain(
            transcript,
            title=title,
            source_type="youtube",
            source_ref=clean_url,
        )
        return {
            "success": result["success"],
            "title": title,
            "summary": result["summary"],
            "key_points": result["key_points"],
            "file_path": result["file_path"],
        }

    def summarize_transcript(self, text: str, title: str = "Transcript") -> dict:
        """Summarize pasted transcript text and save a Markdown note to Summaries."""
        if not text or not isinstance(text, str) or not text.strip():
            return {
                "success": False,
                "summary": "No transcript text provided.",
                "key_points": [],
                "flashcard_concepts": [],
                "file_path": "",
            }

        clean_title = (title or "Transcript").strip() or "Transcript"
        result = self._summarize_with_brain(
            text.strip(),
            title=clean_title,
            source_type="transcript",
            source_ref="manual",
        )
        return {
            "success": result["success"],
            "summary": result["summary"],
            "key_points": result["key_points"],
            "flashcard_concepts": result["flashcard_concepts"],
            "file_path": result["file_path"],
        }

    def _transcribe_with_whisper(self, audio_path: str) -> str:
        """Attempt local audio transcription via Whisper CLI or Python whisper if available."""
        import os
        import shutil
        import subprocess
        import tempfile

        for binary in ("whisper", "mlx_whisper"):
            exe = shutil.which(binary)
            if exe:
                try:
                    with tempfile.TemporaryDirectory() as tmpdir:
                        cmd = [exe, audio_path, "--output_format", "txt", "--output_dir", tmpdir]
                        if binary == "whisper":
                            cmd.extend(["--language", "en"])
                        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
                        if proc.returncode == 0:
                            base = os.path.splitext(os.path.basename(audio_path))[0]
                            txt_path = os.path.join(tmpdir, f"{base}.txt")
                            if os.path.isfile(txt_path):
                                with open(txt_path, "r", encoding="utf-8", errors="ignore") as f:
                                    content = f.read().strip()
                                if content:
                                    return content
                except Exception:
                    pass

        whisper_cpp = shutil.which("whisper-cli") or shutil.which("whisper-cpp")
        if whisper_cpp:
            try:
                proc = subprocess.run(
                    [whisper_cpp, "-f", audio_path, "--no-timestamps"],
                    capture_output=True,
                    text=True,
                    timeout=300,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    return proc.stdout.strip()
            except Exception:
                pass

        try:
            import whisper

            loaded = whisper.load_model("base")
            res = loaded.transcribe(audio_path)
            text = (res or {}).get("text", "").strip()
            if text:
                return text
        except Exception:
            pass

        return ""

    def _transcribe_with_macos(self, audio_path: str) -> str:
        """Check macOS speech/say tooling; say is TTS-only so check Shortcuts/Speech safely."""
        import os
        import shutil
        import subprocess

        # Verify macOS platform; `say` only performs text-to-speech, not audio-to-text.
        if shutil.which("say") and os.path.exists("/System/Library/Frameworks/Speech.framework"):
            # Try optional user-configured macOS Shortcut named "AU Transcribe" if present.
            if shutil.which("shortcuts"):
                try:
                    listing = subprocess.run(
                        ["shortcuts", "list"],
                        capture_output=True,
                        text=True,
                        timeout=5,
                    )
                    if listing.returncode == 0 and "AU Transcribe" in listing.stdout:
                        proc = subprocess.run(
                            ["shortcuts", "run", "AU Transcribe", "-i", audio_path],
                            capture_output=True,
                            text=True,
                            timeout=120,
                        )
                        if proc.returncode == 0 and proc.stdout.strip():
                            return proc.stdout.strip()
                except Exception:
                    pass
        return ""

    def summarize_audio(self, audio_path: str) -> dict:
        """Transcribe an audio file using Whisper or macOS tooling if available, then summarize."""
        import os

        if not audio_path or not isinstance(audio_path, str):
            return {
                "success": False,
                "transcript": "",
                "summary": "Please provide a valid audio file path.",
            }

        expanded = os.path.expanduser(audio_path.strip())
        if not os.path.isfile(expanded):
            return {
                "success": False,
                "transcript": "",
                "summary": f"Audio file not found: {expanded}",
            }

        transcript = self._transcribe_with_whisper(expanded)
        if not transcript:
            transcript = self._transcribe_with_macos(expanded)

        if not transcript:
            return {
                "success": False,
                "transcript": "",
                "summary": (
                    "Could not transcribe audio automatically (neither Whisper nor a macOS "
                    "speech-to-text transcriber was available; note that macOS `say` is "
                    "text-to-speech only). Please transcribe the audio externally and paste "
                    "the transcript into summarize_transcript(text, title)."
                ),
            }

        title = os.path.splitext(os.path.basename(expanded))[0] or "Audio"
        result = self._summarize_with_brain(
            transcript,
            title=title,
            source_type="audio",
            source_ref=expanded,
        )
        return {
            "success": result["success"],
            "transcript": transcript,
            "summary": result["summary"],
        }

    def _parse_flashcards_fallback(self, raw: str, topic: str) -> list[dict]:
        """Parse Q&A pairs from non-JSON LLM output."""
        import re

        cards = []
        current_q = None
        current_a = []

        for line in (raw or "").splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            q_match = re.match(r"^(?:[-*•\d.)\s]*)?(?:Q(?:uestion)?\s*\d*)\s*:\s*(.+)$", stripped, re.IGNORECASE)
            a_match = re.match(r"^(?:[-*•\s]*)?(?:A(?:nswer)?\s*\d*)\s*:\s*(.+)$", stripped, re.IGNORECASE)
            if q_match:
                if current_q and current_a:
                    cards.append({"question": current_q, "answer": " ".join(current_a).strip(), "topic": topic})
                current_q = q_match.group(1).strip()
                current_a = []
            elif a_match and current_q is not None:
                current_a.append(a_match.group(1).strip())
            elif current_a:
                current_a.append(stripped)

        if current_q and current_a:
            cards.append({"question": current_q, "answer": " ".join(current_a).strip(), "topic": topic})

        return cards

    def extract_flashcards(self, text: str, topic: str = "Video") -> dict:
        """Extract flashcard-worthy Q&A pairs from transcript or text using the local LLM."""
        if not text or not isinstance(text, str) or not text.strip():
            return {"success": False, "flashcards": [], "count": 0}

        clean_topic = (topic or "Video").strip() or "Video"
        prepared = self._prepare_transcript_for_llm(text)
        prompt = (
            f"Extract concise, high-value study flashcards (question and answer pairs) on the topic '{clean_topic}' "
            "from the text below. Respond ONLY with a JSON array of objects, each having keys "
            '"question" and "answer".\n\n'
            f"Text:\n{prepared}"
        )

        raw = self._query_brain(prompt, model=self.model)
        if raw == "Brain unavailable" or not raw.strip():
            return {"success": False, "flashcards": [], "count": 0}

        flashcards = []
        parsed = self._parse_json_response(raw, list)
        if parsed is None:
            parsed_obj = self._parse_json_response(raw, dict)
            if parsed_obj and isinstance(parsed_obj.get("flashcards"), list):
                parsed = parsed_obj.get("flashcards")

        if isinstance(parsed, list):
            for item in parsed:
                if isinstance(item, dict):
                    q = str(item.get("question", "")).strip()
                    a = str(item.get("answer", "")).strip()
                    if q and a:
                        flashcards.append({"question": q, "answer": a, "topic": clean_topic})

        if not flashcards:
            flashcards = self._parse_flashcards_fallback(raw, clean_topic)

        if flashcards:
            self._save_flashcard_records(clean_topic, flashcards)

        return {
            "success": bool(flashcards),
            "flashcards": flashcards,
            "count": len(flashcards),
        }
