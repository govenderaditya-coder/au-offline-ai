#!/usr/bin/env python3
"""Local semantic search engine for AU using Ollama embeddings and SQLite."""


class AUEmbeddingEngine:
    """Offline semantic search engine backed by Ollama embeddings and SQLite.

    Stores document chunk embeddings in ``~/.offline-ai/embeddings.db`` and
    falls back to a deterministic bag-of-words TF-IDF hashing vectorizer when
    the local Ollama server is unavailable.
    """

    def __init__(self, db_path: str | None = None, model: str = "au-assistant:latest"):
        """Initialize the embedding engine and ensure the SQLite schema exists."""
        import os

        self.model = model
        self.fallback_dim = 512
        if db_path is None:
            base_dir = os.path.expanduser("~/.offline-ai")
            os.makedirs(base_dir, exist_ok=True)
            self.db_path = os.path.join(base_dir, "embeddings.db")
        else:
            expanded = os.path.expanduser(db_path)
            parent = os.path.dirname(expanded)
            if parent:
                os.makedirs(parent, exist_ok=True)
            self.db_path = expanded

        self._init_db()

    def _get_connection(self):
        """Open a SQLite connection to the embeddings database."""
        import sqlite3

        return sqlite3.connect(self.db_path)

    def _init_db(self):
        """Create the embeddings table and indexes if they do not exist."""
        with self._get_connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS embeddings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_id TEXT NOT NULL,
                    project_id TEXT NOT NULL DEFAULT '',
                    chunk_text TEXT NOT NULL,
                    embedding_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            cols = {
                row[1]
                for row in conn.execute("PRAGMA table_info(embeddings)").fetchall()
            }
            if "project_id" not in cols:
                conn.execute(
                    "ALTER TABLE embeddings ADD COLUMN project_id TEXT NOT NULL DEFAULT ''"
                )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_embeddings_project ON embeddings (project_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_embeddings_source ON embeddings (source_id)"
            )
            conn.commit()

    def _query_brain(self, prompt, model="au-assistant:latest"):
        """Query the local Ollama generation endpoint."""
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

    def _fallback_tfidf_vector(self, text: str) -> list[float]:
        """Generate a normalized bag-of-words TF-IDF-like vector via feature hashing."""
        import collections
        import math
        import re
        import zlib

        dim = self.fallback_dim
        vec = [0.0] * dim
        if not text:
            return vec

        tokens = re.findall(r"[a-z0-9]+", text.lower())
        if not tokens:
            return vec

        stopwords = {
            "a", "an", "and", "are", "as", "at", "be", "by", "for", "from",
            "has", "he", "in", "is", "it", "its", "of", "on", "or", "that",
            "the", "to", "was", "were", "will", "with", "this", "these", "those",
        }

        counts = collections.Counter(tokens)
        for token, freq in counts.items():
            tf = 1.0 + math.log(freq)
            idf_weight = 0.25 if token in stopwords else 1.0
            bucket = zlib.crc32(token.encode("utf-8")) % dim
            vec[bucket] += tf * idf_weight

        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 0.0:
            vec = [v / norm for v in vec]
        return vec

    _st_model_cache = None

    def _get_st_model(self):
        """Lazily load locally cached all-MiniLM-L6-v2 offline if available."""
        import os

        if AUEmbeddingEngine._st_model_cache is not None:
            return AUEmbeddingEngine._st_model_cache
        try:
            cache_dir = os.path.expanduser(
                "~/.cache/huggingface/hub/models--sentence-transformers--all-MiniLM-L6-v2"
            )
            if not os.path.isdir(cache_dir):
                return None
            os.environ["HF_HUB_OFFLINE"] = "1"
            os.environ["TRANSFORMERS_OFFLINE"] = "1"
            from sentence_transformers import SentenceTransformer

            model = SentenceTransformer(
                "sentence-transformers/all-MiniLM-L6-v2", local_files_only=True
            )
            AUEmbeddingEngine._st_model_cache = model
            return model
        except Exception:
            return None

    def embed_text(self, text: str) -> list[float]:
        """Generate semantic vector using local all-MiniLM-L6-v2, Ollama, or TF-IDF fallback."""
        import json
        import urllib.request

        if not text or not text.strip():
            return [0.0] * self.fallback_dim

        st_model = self._get_st_model()
        if st_model is not None:
            try:
                vec = st_model.encode(text)
                return [float(x) for x in vec.tolist()]
            except Exception:
                pass

        try:
            payload = json.dumps({"model": self.model, "prompt": text}).encode("utf-8")
            req = urllib.request.Request(
                "http://localhost:11434/api/embeddings",
                data=payload,
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=2) as resp:
                body = json.loads(resp.read().decode("utf-8"))
                embedding = body.get("embedding")
                if isinstance(embedding, list) and embedding:
                    return [float(x) for x in embedding]
        except Exception:
            pass

        return self._fallback_tfidf_vector(text)

    def _chunk_text(self, text: str, max_words: int = 500) -> list[str]:
        """Split text into chunks of roughly max_words words."""
        words = text.split()
        if not words:
            return []
        return [
            " ".join(words[i : i + max_words])
            for i in range(0, len(words), max_words)
        ]

    def embed_text_content(self, source_id: str, content: str, project_id: str = "") -> dict:
        """Chunk raw text, compute embeddings, and persist into SQLite."""
        import datetime
        import json

        chunks = self._chunk_text(content, max_words=500)
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        rows = []
        for chunk in chunks:
            vec = self.embed_text(chunk)
            rows.append((source_id, project_id, chunk, json.dumps(vec), now))

        with self._get_connection() as conn:
            conn.execute(
                "DELETE FROM embeddings WHERE source_id = ? AND project_id = ?",
                (source_id, project_id),
            )
            if rows:
                conn.executemany(
                    """
                    INSERT INTO embeddings (source_id, project_id, chunk_text, embedding_json, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    rows,
                )
            conn.commit()
        return {"chunks_embedded": len(rows), "source_id": source_id}

    def embed_document(self, path: str, project_id: str = "") -> dict:
        """Read a file (supporting PDF/DOCX via au_document_parser), chunk, embed, and store."""
        import os

        resolved_path = os.path.abspath(os.path.expanduser(path))
        content = ""
        try:
            import au_document_parser

            parsed = au_document_parser.parse_document_layout(resolved_path)
            if parsed:
                content = "\n\n".join(c.get("content", "") for c in parsed if c.get("content"))
        except Exception:
            pass

        if not content:
            with open(resolved_path, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()

        res = self.embed_text_content(resolved_path, content, project_id=project_id)
        return {"chunks_embedded": res["chunks_embedded"], "path": resolved_path}

    def cosine_similarity(self, a: list, b: list) -> float:
        """Compute pure-Python cosine similarity between two numeric vectors."""
        import math

        if not a or not b or len(a) != len(b):
            return 0.0

        dot = 0.0
        norm_a_sq = 0.0
        norm_b_sq = 0.0
        for x, y in zip(a, b):
            fx = float(x)
            fy = float(y)
            dot += fx * fy
            norm_a_sq += fx * fx
            norm_b_sq += fy * fy

        if norm_a_sq <= 0.0 or norm_b_sq <= 0.0:
            return 0.0

        sim = dot / (math.sqrt(norm_a_sq) * math.sqrt(norm_b_sq))
        if sim > 1.0:
            return 1.0
        if sim < -1.0:
            return -1.0
        return sim

    def semantic_search(self, query: str, project_id: str = "", top_k: int = 5) -> list[dict]:
        """Embed query and return top_k stored chunks ranked by cosine similarity."""
        import json

        if not query or not query.strip() or top_k <= 0:
            return []

        query_vec = self.embed_text(query)

        with self._get_connection() as conn:
            if project_id:
                cursor = conn.execute(
                    "SELECT source_id, chunk_text, embedding_json FROM embeddings WHERE project_id = ?",
                    (project_id,),
                )
            else:
                cursor = conn.execute(
                    "SELECT source_id, chunk_text, embedding_json FROM embeddings"
                )
            records = cursor.fetchall()

        scored = []
        for source_id, chunk_text, embedding_json in records:
            try:
                stored_vec = json.loads(embedding_json)
            except Exception:
                continue
            similarity = self.cosine_similarity(query_vec, stored_vec)
            scored.append(
                {
                    "text": chunk_text,
                    "similarity": float(similarity),
                    "source_id": source_id,
                }
            )

        scored.sort(key=lambda item: item["similarity"], reverse=True)
        return scored[:top_k]
