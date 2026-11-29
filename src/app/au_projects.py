#!/usr/bin/env python3
"""
AU Projects & Unlimited Sources Knowledge Hub
Inspired by Google NotebookLM and Open-WebUI Projects.
Enables creating discrete study, research, and coding workspaces where users
can attach UNLIMITED sources (PDFs, Markdown notes, text files, web articles, transcripts, code).
Stores structured chunks and provides high-speed hybrid search across all sources in a project.
"""

import os
import sys
import re
import json
import time
import uuid
import sqlite3
from typing import List, Dict, Any, Optional

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(os.path.dirname(SCRIPT_DIR))
sys.path.insert(0, SCRIPT_DIR)

# Optional document parser & web tools
try:
    import au_document_parser
except ImportError:
    au_document_parser = None

try:
    import au_tools
except ImportError:
    au_tools = None

PROJECTS_DIR = os.path.expanduser("~/.offline-ai/projects")
DB_PATH = os.path.join(PROJECTS_DIR, "projects.db")
os.makedirs(PROJECTS_DIR, exist_ok=True)

class AUProjectHub:
    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path
        self._init_db()

    def _get_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._get_conn() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT,
                    category TEXT DEFAULT 'general',
                    is_active INTEGER DEFAULT 0,
                    created_at REAL,
                    updated_at REAL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS sources (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    source_type TEXT DEFAULT 'file',
                    file_path TEXT,
                    url TEXT,
                    content TEXT,
                    token_count INTEGER DEFAULT 0,
                    created_at REAL,
                    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS source_chunks (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    source_id TEXT NOT NULL,
                    chunk_index INTEGER,
                    heading TEXT,
                    content TEXT NOT NULL,
                    FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE CASCADE
                )
            """)
            conn.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS fts_chunks USING fts5(
                    content,
                    heading,
                    project_id,
                    content_rowid='rowid'
                )
            """)
            conn.commit()

    def create_project(self, name: str, description: str = "", category: str = "exam") -> str:
        """Creates a new project space and sets it active."""
        project_id = f"proj_{uuid.uuid4().hex[:8]}"
        now = time.time()
        with self._get_conn() as conn:
            # Clear active flag from other projects
            conn.execute("UPDATE projects SET is_active = 0")
            conn.execute("""
                INSERT INTO projects (id, name, description, category, is_active, created_at, updated_at)
                VALUES (?, ?, ?, ?, 1, ?, ?)
            """, (project_id, name.strip(), description.strip(), category.lower(), now, now))
            conn.commit()
        return project_id

    def list_projects(self) -> List[Dict[str, Any]]:
        """Lists all projects with source counts."""
        with self._get_conn() as conn:
            rows = conn.execute("""
                SELECT p.*, COUNT(s.id) as source_count
                FROM projects p
                LEFT JOIN sources s ON p.id = s.project_id
                GROUP BY p.id
                ORDER BY p.is_active DESC, p.updated_at DESC
            """).fetchall()
            return [dict(r) for r in rows]

    def get_active_project(self) -> Optional[Dict[str, Any]]:
        """Returns the currently active project or creates default."""
        with self._get_conn() as conn:
            row = conn.execute("SELECT * FROM projects WHERE is_active = 1").fetchone()
            if row:
                return dict(row)
            first = conn.execute("SELECT * FROM projects ORDER BY updated_at DESC LIMIT 1").fetchone()
            if first:
                conn.execute("UPDATE projects SET is_active = 1 WHERE id = ?", (first["id"],))
                conn.commit()
                return dict(first)

        # Create default if none exists
        pid = self.create_project("General Knowledge & Studies", "Default workspace for study notes and sources")
        return self.get_project(pid)

    def set_active_project(self, project_id: str) -> bool:
        """Sets a project as active."""
        with self._get_conn() as conn:
            conn.execute("UPDATE projects SET is_active = 0")
            cur = conn.execute("UPDATE projects SET is_active = 1, updated_at = ? WHERE id = ?", (time.time(), project_id))
            conn.commit()
            return cur.rowcount > 0

    def get_project(self, project_id: str) -> Optional[Dict[str, Any]]:
        with self._get_conn() as conn:
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
            return dict(row) if row else None

    def add_file_source(self, project_id: str, file_path: str, title: Optional[str] = None) -> str:
        """Ingests any local file (PDF, Markdown, code, TXT, CSV) into the project."""
        p = os.path.expanduser(file_path)
        if not os.path.exists(p):
            raise FileNotFoundError(f"File not found: {p}")

        source_title = title or os.path.basename(p)
        content = ""

        # Use layout-aware document parser if available
        chunks = []
        if au_document_parser:
            try:
                parsed_chunks = au_document_parser.parse_document_layout(p)
                chunks = [{"heading": c.get("heading", ""), "content": c.get("content", "")} for c in parsed_chunks]
                content = "\n\n".join([c["content"] for c in chunks])
            except Exception:
                pass

        if not content:
            with open(p, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()

        return self._insert_source(project_id, source_title, "file", content, file_path=p, chunks=chunks)

    def add_url_source(self, project_id: str, url: str, title: Optional[str] = None) -> str:
        """Fetches clean article text from a URL and adds as a project source."""
        source_title = title or url
        content = ""
        if au_tools:
            try:
                res = au_tools.run_browse_url(au_tools.BrowseUrlArgs(url=url))
                content = res.message
            except Exception:
                pass

        if not content:
            content = f"Web Source: {url}"

        return self._insert_source(project_id, source_title, "url", content, url=url)

    def add_text_source(self, project_id: str, title: str, text: str) -> str:
        """Adds raw text (transcripts, syllabus, lecture notes) into the project."""
        return self._insert_source(project_id, title, "text", text)

    def add_source(self, project_id: str, source_type: str, source_path_or_url: str = "", title: str = "", content: str = "") -> Dict[str, Any]:
        """Unified source ingestion dispatcher for files, URLs, and notes."""
        if source_type == "url":
            src_id = self.add_url_source(project_id, source_path_or_url, title=title or None)
        elif source_type == "text":
            src_id = self.add_text_source(project_id, title or "Note", content or source_path_or_url)
        else:
            src_id = self.add_file_source(project_id, source_path_or_url, title=title or None)
        return {
            "id": src_id,
            "project_id": project_id,
            "title": title or source_path_or_url or "Source",
            "source_type": source_type,
            "chunks_count": 1
        }

    def _insert_source(self, project_id: str, title: str, source_type: str, content: str,
                       file_path: Optional[str] = None, url: Optional[str] = None,
                       chunks: Optional[List[Dict[str, str]]] = None) -> str:
        source_id = f"src_{uuid.uuid4().hex[:8]}"
        now = time.time()
        token_count = len(content.split())

        with self._get_conn() as conn:
            conn.execute("""
                INSERT INTO sources (id, project_id, title, source_type, file_path, url, content, token_count, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (source_id, project_id, title, source_type, file_path, url, content, token_count, now))

            # Prepare chunks
            if not chunks:
                paragraphs = [p.strip() for p in content.split("\n\n") if len(p.strip()) > 30]
                chunks = [{"heading": title, "content": p} for p in paragraphs]
                if not chunks:
                    chunks = [{"heading": title, "content": content}]

            for idx, c in enumerate(chunks[:80]):
                chunk_id = f"chk_{uuid.uuid4().hex[:8]}"
                cur = conn.execute("""
                    INSERT INTO source_chunks (id, project_id, source_id, chunk_index, heading, content)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (chunk_id, project_id, source_id, idx, c.get("heading", ""), c.get("content", "")))
                row_id = cur.lastrowid
                conn.execute("DELETE FROM fts_chunks WHERE rowid = ?", (row_id,))
                conn.execute("""
                    INSERT INTO fts_chunks (rowid, content, heading, project_id)
                    VALUES (?, ?, ?, ?)
                """, (row_id, c.get("content", ""), c.get("heading", ""), project_id))

            conn.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (now, project_id))
            conn.commit()

        # Index chunks into local semantic vector store (all-MiniLM-L6-v2 offline / TF-IDF fallback)
        try:
            from au_embeddings import AUEmbeddingEngine
            emb = AUEmbeddingEngine()
            emb.embed_text_content(title or source_id, content, project_id=project_id)
        except Exception:
            pass

        return source_id

    def list_sources(self, project_id: str) -> List[Dict[str, Any]]:
        """Lists all sources attached to a project."""
        with self._get_conn() as conn:
            rows = conn.execute("""
                SELECT id, title, source_type, file_path, url, token_count, created_at
                FROM sources WHERE project_id = ?
                ORDER BY created_at DESC
            """, (project_id,)).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["word_count"] = d.get("token_count", 0)
                d["chunks_count"] = 1
                out.append(d)
            return out

    def delete_source(self, source_id: str) -> bool:
        """Deletes a source and its indexed chunks."""
        with self._get_conn() as conn:
            conn.execute("DELETE FROM fts_chunks WHERE rowid IN (SELECT rowid FROM source_chunks WHERE source_id = ?)", (source_id,))
            cur = conn.execute("DELETE FROM sources WHERE id = ?", (source_id,))
            conn.execute("DELETE FROM source_chunks WHERE source_id = ?", (source_id,))
            conn.commit()
            return cur.rowcount > 0

    def query_project(self, project_id: str, query: str, limit: int = 5, top_k: Optional[int] = None) -> List[Dict[str, Any]]:
        """Performs hybrid FTS5 lexical + local semantic vector search across all sources in a project."""
        if top_k is not None:
            limit = top_k

        clean_q = re.sub(r'[^\w\s]', ' ', query).strip()
        tokens = [t for t in clean_q.split() if len(t) > 2]
        lexical_hits: List[Dict[str, Any]] = []

        with self._get_conn() as conn:
            if not tokens:
                rows = conn.execute(
                    """
                    SELECT c.chunk_index, c.heading, c.content, s.title as source_title, s.file_path, s.url
                    FROM source_chunks c JOIN sources s ON c.source_id = s.id
                    WHERE c.project_id = ? LIMIT ?
                    """,
                    (project_id, limit),
                ).fetchall()
                lexical_hits = [dict(r) for r in rows]
            else:
                fts_query = " OR ".join([f'"{t}"*' for t in tokens[:6]])
                try:
                    rows = conn.execute("""
                        SELECT c.chunk_index, c.heading, c.content, s.title as source_title, s.file_path, s.url
                        FROM fts_chunks f
                        JOIN source_chunks c ON f.rowid = c.rowid
                        JOIN sources s ON c.source_id = s.id
                        WHERE fts_chunks MATCH ? AND f.project_id = ?
                        LIMIT ?
                    """, (fts_query, project_id, limit)).fetchall()
                    if rows:
                        lexical_hits = [dict(r) for r in rows]
                except Exception:
                    pass

                if not lexical_hits:
                    rows = conn.execute("""
                        SELECT c.chunk_index, c.heading, c.content, s.title as source_title, s.file_path, s.url
                        FROM source_chunks c
                        JOIN sources s ON c.source_id = s.id
                        WHERE c.project_id = ? AND lower(c.content) LIKE ?
                        LIMIT ?
                    """, (project_id, f"%{tokens[0].lower()}%", limit)).fetchall()
                    lexical_hits = [dict(r) for r in rows]

        # Semantic RAG fusion via AUEmbeddingEngine
        merged: List[Dict[str, Any]] = []
        seen_texts = set()
        for idx, h in enumerate(lexical_hits):
            txt = h.get("content", "")
            h["text"] = txt
            h.setdefault("chunk_index", idx)
            h.setdefault("retrieval", "fts5")
            seen_texts.add(txt[:160])
            merged.append(h)

        try:
            from au_embeddings import AUEmbeddingEngine
            emb = AUEmbeddingEngine()
            sem_hits = emb.semantic_search(query, project_id=project_id, top_k=limit)
            for s_idx, sh in enumerate(sem_hits):
                if sh.get("similarity", 0.0) <= 0.05:
                    continue
                stxt = sh.get("text", "")
                if stxt[:160] not in seen_texts:
                    seen_texts.add(stxt[:160])
                    merged.append({
                        "chunk_index": s_idx,
                        "heading": "Semantic Match",
                        "content": stxt,
                        "text": stxt,
                        "source_title": os.path.basename(sh.get("source_id", "Semantic Source")),
                        "similarity": round(sh.get("similarity", 0.0), 4),
                        "retrieval": "semantic",
                    })
        except Exception:
            pass

        return merged[:limit]

    def get_project_context(self, project_id: str, query: str, top_k: int = 5) -> str:
        """Formats an evidence injection block grounded in the project's sources."""
        hits = self.query_project(project_id, query, limit=top_k)
        if not hits:
            return ""

        context_lines = []
        for h in hits:
            src = h.get("source_title", "Source")
            heading = f" ({h['heading']})" if h.get("heading") else ""
            context_lines.append(f"[{src}{heading}]:\n{h['content']}")

        return (
            f"\n[PROJECT SOURCES CONTEXT (GROUNDED EVIDENCE)]:\n"
            + "\n---\n".join(context_lines)
            + "\n(Answer using facts from these project sources. Cite the source title when referencing evidence.)\n"
        )

if __name__ == "__main__":
    hub = AUProjectHub()
    print("Testing AU Projects & Unlimited Sources Hub...")
    p = hub.get_active_project()
    print(f"Active Project: {p['name']} ({p['id']})")
    
    # Add a sample text source
    src_id = hub.add_text_source(
        p["id"],
        "Operating Systems Midterm Syllabus",
        "Key Topics: Process Scheduling (Round Robin, CFS, Priority Inversion), Virtual Memory & Paging, "
        "Deadlocks & Coffman Conditions, Semaphore vs Mutex, Filesystem Inodes."
    )
    print(f"Added Source: {src_id}")
    sources = hub.list_sources(p["id"])
    print(f"Total Sources in Project: {len(sources)}")
    results = hub.query_project(p["id"], "Deadlocks and Coffman conditions")
    print(f"Search Hits: {len(results)}")
    if results:
        print("First hit snippet:", results[0]["content"][:100])
