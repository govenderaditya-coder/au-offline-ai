#!/usr/bin/env python3
"""
AU File-First Multi-Topic Study Engine ("Study" Model Brain)

Replaces single-topic prompts with universal, file-first study orchestration:
- Accepts ANY uploaded files (PDF, PPTX slides, DOCX, XLSX, HTML, CSV, Markdown, Code,
  handwriting/screenshot photos via Apple Vision OCR), pasted text, URLs, or Open WebUI files.
- Automatically parses & indexes all files into AUProjectHub + AUEmbeddingEngine.
- Automatically discovers ALL topics, chapters, key concepts, and subtopics inside the files.
- Generates multi-topic Study Guides, Practice Quizzes, Timed Mock Exams, Flashcards + SM-2 SRS,
  Interactive Mind Maps, Concept Cards, Audio Lessons, Feynman Breakdowns, Socratic Sessions,
  and Study Plans directly from the file content itself.
"""

import os
import re
import json
import uuid
import time
import sqlite3
from datetime import datetime
from typing import Any, Dict, List, Optional


class AUStudyEngine:
    """Universal file-first multi-topic study intelligence engine for AU."""

    OPEN_WEBUI_DB = "/Users/aditya/.local/share/uv/tools/open-webui/lib/python3.11/site-packages/open_webui/data/webui.db"
    STUDY_DB = os.path.expanduser("~/.offline-ai/study_sessions.db")
    UPLOAD_COPY_DIR = os.path.expanduser("~/.offline-ai/study_uploads")

    def __init__(self, orchestrator=None, model: str = "au-study:latest"):
        self.orchestrator = orchestrator
        self.model = model
        os.makedirs(os.path.dirname(self.STUDY_DB), exist_ok=True)
        os.makedirs(self.UPLOAD_COPY_DIR, exist_ok=True)
        self._init_db()

    def _get_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.STUDY_DB, timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._get_conn() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS study_workspaces (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    project_id TEXT,
                    files_json TEXT,
                    topics_json TEXT,
                    summary TEXT,
                    raw_excerpt TEXT,
                    word_count INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def _query_brain(self, system_prompt: str, user_prompt: str, model: Optional[str] = None, timeout: int = 30) -> str:
        import urllib.request

        chosen = model or self.model
        try:
            with urllib.request.urlopen("http://localhost:11434/api/ps", timeout=2) as ps:
                warm = [m.get("name", "") for m in json.loads(ps.read().decode()).get("models", [])]
                for w in warm:
                    if w in ("au-study:latest", "au-assistant:latest", "au-notebooklm:latest"):
                        chosen = w
                        break
        except Exception:
            pass

        try:
            payload = json.dumps({
                "model": chosen,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "stream": False,
            }).encode("utf-8")
            req = urllib.request.Request(
                "http://localhost:11434/api/chat",
                data=payload,
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = json.loads(resp.read().decode("utf-8"))
                return body.get("message", {}).get("content", "").strip()
        except Exception:
            return ""

    def list_webui_uploads(self, limit: int = 30) -> List[Dict[str, Any]]:
        """Lists files already uploaded in Open WebUI chat so Study Studio can reuse them 1-click."""
        if not os.path.exists(self.OPEN_WEBUI_DB):
            return []
        try:
            conn = sqlite3.connect(self.OPEN_WEBUI_DB, timeout=5.0)
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT id, filename, path, length(data) AS data_len, created_at FROM file ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            conn.close()
            out = []
            for r in rows:
                d = dict(r)
                p = d.get("path") or ""
                out.append({
                    "id": d.get("id", ""),
                    "filename": d.get("filename", ""),
                    "path": p,
                    "exists": bool(p and os.path.exists(p)),
                    "data_len": d.get("data_len") or 0,
                    "created_at": d.get("created_at") or 0,
                })
            return out
        except Exception:
            return []

    def _lookup_webui_file(self, file_id: str) -> Dict[str, Any]:
        """Resolves file path and pre-extracted text from Open WebUI's sqlite DB."""
        if not file_id or not os.path.exists(self.OPEN_WEBUI_DB):
            return {}
        try:
            conn = sqlite3.connect(self.OPEN_WEBUI_DB, timeout=5.0)
            conn.row_factory = sqlite3.Row
            row = conn.execute("SELECT id, filename, path, data, meta FROM file WHERE id = ?", (file_id,)).fetchone()
            conn.close()
            if not row:
                return {}
            raw_data = row["data"]
            text_content = ""
            if raw_data:
                try:
                    parsed = json.loads(raw_data) if isinstance(raw_data, str) else raw_data
                    if isinstance(parsed, dict):
                        text_content = str(parsed.get("content") or "")
                except Exception:
                    pass
            return {
                "id": row["id"],
                "filename": row["filename"] or os.path.basename(row["path"] or file_id),
                "path": row["path"] or "",
                "text": text_content,
            }
        except Exception:
            return {}

    def _extract_single_file_text(self, file_path: str) -> Dict[str, Any]:
        """Extracts text and headings from any file path using upgraded AUDocumentParser."""
        from au_document_parser import AUDocumentParser

        expanded = os.path.abspath(os.path.expanduser(file_path))
        title = os.path.basename(expanded)
        raw_text = AUDocumentParser.extract_raw_text(expanded)
        return {
            "path": expanded,
            "filename": title,
            "text": raw_text,
            "word_count": len(raw_text.split()),
        }

    def extract_topics_from_text(self, text: str, title: str = "Study Material", use_llm: bool = True, max_topics: int = 16) -> Dict[str, Any]:
        """
        Automatically discovers ALL topics, chapters, and key concepts from document content.
        Uses fast structural analysis + optional LLM enrichment for rich hierarchy & subtopics.
        """
        headings: List[str] = []
        seen_lower = set()

        skip_prefixes = ("page ", "slide ", "table:", "sheet:", "ocr extracted", "source file:", "notes:", "source error")
        for line in text.splitlines():
            s = line.strip()
            if not s or len(s) > 120:
                continue
            cand = ""
            m_md = re.match(r"^#{1,4}\s+(.+)$", s)
            m_slide = re.match(r"^##\s+(?:Slide|Page)\s+\d+\s*:\s*(.+)$", s, re.IGNORECASE)
            m_num = re.match(r"^(?:\d+(?:\.\d+)*|[IVXLCDM]+)[.)\:]\s+([A-Z][^\n]{3,80})$", s)
            if m_slide:
                cand = m_slide.group(1).strip()
            elif m_md:
                cand = m_md.group(1).strip()
                # strip leading "Slide N:" or "Page N"
                cand = re.sub(r"^(?:Slide|Page)\s+\d+\s*:?\s*", "", cand, flags=re.IGNORECASE).strip()
            elif m_num:
                cand = m_num.group(1).strip()
            elif s.istitle() and 2 <= len(s.split()) <= 8 and not s.endswith("."):
                cand = s

            if cand:
                low = cand.lower()
                if any(low.startswith(p) for p in skip_prefixes) or len(cand) < 3:
                    continue
                if low not in seen_lower:
                    seen_lower.add(low)
                    headings.append(cand)

        # Collect top bold/repeated concepts if headings were sparse
        if len(headings) < 4:
            bolds = re.findall(r"\*\*([^*]{3,50})\*\*", text)
            for b in bolds:
                clean_b = b.strip(" :")
                if clean_b and clean_b.lower() not in seen_lower:
                    seen_lower.add(clean_b.lower())
                    headings.append(clean_b)

        topics_tree: List[Dict[str, Any]] = []
        summary_text = ""

        # Only query LLM when structural headings are sparse (< 4); keeps file upload snappy
        if use_llm and len(headings) < 4 and len(text.strip()) > 60:
            sys_p = (
                "You inspect uploaded study materials and extract a complete structured syllabus of ALL topics found inside.\n"
                "Return ONLY valid JSON matching:\n"
                '{"title": "Overall document/course title", "summary": "2-3 sentence overview", '
                '"topics": [{"name": "Topic Name", "subtopics": ["subtopic 1", "subtopic 2"], "importance": "high|medium"}]}\n'
                f"Include every major topic covered (up to {max_topics} topics), NOT just a single topic."
            )
            usr_p = f"Document Title: {title}\n\nStructural Headings Found: {headings[:20]}\n\nContent Sample:\n{text[:3200]}"
            raw = self._query_brain(sys_p, usr_p, timeout=20)
            if raw:
                try:
                    m_json = re.search(r"\{[\s\S]*\}", raw)
                    if m_json:
                        parsed = json.loads(m_json.group(0))
                        summary_text = str(parsed.get("summary") or "").strip()
                        if parsed.get("title"):
                            title = str(parsed["title"]).strip()
                        for t in parsed.get("topics", [])[:max_topics]:
                            if isinstance(t, dict) and t.get("name"):
                                topics_tree.append({
                                    "name": str(t["name"]).strip(),
                                    "subtopics": [str(st).strip() for st in t.get("subtopics", [])[:6] if str(st).strip()],
                                    "importance": str(t.get("importance") or "high"),
                                })
                            elif isinstance(t, str) and t.strip():
                                topics_tree.append({"name": t.strip(), "subtopics": [], "importance": "medium"})
                except Exception:
                    pass

        # Structural fallback if LLM unavailable or returned nothing
        if not topics_tree:
            for h in headings[:max_topics]:
                topics_tree.append({"name": h, "subtopics": [], "importance": "high"})

        if not topics_tree:
            # Word frequency fallback
            stop = {"the", "and", "for", "with", "that", "this", "from", "are", "was", "have", "into", "your", "when", "what", "will", "page", "slide"}
            words = re.findall(r"[A-Z][a-zA-Z0-9_-]{3,25}", text)
            counts: Dict[str, int] = {}
            for w in words:
                if w.lower() not in stop:
                    counts[w] = counts.get(w, 0) + 1
            top_terms = sorted(counts.items(), key=lambda kv: kv[1], reverse=True)[:8]
            for term, _ in top_terms:
                topics_tree.append({"name": term, "subtopics": [], "importance": "medium"})
            if not topics_tree:
                topics_tree.append({"name": title or "Core Concepts", "subtopics": [], "importance": "high"})

        if not summary_text:
            snippet = re.sub(r"\s+", " ", text[:500]).strip()
            summary_text = snippet[:280] + ("..." if len(snippet) > 280 else "")

        return {
            "title": title,
            "summary": summary_text,
            "topics": topics_tree,
            "topic_names": [t["name"] for t in topics_tree],
        }

    def analyze_sources(
        self,
        file_paths: Optional[List[str]] = None,
        webui_files: Optional[List[Dict[str, Any]]] = None,
        text: str = "",
        project_id: str = "",
        title: str = "",
        use_llm: bool = True,
    ) -> Dict[str, Any]:
        """
        Parses & indexes ANY combination of uploaded files, Open WebUI file attachments,
        raw text, or an existing project workspace, and extracts ALL topics automatically.
        """
        from au_projects import AUProjectHub

        hub = AUProjectHub()
        docs: List[Dict[str, Any]] = []
        combined_sections: List[str] = []
        source_names: List[str] = []

        # Resolve target Project workspace
        target_pid = project_id
        if target_pid:
            for p in hub.list_projects():
                if p["id"] == target_pid or p["name"].lower() == target_pid.lower():
                    target_pid = p["id"]
                    break
        if not target_pid:
            study_proj_name = "Study Workspace"
            existing = next((p for p in hub.list_projects() if p["name"] == study_proj_name), None)
            target_pid = existing["id"] if existing else hub.create_project(
                study_proj_name, "Auto-indexed uploaded files and study notes for AU Study model", category="exam"
            )

        # 1. Local file paths
        for fp in (file_paths or []):
            if not fp or not str(fp).strip():
                continue
            try:
                parsed = self._extract_single_file_text(str(fp).strip())
                docs.append(parsed)
                source_names.append(parsed["filename"])
                combined_sections.append(f"# SOURCE FILE: {parsed['filename']}\n\n{parsed['text']}")
                # Index into AUProjectHub + semantic vector DB
                hub.add_file_source(target_pid, parsed["path"], title=parsed["filename"])
            except Exception as e:
                combined_sections.append(f"# SOURCE ERROR ({fp}): {e}")

        # 2. Open WebUI __files__ attachments
        for wf in (webui_files or []):
            if not isinstance(wf, dict):
                continue
            fid = wf.get("id") or (wf.get("file") or {}).get("id") or ""
            fname = wf.get("name") or wf.get("filename") or (wf.get("file") or {}).get("filename") or ""
            fpath = wf.get("path") or (wf.get("file") or {}).get("path") or ""
            inline_data = ((wf.get("file") or {}).get("data") or {}).get("content", "") if isinstance(wf.get("file"), dict) else ""

            db_info = self._lookup_webui_file(fid) if fid else {}
            resolved_name = fname or db_info.get("filename") or f"upload_{fid[:8]}"
            resolved_path = fpath or db_info.get("path") or ""
            extracted = ""

            # Images always prefer Apple Vision OCR if path is on disk
            ext = os.path.splitext(resolved_name or resolved_path)[1].lower()
            if resolved_path and os.path.exists(resolved_path):
                try:
                    info = self._extract_single_file_text(resolved_path)
                    extracted = info["text"]
                except Exception:
                    extracted = ""
            if not extracted:
                extracted = inline_data or db_info.get("text") or ""

            if extracted.strip():
                docs.append({
                    "path": resolved_path or fid,
                    "filename": resolved_name,
                    "text": extracted,
                    "word_count": len(extracted.split()),
                })
                source_names.append(resolved_name)
                combined_sections.append(f"# SOURCE FILE: {resolved_name}\n\n{extracted}")
                try:
                    if resolved_path and os.path.exists(resolved_path):
                        hub.add_file_source(target_pid, resolved_path, title=resolved_name)
                    else:
                        hub.add_text_source(target_pid, resolved_name, extracted)
                except Exception:
                    pass

        # 3. Direct text / notes
        if text and text.strip():
            lbl = title or "Study Notes"
            docs.append({"path": "inline", "filename": lbl, "text": text.strip(), "word_count": len(text.split())})
            source_names.append(lbl)
            combined_sections.append(f"# NOTES: {lbl}\n\n{text.strip()}")
            try:
                hub.add_text_source(target_pid, lbl, text.strip())
            except Exception:
                pass

        # 4. If no new files passed, load existing sources from target project when requested
        if not combined_sections and project_id:
            sources = hub.list_sources(target_pid)
            for s in sources[:10]:
                source_names.append(s.get("title", "Source"))
                hits = hub.query_project(target_pid, s.get("title", "key topics concepts"), limit=4)
                for h in hits:
                    combined_sections.append(f"## {h.get('source_title', 'Source')}\n{h.get('content', '')}")

        full_text = "\n\n---\n\n".join(combined_sections).strip()
        overall_title = title or (", ".join(source_names[:3]) if source_names else "Study Session")
        topic_data = self.extract_topics_from_text(full_text, title=overall_title, use_llm=use_llm)

        ws_id = f"ws_{uuid.uuid4().hex[:10]}"
        now = datetime.now().isoformat(timespec="seconds")
        word_count = len(full_text.split())
        try:
            with self._get_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO study_workspaces
                    (id, title, project_id, files_json, topics_json, summary, raw_excerpt, word_count, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ws_id,
                        topic_data["title"],
                        target_pid,
                        json.dumps(source_names),
                        json.dumps(topic_data["topics"]),
                        topic_data["summary"],
                        full_text[:20000],
                        word_count,
                        now,
                        now,
                    ),
                )
                conn.commit()
        except Exception:
            pass

        return {
            "workspace_id": ws_id,
            "project_id": target_pid,
            "title": topic_data["title"],
            "files": source_names,
            "word_count": word_count,
            "summary": topic_data["summary"],
            "topics": topic_data["topics"],
            "topic_names": topic_data["topic_names"],
            "context_text": full_text,
        }

    def list_workspaces(self, limit: int = 15) -> List[Dict[str, Any]]:
        """Returns recent file study workspaces and their auto-extracted topics."""
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT id, title, project_id, files_json, topics_json, summary, word_count, created_at FROM study_workspaces ORDER BY updated_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                try:
                    d["files"] = json.loads(d.pop("files_json") or "[]")
                except Exception:
                    d["files"] = []
                try:
                    d["topics"] = json.loads(d.pop("topics_json") or "[]")
                except Exception:
                    d["topics"] = []
                out.append(d)
            return out

    def get_workspace(self, workspace_id: str) -> Optional[Dict[str, Any]]:
        """Loads a saved workspace by ID."""
        with self._get_conn() as conn:
            row = conn.execute("SELECT * FROM study_workspaces WHERE id = ?", (workspace_id,)).fetchone()
            if not row:
                return None
            d = dict(row)
            d["files"] = json.loads(d.get("files_json") or "[]")
            d["topics"] = json.loads(d.get("topics_json") or "[]")
            return d

    def _resolve_context_and_topics(
        self,
        workspace_id: str = "",
        file_paths: Optional[List[str]] = None,
        webui_files: Optional[List[Dict[str, Any]]] = None,
        topics: Optional[List[str]] = None,
        query: str = "",
        project_id: str = "",
    ) -> Dict[str, Any]:
        """Unifies file analysis, existing workspace, project RAG, or explicit topic(s) into a grounded bundle."""
        if file_paths or webui_files:
            analysis = self.analyze_sources(file_paths=file_paths, webui_files=webui_files, project_id=project_id, use_llm=True)
            chosen_topics = [t.strip() for t in (topics or []) if t.strip()] or analysis["topic_names"]
            return {
                "title": analysis["title"],
                "topics": chosen_topics,
                "topics_tree": analysis["topics"],
                "context": analysis["context_text"],
                "workspace_id": analysis["workspace_id"],
                "project_id": analysis["project_id"],
                "files": analysis["files"],
            }

        if workspace_id:
            ws = self.get_workspace(workspace_id)
            if ws:
                chosen = [t.strip() for t in (topics or []) if t.strip()] or [
                    t["name"] if isinstance(t, dict) else str(t) for t in ws.get("topics", [])
                ]
                return {
                    "title": ws["title"],
                    "topics": chosen,
                    "topics_tree": ws.get("topics", []),
                    "context": ws.get("raw_excerpt", ""),
                    "workspace_id": ws["id"],
                    "project_id": ws.get("project_id", ""),
                    "files": ws.get("files", []),
                }

        # Pull from active Project Hub if project_id provided
        context = ""
        files = []
        if project_id:
            try:
                from au_projects import AUProjectHub
                hub = AUProjectHub()
                context = hub.get_project_context(project_id, query or ", ".join(topics or []) or "summary key concepts", top_k=8)
                files = [s.get("title", "") for s in hub.list_sources(project_id)]
            except Exception:
                pass

        chosen = [t.strip() for t in (topics or []) if t.strip()]
        if not chosen and query:
            chosen = [query.strip()]
        if not chosen:
            chosen = ["Core Study Concepts"]

        title = ", ".join(chosen[:4]) if len(chosen) > 1 else chosen[0]
        return {
            "title": title,
            "topics": chosen,
            "topics_tree": [{"name": t, "subtopics": []} for t in chosen],
            "context": context,
            "workspace_id": "",
            "project_id": project_id,
            "files": files,
        }

    def generate(
        self,
        mode: str = "study_guide",
        workspace_id: str = "",
        file_paths: Optional[List[str]] = None,
        webui_files: Optional[List[Dict[str, Any]]] = None,
        topics: Optional[List[str]] = None,
        query: str = "",
        project_id: str = "",
        count: int = 10,
        time_limit_min: int = 20,
        target_lang: str = "Spanish",
        auto_srs: bool = True,
    ) -> Dict[str, Any]:
        """
        Generates ANY study material automatically across all discovered topics from uploaded files
        or provided topics/prompts.
        """
        bundle = self._resolve_context_and_topics(
            workspace_id=workspace_id,
            file_paths=file_paths,
            webui_files=webui_files,
            topics=topics,
            query=query,
            project_id=project_id,
        )

        topic_label = ", ".join(bundle["topics"][:8]) if bundle["topics"] else bundle["title"]
        context = bundle["context"]
        mode_clean = (mode or "study_guide").strip().lower()

        if mode_clean == "study_guide":
            from au_tutor import AUTutorEngine
            res = AUTutorEngine().generate_study_guide(topic_label, context=context, subject=bundle["title"])
            res["topics"] = bundle["topics"]
            res["workspace_id"] = bundle["workspace_id"]
            return {"mode": "study_guide", "success": True, "bundle": bundle, "result": res}

        if mode_clean == "quiz":
            from au_tutor import AUTutorEngine
            res = AUTutorEngine().generate_quiz(topic_label, num_questions=max(5, count), context=context)
            res["topics"] = bundle["topics"]
            return {"mode": "quiz", "success": True, "bundle": bundle, "result": res}

        if mode_clean == "exam":
            from au_exam_sim import AUExamSimulator
            res = AUExamSimulator().start_exam(topic_label, num_questions=count, time_limit_min=time_limit_min, context=context)
            return {"mode": "exam", "success": True, "bundle": bundle, "result": res}

        if mode_clean == "flashcards":
            from au_tutor import AUTutorEngine
            res = AUTutorEngine().generate_flashcards(topic_label, count=max(6, count), context=context)
            imported = 0
            if auto_srs and res.get("cards"):
                try:
                    from au_srs import AUSRSScheduler
                    srs = AUSRSScheduler()
                    for c in res["cards"]:
                        srs.add_card(c.get("front", ""), c.get("back", ""), topic=bundle["title"][:60])
                        imported += 1
                except Exception:
                    pass
            res["srs_imported"] = imported
            return {"mode": "flashcards", "success": True, "bundle": bundle, "result": res}

        if mode_clean == "bilingual":
            from au_multilang_flash import AUMultiLangFlashcards
            res = AUMultiLangFlashcards().generate(topic_label, target_lang=target_lang, count=max(6, count))
            return {"mode": "bilingual", "success": bool(res.get("success", True)), "bundle": bundle, "result": res}

        if mode_clean == "mindmap":
            from au_mindmap import AUMindMapGenerator
            subtopics_payload = []
            for t in bundle["topics_tree"]:
                if isinstance(t, dict):
                    subs = t.get("subtopics") or []
                    if subs:
                        subtopics_payload.append({t["name"]: subs})
                    else:
                        subtopics_payload.append(t["name"])
                else:
                    subtopics_payload.append(str(t))
            res = AUMindMapGenerator().generate(bundle["title"], subtopics=subtopics_payload or bundle["topics"])
            return {"mode": "mindmap", "success": bool(res.get("success")), "bundle": bundle, "result": res}

        if mode_clean == "concept_card":
            from au_concept_media import AUConceptMedia
            res = AUConceptMedia().generate_concept_card(topic_label, explanation=context[:3500])
            return {"mode": "concept_card", "success": True, "bundle": bundle, "result": res}

        if mode_clean == "audio_lesson":
            from au_concept_media import AUConceptMedia
            cm = AUConceptMedia()
            grounded_script = ""
            if context:
                grounded_script = self._query_brain(
                    "You are an engaging professor recording a crisp 90-second audio lesson summarizing ALL topics from the student's uploaded study file. Output ONLY spoken words.",
                    f"Topics: {topic_label}\n\nFile Material:\n{context[:5000]}",
                )
            res = cm.generate_audio_lecture(bundle["title"], script=grounded_script)
            return {"mode": "audio_lesson", "success": bool(res.get("audio_path")), "bundle": bundle, "result": res}

        if mode_clean == "feynman":
            from au_tutor import AUTutorEngine
            res = AUTutorEngine().feynman_explain(topic_label, context=context)
            return {"mode": "feynman", "success": True, "bundle": bundle, "result": res}

        if mode_clean == "socratic":
            from au_socratic import AUSocraticTutor
            res = AUSocraticTutor().start(f"{bundle['title']}: {topic_label}")
            return {"mode": "socratic", "success": True, "bundle": bundle, "result": res}

        if mode_clean == "daily_plan":
            from au_planner_daily import AUDailyPlanner
            res = AUDailyPlanner().daily_plan(available_hours=5.0)
            return {"mode": "daily_plan", "success": bool(res.get("success", True)), "bundle": bundle, "result": res}

        if mode_clean == "all_pack":
            guide = self.generate("study_guide", workspace_id=bundle["workspace_id"], topics=bundle["topics"], query=query)["result"]
            cards = self.generate("flashcards", workspace_id=bundle["workspace_id"], topics=bundle["topics"], count=max(8, count), auto_srs=True)["result"]
            mindmap = self.generate("mindmap", workspace_id=bundle["workspace_id"], topics=bundle["topics"])["result"]
            concept = self.generate("concept_card", workspace_id=bundle["workspace_id"], topics=bundle["topics"])["result"]
            exam = self.generate("exam", workspace_id=bundle["workspace_id"], topics=bundle["topics"], count=min(10, max(5, count)))["result"]
            return {
                "mode": "all_pack",
                "success": True,
                "bundle": bundle,
                "result": {
                    "study_guide": guide,
                    "flashcards": cards,
                    "mindmap": mindmap,
                    "concept_card": concept,
                    "exam": exam,
                },
            }

        # Default fallback -> grounded explanation / answer
        ans = self._query_brain(
            "You are AU Study, an expert academic tutor. Teach clearly across all topics present in the student's uploaded material.",
            f"Topics: {topic_label}\nRequest: {query or 'Explain these materials clearly.'}\n\nContext:\n{context[:7500]}",
        ) or f"Analyzed **{bundle['title']}** — Topics covered: {', '.join(bundle['topics'])}."
        return {"mode": "chat", "success": True, "bundle": bundle, "result": {"markdown": ans, "topics": bundle["topics"]}}
