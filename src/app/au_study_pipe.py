"""
title: Study
author: AU Offline AI
version: 7.5.0
description: Dedicated AU Study Model — auto-analyzes any uploaded files, discovers all topics, and builds Study Guides, Practice Exams, Flashcards + SRS, Mind Maps, Concept Cards, Audio Lessons & Socratic Coaching inside AU.
"""

import os
import sys
import json
import sqlite3
import urllib.parse
from typing import Any, Dict, List, Optional

AU_APP_DIR = "/Users/aditya/Downloads/offline ai/src/app"
if AU_APP_DIR not in sys.path:
    sys.path.insert(0, AU_APP_DIR)

STUDIO_BASE = "http://127.0.0.1:8765"


class Pipe:
    """Open WebUI Pipe exposing AU's all-in-one file-first Study Model."""

    class Valves:
        pass

    def __init__(self):
        self.type = "pipe"
        self.id = "study"
        self.name = "Study"

    async def _emit(self, emitter, description: str, done: bool = False):
        if emitter:
            try:
                await emitter({
                    "type": "status",
                    "data": {"description": description, "done": done},
                })
            except Exception:
                pass

    def _collect_chat_files(self, chat_id: Optional[str], current_files: Optional[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
        seen = set()
        merged: List[Dict[str, Any]] = []
        for f in (current_files or []):
            fid = f.get("id") or (f.get("file") or {}).get("id")
            key = fid or f.get("name") or id(f)
            if key not in seen:
                seen.add(key)
                merged.append(f)

        if chat_id:
            owui_db = "/Users/aditya/.local/share/uv/tools/open-webui/lib/python3.11/site-packages/open_webui/data/webui.db"
            if os.path.exists(owui_db):
                try:
                    conn = sqlite3.connect(owui_db, timeout=3.0)
                    rows = conn.execute("SELECT file_id FROM chat_file WHERE chat_id = ?", (chat_id,)).fetchall()
                    conn.close()
                    for (fid,) in rows:
                        if fid and fid not in seen:
                            seen.add(fid)
                            merged.append({"id": fid})
                except Exception:
                    pass
        return merged

    def _detect_intent(self, prompt_lower: str) -> str:
        if any(k in prompt_lower for k in ("everything", "all materials", "full pack", "complete pack", "study pack", "all of them")):
            return "all_pack"
        if any(k in prompt_lower for k in ("mind map", "mindmap", "concept map", "diagram tree")):
            return "mindmap"
        if any(k in prompt_lower for k in ("concept card", "visual card", "infographic")):
            return "concept_card"
        if any(k in prompt_lower for k in ("audio lesson", "audio lecture", "podcast", "listen", "voice lesson")):
            return "audio_lesson"
        if any(k in prompt_lower for k in ("flashcard", "flash card", "anki", "srs", "spaced repetition")):
            return "flashcards"
        if any(k in prompt_lower for k in ("mock exam", "timed exam", "simulate exam", "exam simulator")):
            return "exam"
        if any(k in prompt_lower for k in ("quiz me", "practice quiz", "practice exam", "test me", "mcq", "questions on")):
            return "quiz"
        if any(k in prompt_lower for k in ("study guide", "cheat sheet", "revision notes", "notes on")):
            return "study_guide"
        if any(k in prompt_lower for k in ("feynman", "eli5", "explain simply")):
            return "feynman"
        if any(k in prompt_lower for k in ("socratic", "coach me", "ask me questions")):
            return "socratic"
        if any(k in prompt_lower for k in ("daily plan", "study schedule", "study plan")):
            return "daily_plan"
        if any(k in prompt_lower for k in ("bilingual", "translate flashcards")):
            return "bilingual"
        if any(k in prompt_lower for k in ("dashboard", "my progress", "analytics")):
            return "dashboard"
        return "chat"

    def _viewer_link(self, file_path: str, label: str = "Open inside AU Study Studio") -> str:
        encoded = urllib.parse.quote(file_path, safe="")
        return f"[{label}]({STUDIO_BASE}/viewer?path={encoded})"

    async def pipe(
        self,
        body: dict,
        __user__: dict = None,
        __files__: list = None,
        __event_emitter__=None,
        __chat_id__: str = None,
        __metadata__: dict = None,
    ):
        from au_study_engine import AUStudyEngine

        messages = body.get("messages", []) or []
        user_msg = ""
        for m in reversed(messages):
            if m.get("role") == "user":
                content = m.get("content", "")
                if isinstance(content, list):
                    user_msg = " ".join(p.get("text", "") for p in content if isinstance(p, dict) and p.get("type") == "text").strip()
                else:
                    user_msg = str(content).strip()
                break

        engine = AUStudyEngine()
        all_files = self._collect_chat_files(__chat_id__, __files__)
        intent = self._detect_intent(user_msg.lower())

        # Special direct dashboard shortcut
        if intent == "dashboard":
            await self._emit(__event_emitter__, "📊 Building Study Progress Dashboard...")
            from au_dashboard import AUDashboard
            res = AUDashboard().generate(auto_open=False)
            await self._emit(__event_emitter__, "Dashboard ready inside AU.", done=True)
            stats = res.get("stats", {})
            return (
                f"### 📊 Study Progress Dashboard Ready\n\n"
                f"- **Total Study Hours:** {stats.get('total_study_hours', 0)}h\n"
                f"- **Study Streak:** {stats.get('study_streak', 0)} days\n"
                f"- **Cards Mastered / Due:** {stats.get('cards_mastered', 0)} / {stats.get('due_today', 0)}\n"
                f"- **Exams Taken (Avg):** {stats.get('exams_taken', 0)} ({stats.get('avg_score', 0)}%)\n\n"
                f"👉 {self._viewer_link(res.get('html_path', ''), 'Open Dashboard inside AU')}\n"
                f"👉 [Open Full Study Studio inside AU]({STUDIO_BASE}/#dashboard)"
            )

        workspace_id = ""
        analysis_header = ""
        if all_files:
            await self._emit(__event_emitter__, f"📚 Reading {len(all_files)} uploaded file(s) & extracting ALL topics...")
            analysis = engine.analyze_sources(webui_files=all_files, use_llm=True)
            workspace_id = analysis.get("workspace_id", "")
            topics_bullet = "\n".join(
                f"- **{t['name']}**" + (f": {', '.join(t.get('subtopics', []))}" if t.get("subtopics") else "")
                for t in analysis.get("topics", [])
            )
            analysis_header = (
                f"### 📂 Analyzed File(s): {', '.join(analysis.get('files', []))}\n"
                f"**{len(analysis.get('topic_names', []))} Topics Auto-Discovered ({analysis.get('word_count', 0)} words indexed):**\n"
                f"{topics_bullet}\n\n"
                f"👉 [Open These Topics in AU Study Studio]({STUDIO_BASE}/?ws={workspace_id}#study)\n\n---\n\n"
            )

            # If user didn't specify a specific tool intent and just uploaded files or asked what topics are inside:
            if intent == "chat" and (not user_msg or any(k in user_msg.lower() for k in ("topic", "summary", "summarize", "what is in", "analyze", "overview"))):
                await self._emit(__event_emitter__, "Complete!", done=True)
                return (
                    analysis_header
                    + f"**Overview:** {analysis.get('summary', '')}\n\n"
                    + "**Ask me to generate anything from all topics above (or click below inside AU):**\n"
                    + "- *\"Make a study guide covering all topics\"*\n"
                    + "- *\"Quiz me / create a mock exam across this file\"*\n"
                    + "- *\"Generate flashcards & add to Spaced Repetition\"*\n"
                    + "- *\"Build an interactive Mind Map, Concept Card, or Audio Lesson\"*\n"
                    + "- *\"Make everything from this file\"*"
                )

        if intent != "chat":
            await self._emit(__event_emitter__, f"⚙️ Generating `{intent}` across all topics...")
            out = engine.generate(
                mode=intent,
                workspace_id=workspace_id,
                query=user_msg,
                project_id="Study Workspace" if not workspace_id else "",
            )
            res = out.get("result", {})
            await self._emit(__event_emitter__, "Done!", done=True)

            if intent == "all_pack":
                sg = res.get("study_guide", {})
                fc = res.get("flashcards", {})
                mm = res.get("mindmap", {})
                cc = res.get("concept_card", {})
                ex = res.get("exam", {})
                return (
                    analysis_header
                    + "### 🎒 Complete Study Pack Generated Inside AU\n\n"
                    + f"- 📘 **Study Guide:** {self._viewer_link(sg.get('file_path', ''), 'View Study Guide inside AU')}\n"
                    + f"- 🗂️ **Flashcards ({fc.get('card_count', 0)} cards, {fc.get('srs_imported', 0)} added to SRS):** [Practice Flashcards inside AU]({STUDIO_BASE}/#srs)\n"
                    + f"- 🗺️ **Interactive Mind Map:** {self._viewer_link(mm.get('html_path', ''), 'Open Mind Map inside AU')}\n"
                    + f"- 💡 **Animated Concept Card:** {self._viewer_link(cc.get('html_path', ''), 'Open Concept Card inside AU')}\n"
                    + f"- 📝 **Timed Mock Exam ({len(ex.get('questions', []))} Qs):** [Take Exam inside AU]({STUDIO_BASE}/?exam={ex.get('exam_id', '')}#exam)\n\n"
                    + "---\n\n"
                    + (sg.get("markdown", "")[:2200])
                )

            if intent in ("mindmap", "concept_card"):
                html_p = res.get("html_path", "")
                label_title = intent.replace("_", " ").title()
                studio_hash = "mindmap" if intent == "mindmap" else "concepts"
                return (
                    analysis_header
                    + f"### ✨ {label_title} Generated\n\n"
                    + f"👉 {self._viewer_link(html_p, f'Open {label_title} inside AU')}\n\n"
                    + f"👉 [Open Study Studio]({STUDIO_BASE}/#{studio_hash})"
                )

            if intent == "audio_lesson":
                ap = res.get("audio_path") or ""
                link = self._viewer_link(ap, "Listen to Audio Lesson inside AU") if ap else ""
                return analysis_header + f"### 🎙️ Audio Explainer Lecture Ready\n\n{link}\n\n**Spoken Script:**\n{res.get('script', '')}"

            if intent == "flashcards":
                cards_md = "\n".join(f"- **Q:** {c.get('front')}  \n  **A:** {c.get('back')}" for c in res.get("cards", [])[:15])
                return (
                    analysis_header
                    + f"### 🗂️ Generated {res.get('card_count', 0)} Flashcards ({res.get('srs_imported', 0)} auto-added to SM-2 SRS)\n\n"
                    + f"👉 [Review & Flip Flashcards inside AU]({STUDIO_BASE}/#srs)\n\n{cards_md}"
                )

            if intent == "exam":
                qs_md = "\n\n".join(
                    f"**Q{q.get('num')}:** {q.get('question')}\n" + "\n".join(f"- {o}" for o in q.get("options", []))
                    for q in res.get("questions", [])
                )
                return (
                    analysis_header
                    + f"### 📝 Timed Mock Exam Created (`{res.get('exam_id')}`)\n\n"
                    + f"👉 [Launch Interactive Timed Exam Runner inside AU]({STUDIO_BASE}/?exam={res.get('exam_id', '')}#exam)\n\n{qs_md}"
                )

            if intent == "socratic":
                return (
                    analysis_header
                    + f"### 🧑‍🏫 Socratic Coach Session Started (`{res.get('session_id')}`)\n\n"
                    + f"**Question 1:** {res.get('question', '')}\n\n"
                    + f"*(Reply directly below or [continue interactively inside AU Study Studio]({STUDIO_BASE}/?socratic={res.get('session_id', '')}#socratic))*"
                )

            if intent == "daily_plan":
                return analysis_header + f"### 📅 Smart Daily Study Plan\n\n👉 [Open Planner inside AU]({STUDIO_BASE}/#planner)\n\n" + "\n".join(
                    f"- **{b.get('time', '')}**: {b.get('subject', b.get('topic', ''))} ({b.get('duration_min', 50)}m)"
                    for b in res.get("blocks", [])
                )

            md = res.get("markdown") or res.get("explanation") or str(res)
            extra = f"\n\n👉 {self._viewer_link(res['file_path'], 'View Saved File inside AU')}" if res.get("file_path") else ""
            return analysis_header + md + extra

        # General chat inside Study model — grounded in files/workspace + full conversation history
        await self._emit(__event_emitter__, "🧠 Thinking in Study mode...")
        context = ""
        if workspace_id:
            ws = engine.get_workspace(workspace_id)
            if ws:
                context = ws.get("raw_excerpt", "")[:7000]
        else:
            recent = engine.list_workspaces(limit=1)
            if recent:
                ws = engine.get_workspace(recent[0]["id"])
                if ws:
                    context = f"[Active Study Workspace: {ws['title']}]\n" + ws.get("raw_excerpt", "")[:4000]

        sys_prompt = (
            "You are AU Study — the user's dedicated AI Tutor, Exam Coach, and Study Workspace inside AU.\n"
            "Teach clearly, cover all relevant topics from uploaded files, provide examples and memory hooks, "
            "and remind the user they can open interactive Study Studio tools inside AU anytime."
        )
        if context:
            sys_prompt += f"\n\n[GROUNDED STUDY SOURCE MATERIAL]:\n{context}"

        convo = "\n".join(
            f"{m.get('role', 'user').upper()}: {m.get('content', '') if isinstance(m.get('content'), str) else json.dumps(m.get('content'))}"
            for m in messages[-8:]
        )
        reply = engine._query_brain(sys_prompt, convo, model="au-study:latest") or "AU Study local model is currently busy. You can still use all Study Studio tools directly inside AU."
        await self._emit(__event_emitter__, "Ready", done=True)
        return (analysis_header + reply + f"\n\n---\n👉 [Open Study Studio Panel inside AU]({STUDIO_BASE}/#study)")
