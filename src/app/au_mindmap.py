#!/usr/bin/env python3
class AUMindMapGenerator:
    """Interactive HTML5 SVG mind map generator for AU offline AI assistant."""

    BRANCH_COLORS = [
        "#38bdf8",
        "#a78bfa",
        "#34d399",
        "#fbbf24",
        "#fb7185",
        "#818cf8",
        "#2dd4bf",
        "#fb923c",
    ]

    def __init__(self, db_path: str = None, output_dir: str = None):
        """Initialize the mind map generator, database, and output directory."""
        import os

        self.db_path = os.path.expanduser(db_path or "~/.offline-ai/au_mindmap.db")
        self.output_dir = os.path.expanduser(
            output_dir or "~/Documents/AU_Notes/Visuals"
        )

        db_parent = os.path.dirname(self.db_path)
        if db_parent:
            os.makedirs(db_parent, exist_ok=True)
        os.makedirs(self.output_dir, exist_ok=True)

        self._init_db()

    def _init_db(self):
        """Create the SQLite schema for storing generated mind maps."""
        import sqlite3

        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS mindmaps (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    topic TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    source_path TEXT,
                    html_path TEXT NOT NULL,
                    nodes_count INTEGER NOT NULL,
                    structure_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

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

    def generate(self, topic: str, subtopics: list = None) -> dict:
        """Generate an interactive HTML5 SVG mind map for a topic."""
        clean_topic = self._clean_label(str(topic)) if topic is not None else ""
        if not clean_topic:
            return {
                "success": False,
                "html_path": "",
                "nodes_count": 0,
                "topic": "",
                "error": "Topic must not be empty.",
            }

        if subtopics is not None:
            branches = self._normalize_subtopics(subtopics)
        else:
            prompt = (
                f"Create a clear, structured mind map for the topic: '{clean_topic}'.\n"
                "Return ONLY valid JSON with this exact schema:\n"
                '{"branches": [{"label": "Branch Name", "children": ['
                '{"label": "Subtopic", "children": ["Detail 1", "Detail 2"]}'
                "]}]}\n"
                "Include 5 to 7 main branches, each with 2 to 4 concise subtopics."
            )
            response = self._query_brain(prompt)
            branches = self._parse_brain_response(response, clean_topic)

        if not branches:
            branches = self._default_branches(clean_topic)

        tree = self._build_tree(clean_topic, branches)
        return self._finalize_mindmap(tree, source_type="topic", source_path=None)

    def from_study_guide(self, guide_path: str) -> dict:
        """Parse a markdown study guide file and convert headings/bullets into a mind map."""
        import os

        if not guide_path or not str(guide_path).strip():
            return {
                "success": False,
                "html_path": "",
                "nodes_count": 0,
                "topic": "",
                "error": "Study guide path is required.",
            }

        resolved_path = os.path.abspath(os.path.expanduser(str(guide_path)))
        if not os.path.isfile(resolved_path):
            return {
                "success": False,
                "html_path": "",
                "nodes_count": 0,
                "topic": "",
                "error": f"Study guide not found: {resolved_path}",
            }

        try:
            with open(resolved_path, "r", encoding="utf-8") as fh:
                content = fh.read()
        except OSError as exc:
            return {
                "success": False,
                "html_path": "",
                "nodes_count": 0,
                "topic": "",
                "error": f"Unable to read study guide: {exc}",
            }

        stem = os.path.splitext(os.path.basename(resolved_path))[0]
        default_title = self._clean_label(stem.replace("_", " ").replace("-", " ")) or "Study Guide"
        topic, branches = self._parse_markdown_outline(content, default_title)
        if not branches:
            branches = self._default_branches(topic)

        tree = self._build_tree(topic, branches)
        return self._finalize_mindmap(
            tree, source_type="study_guide", source_path=resolved_path
        )

    def from_text(self, text: str, title: str = "Mind Map") -> dict:
        """Parse structured text into mind map nodes and generate an HTML5 mind map."""
        clean_title = self._clean_label(str(title)) if title is not None else ""
        if not clean_title:
            clean_title = "Mind Map"

        raw_text = str(text or "").strip()
        if not raw_text:
            return {
                "success": False,
                "html_path": "",
                "nodes_count": 0,
                "topic": clean_title,
                "error": "Input text must not be empty.",
            }

        branches = self._parse_structured_lines(raw_text)
        if not branches:
            branches = self._default_branches(clean_title)

        tree = self._build_tree(clean_title, branches)
        return self._finalize_mindmap(tree, source_type="text", source_path=None)

    def list_mindmaps(self, limit: int = 50) -> list:
        """Return recently generated mind map records from SQLite."""
        import sqlite3

        safe_limit = max(1, int(limit))
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                """
                SELECT id, topic, source_type, source_path, html_path, nodes_count, created_at
                FROM mindmaps
                ORDER BY id DESC
                LIMIT ?
                """,
                (safe_limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_mindmap(self, mindmap_id: int) -> dict:
        """Fetch a single persisted mind map record including its JSON tree."""
        import json
        import sqlite3

        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                """
                SELECT id, topic, source_type, source_path, html_path,
                       nodes_count, structure_json, created_at
                FROM mindmaps
                WHERE id = ?
                """,
                (int(mindmap_id),),
            ).fetchone()
        if row is None:
            return {}
        record = dict(row)
        try:
            record["structure"] = json.loads(record.pop("structure_json", "{}"))
        except (ValueError, TypeError):
            record["structure"] = {}
        return record

    def _finalize_mindmap(self, tree: dict, source_type: str, source_path: str = None) -> dict:
        """Write the HTML5 mind map file, persist metadata to SQLite, and return result."""
        import datetime
        import os

        topic = tree["label"]
        nodes_count = self._count_nodes(tree)
        safe_topic = self._sanitize_filename(topic)
        now = datetime.datetime.now()
        timestamp = now.strftime("%Y%m%d_%H%M%S")
        filename = f"MindMap_{safe_topic}_{timestamp}.html"
        html_path = os.path.join(self.output_dir, filename)

        if os.path.exists(html_path):
            filename = f"MindMap_{safe_topic}_{timestamp}_{now.strftime('%f')}.html"
            html_path = os.path.join(self.output_dir, filename)

        html_content = self._render_html(tree, nodes_count)
        try:
            os.makedirs(self.output_dir, exist_ok=True)
            with open(html_path, "w", encoding="utf-8") as fh:
                fh.write(html_content)
        except OSError as exc:
            return {
                "success": False,
                "html_path": "",
                "nodes_count": nodes_count,
                "topic": topic,
                "error": f"Failed to write HTML file: {exc}",
            }

        self._save_record(
            topic=topic,
            source_type=source_type,
            source_path=source_path,
            html_path=html_path,
            nodes_count=nodes_count,
            tree=tree,
            created_at=now.isoformat(timespec="seconds"),
        )

        return {
            "success": True,
            "html_path": html_path,
            "nodes_count": nodes_count,
            "topic": topic,
        }

    def _save_record(
        self,
        topic: str,
        source_type: str,
        source_path: str,
        html_path: str,
        nodes_count: int,
        tree: dict,
        created_at: str,
    ):
        """Insert a generated mind map record into SQLite."""
        import json
        import sqlite3

        structure_json = json.dumps(tree, ensure_ascii=False)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO mindmaps (
                    topic, source_type, source_path, html_path,
                    nodes_count, structure_json, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    topic,
                    source_type,
                    source_path,
                    html_path,
                    nodes_count,
                    structure_json,
                    created_at,
                ),
            )
            conn.commit()

    def _build_tree(self, topic: str, branches: list) -> dict:
        """Construct a normalized root tree with node IDs, depths, and branch colors."""
        tree = {
            "id": "node-0",
            "label": self._clean_label(topic) or "Mind Map",
            "depth": 0,
            "color": "#38bdf8",
            "children": list(branches),
        }
        counter = [1]
        for idx, branch in enumerate(tree["children"]):
            color = self.BRANCH_COLORS[idx % len(self.BRANCH_COLORS)]
            self._assign_ids_and_colors(branch, counter, depth=1, branch_color=color)
        return tree

    def _assign_ids_and_colors(
        self, node: dict, counter: list, depth: int, branch_color: str
    ):
        """Recursively assign sequential IDs, depths, and inherited branch colors."""
        node["id"] = f"node-{counter[0]}"
        counter[0] += 1
        node["depth"] = depth
        node["color"] = branch_color
        children = node.get("children") or []
        normalized_children = []
        for child in children:
            if isinstance(child, dict):
                child_copy = {
                    "label": self._clean_label(str(child.get("label", ""))) or "Item",
                    "children": list(child.get("children") or []),
                }
            else:
                label = self._clean_label(str(child))
                if not label:
                    continue
                child_copy = {"label": label, "children": []}
            self._assign_ids_and_colors(
                child_copy, counter, depth=depth + 1, branch_color=branch_color
            )
            normalized_children.append(child_copy)
        node["children"] = normalized_children

    def _count_nodes(self, node: dict) -> int:
        """Count total nodes in the mind map tree including the root."""
        total = 1
        for child in node.get("children") or []:
            total += self._count_nodes(child)
        return total

    def _normalize_subtopics(self, subtopics: list) -> list:
        """Convert flexible Python list/dict/tuple subtopics into canonical node dicts."""
        if not isinstance(subtopics, (list, tuple)):
            subtopics = [subtopics]

        nodes = []
        for item in subtopics:
            if isinstance(item, dict):
                label = None
                raw_children = None
                for key in ("label", "title", "name", "topic", "text"):
                    if key in item and item[key] is not None:
                        label = self._clean_label(str(item[key]))
                        break
                for key in ("children", "subtopics", "items", "details", "nodes", "points"):
                    if key in item and item[key] is not None:
                        raw_children = item[key]
                        break

                if label is not None:
                    children = (
                        self._normalize_subtopics(raw_children)
                        if raw_children is not None
                        else []
                    )
                    if label:
                        nodes.append({"label": label, "children": children})
                else:
                    for key, val in item.items():
                        k_label = self._clean_label(str(key))
                        if not k_label:
                            continue
                        if isinstance(val, (list, tuple, dict)):
                            children = self._normalize_subtopics(
                                [val] if isinstance(val, dict) else val
                            )
                        elif val is not None and str(val).strip():
                            children = [
                                {
                                    "label": self._clean_label(str(val)),
                                    "children": [],
                                }
                            ]
                        else:
                            children = []
                        nodes.append({"label": k_label, "children": children})
            elif isinstance(item, (list, tuple)):
                if not item:
                    continue
                first = self._clean_label(str(item[0]))
                if not first:
                    continue
                rest = item[1] if len(item) == 2 and isinstance(item[1], (list, tuple)) else list(item[1:])
                nodes.append(
                    {"label": first, "children": self._normalize_subtopics(rest)}
                )
            else:
                label = self._clean_label(str(item))
                if label:
                    nodes.append({"label": label, "children": []})
        return nodes

    def _parse_brain_response(self, response: str, topic: str) -> list:
        """Parse LLM JSON or structured outline response into mind map branches."""
        import json
        import re

        if not response or response.strip() == "Brain unavailable":
            return self._default_branches(topic)

        text = response.strip()
        fenced = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, re.IGNORECASE)
        candidate = fenced.group(1).strip() if fenced else text

        parsed = None
        for attempt in (candidate,):
            try:
                parsed = json.loads(attempt)
                break
            except (ValueError, TypeError):
                pass

        if parsed is None:
            brace_match = re.search(r"(\{[\s\S]*\}|\[[\s\S]*\])", candidate)
            if brace_match:
                try:
                    parsed = json.loads(brace_match.group(1))
                except (ValueError, TypeError):
                    parsed = None

        if isinstance(parsed, dict):
            for key in ("branches", "subtopics", "children", "nodes", "topics"):
                if key in parsed and isinstance(parsed[key], list):
                    branches = self._normalize_subtopics(parsed[key])
                    if branches:
                        return branches
            branches = self._normalize_subtopics([parsed])
            if branches:
                return branches
        elif isinstance(parsed, list):
            branches = self._normalize_subtopics(parsed)
            if branches:
                return branches

        outline_branches = self._parse_structured_lines(text)
        if outline_branches:
            return outline_branches

        return self._default_branches(topic)

    def _default_branches(self, topic: str) -> list:
        """Provide a clean fallback mind map structure when LLM output is unavailable."""
        return [
            {
                "label": "Core Concepts",
                "children": [
                    {"label": f"Definition of {topic}", "children": []},
                    {"label": "Key Principles", "children": []},
                    {"label": "Terminology", "children": []},
                ],
            },
            {
                "label": "Key Components",
                "children": [
                    {"label": "Building Blocks", "children": []},
                    {"label": "Workflow & Structure", "children": []},
                    {"label": "Dependencies", "children": []},
                ],
            },
            {
                "label": "Applications",
                "children": [
                    {"label": "Real-World Use Cases", "children": []},
                    {"label": "Examples", "children": []},
                ],
            },
            {
                "label": "Best Practices",
                "children": [
                    {"label": "Common Pitfalls", "children": []},
                    {"label": "Optimization Tips", "children": []},
                ],
            },
            {
                "label": "Next Steps",
                "children": [
                    {"label": "Practice Exercises", "children": []},
                    {"label": "Open Questions", "children": []},
                ],
            },
        ]

    def _parse_markdown_outline(self, content: str, default_title: str) -> tuple:
        """Convert markdown headings and nested bullet lists into (topic, branches)."""
        import re

        lines = content.splitlines()
        topic = default_title
        h1_consumed = False
        root = {"label": topic, "children": []}
        heading_stack = [(0, root)]
        list_stack = []
        in_code_block = False

        heading_re = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
        bullet_re = re.compile(r"^([ \t]*)(?:[-*+•]|(\d+)[.)])\s+(.+)$")

        for raw_line in lines:
            stripped = raw_line.strip()
            if stripped.startswith("```"):
                in_code_block = not in_code_block
                continue
            if in_code_block or not stripped:
                continue
            if re.match(r"^[-*_]{3,}$", stripped):
                continue

            h_match = heading_re.match(raw_line)
            if h_match:
                level = len(h_match.group(1))
                label = self._clean_label(h_match.group(2))
                if not label:
                    continue

                if level == 1 and not h1_consumed and not root["children"]:
                    topic = label
                    root["label"] = label
                    h1_consumed = True
                    heading_stack = [(1, root)]
                    list_stack = []
                    continue

                while len(heading_stack) > 1 and heading_stack[-1][0] >= level:
                    heading_stack.pop()

                node = {"label": label, "children": []}
                heading_stack[-1][1]["children"].append(node)
                heading_stack.append((level, node))
                list_stack = []
                continue

            b_match = bullet_re.match(raw_line)
            if b_match:
                indent_str = b_match.group(1).replace("\t", "    ")
                indent = len(indent_str)
                label = self._clean_label(b_match.group(3))
                if not label:
                    continue

                while list_stack and list_stack[-1][0] >= indent:
                    list_stack.pop()

                parent = list_stack[-1][1] if list_stack else heading_stack[-1][1]
                node = {"label": label, "children": []}
                parent["children"].append(node)
                list_stack.append((indent, node))
                continue

            if ":" in stripped and len(stripped) <= 140:
                left, right = stripped.split(":", 1)
                left_clean = self._clean_label(left)
                right_clean = self._clean_label(right)
                if left_clean and right_clean:
                    parent = list_stack[-1][1] if list_stack else heading_stack[-1][1]
                    node = {"label": left_clean, "children": []}
                    parts = [
                        self._clean_label(p)
                        for p in right_clean.split(",")
                        if self._clean_label(p)
                    ]
                    if len(parts) > 1:
                        node["children"] = [{"label": p, "children": []} for p in parts]
                    else:
                        node["children"] = [{"label": right_clean, "children": []}]
                    parent["children"].append(node)
                    continue

            clean_text = self._clean_label(stripped)
            if clean_text and len(clean_text) <= 120:
                parent = list_stack[-1][1] if list_stack else heading_stack[-1][1]
                parent["children"].append({"label": clean_text, "children": []})

        return topic, root["children"]

    def _parse_structured_lines(self, text: str) -> list:
        """Parse headings, indented outlines, bullets, or paragraphs into tree branches."""
        import re

        lines = text.splitlines()
        has_markdown_headings = any(
            re.match(r"^#{1,6}\s+\S+", line.strip()) for line in lines
        )
        if has_markdown_headings:
            _, branches = self._parse_markdown_outline(text, "Mind Map")
            if branches:
                return branches

        root_nodes = []
        stack = []
        bullet_re = re.compile(r"^([ \t]*)(?:[-*+•]|(\d+)[.)])\s+(.+)$")
        indent_re = re.compile(r"^([ \t]*)(.+)$")
        in_code_block = False

        for raw_line in lines:
            stripped = raw_line.strip()
            if stripped.startswith("```"):
                in_code_block = not in_code_block
                continue
            if in_code_block or not stripped:
                continue
            if re.match(r"^[-*_]{3,}$", stripped):
                continue

            b_match = bullet_re.match(raw_line)
            if b_match:
                indent = len(b_match.group(1).replace("\t", "    "))
                content = b_match.group(3)
            else:
                i_match = indent_re.match(raw_line)
                if not i_match:
                    continue
                indent = len(i_match.group(1).replace("\t", "    "))
                content = i_match.group(2)

            if ":" in content and not content.endswith(":"):
                left, right = content.split(":", 1)
                left_clean = self._clean_label(left)
                right_clean = self._clean_label(right)
                if left_clean and right_clean and len(left_clean) <= 50:
                    parts = [
                        self._clean_label(p)
                        for p in right_clean.split(",")
                        if self._clean_label(p)
                    ]
                    children = [{"label": p, "children": []} for p in parts]
                    node = {"label": left_clean, "children": children}
                else:
                    label = self._clean_label(content)
                    if not label:
                        continue
                    node = {"label": label, "children": []}
            else:
                label = self._clean_label(content.rstrip(":"))
                if not label:
                    continue
                node = {"label": label, "children": []}

            while stack and stack[-1][0] >= indent:
                stack.pop()

            if stack:
                stack[-1][1]["children"].append(node)
            else:
                root_nodes.append(node)
            stack.append((indent, node))

        if len(root_nodes) == 1 and len(root_nodes[0]["children"]) >= 2:
            return root_nodes[0]["children"]

        if root_nodes:
            return root_nodes

        sentences = [
            self._clean_label(s)
            for s in re.split(r"(?<=[.!?])\s+", text.strip())
            if self._clean_label(s)
        ]
        return [{"label": s, "children": []} for s in sentences[:8]]

    def _clean_label(self, text: str) -> str:
        """Strip markdown formatting noise and normalize whitespace in node labels."""
        import re

        if not text:
            return ""
        cleaned = text.strip()
        cleaned = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", cleaned)
        cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
        cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
        cleaned = re.sub(r"(\*\*|__)(.*?)\1", r"\2", cleaned)
        cleaned = re.sub(r"(?<!\w)(\*|_)(.*?)\1(?!\w)", r"\2", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        return cleaned

    def _sanitize_filename(self, name: str) -> str:
        """Produce a safe filesystem token from a topic string."""
        import re

        sanitized = re.sub(r"[^A-Za-z0-9_-]+", "_", name.strip())
        sanitized = re.sub(r"_+", "_", sanitized).strip("_-")
        return (sanitized[:48] or "MindMap")

    def _render_html(self, tree: dict, nodes_count: int) -> str:
        """Render the complete self-contained dark-mode interactive HTML5 SVG mind map."""
        import html
        import json

        escaped_title = html.escape(tree["label"])
        tree_json = json.dumps(tree, ensure_ascii=False).replace("</", "<\\/")
        branch_count = len(tree.get("children") or [])

        return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{escaped_title} — Mind Map</title>
  <style>
    :root {{
      --bg-primary: #090d16;
      --bg-secondary: #111827;
      --bg-elevated: rgba(17, 24, 39, 0.86);
      --border-subtle: rgba(148, 163, 184, 0.18);
      --text-primary: #f1f5f9;
      --text-secondary: #94a3b8;
      --accent: #38bdf8;
    }}

    * {{
      box-sizing: border-box;
      margin: 0;
      padding: 0;
    }}

    html, body {{
      width: 100%;
      height: 100%;
      overflow: hidden;
      background: radial-gradient(circle at 50% 45%, #131c31 0%, #090d16 70%, #05080f 100%);
      color: var(--text-primary);
      font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", Roboto, sans-serif;
      user-select: none;
      -webkit-font-smoothing: antialiased;
    }}

    #canvas-wrap {{
      position: relative;
      width: 100vw;
      height: 100vh;
      background-image: radial-gradient(rgba(148, 163, 184, 0.14) 1px, transparent 1px);
      background-size: 28px 28px;
    }}

    #mindmap-svg {{
      width: 100%;
      height: 100%;
      display: block;
      cursor: grab;
      touch-action: none;
    }}

    #mindmap-svg.dragging {{
      cursor: grabbing;
    }}

    .hud-panel {{
      position: fixed;
      z-index: 20;
      display: flex;
      align-items: center;
      gap: 10px;
      padding: 10px 14px;
      background: var(--bg-elevated);
      backdrop-filter: blur(12px);
      -webkit-backdrop-filter: blur(12px);
      border: 1px solid var(--border-subtle);
      border-radius: 12px;
      box-shadow: 0 12px 32px rgba(0, 0, 0, 0.45);
    }}

    #hud-top-left {{
      top: 16px;
      left: 16px;
      max-width: min(46vw, 520px);
    }}

    #hud-title {{
      font-size: 14px;
      font-weight: 600;
      color: var(--text-primary);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }}

    #hud-meta {{
      font-size: 12px;
      color: var(--text-secondary);
      white-space: nowrap;
      padding-left: 10px;
      border-left: 1px solid var(--border-subtle);
    }}

    #hud-top-right {{
      top: 16px;
      right: 16px;
      flex-wrap: wrap;
    }}

    #search-input {{
      width: 170px;
      padding: 6px 10px;
      border-radius: 8px;
      border: 1px solid var(--border-subtle);
      background: rgba(15, 23, 42, 0.9);
      color: var(--text-primary);
      font-size: 12px;
      outline: none;
      transition: border-color 0.18s ease;
    }}

    #search-input:focus {{
      border-color: var(--accent);
    }}

    .hud-btn {{
      padding: 6px 10px;
      border-radius: 8px;
      border: 1px solid var(--border-subtle);
      background: rgba(30, 41, 59, 0.72);
      color: var(--text-primary);
      font-size: 12px;
      font-weight: 500;
      cursor: pointer;
      transition: background 0.15s ease, border-color 0.15s ease, transform 0.1s ease;
    }}

    .hud-btn:hover {{
      background: rgba(51, 65, 85, 0.9);
      border-color: rgba(148, 163, 184, 0.38);
    }}

    .hud-btn:active {{
      transform: scale(0.97);
    }}

    #hud-bottom-left {{
      bottom: 16px;
      left: 16px;
      padding: 7px 12px;
      font-size: 11.5px;
      color: var(--text-secondary);
    }}

    #tooltip {{
      position: fixed;
      z-index: 30;
      pointer-events: none;
      max-width: 320px;
      padding: 8px 11px;
      border-radius: 9px;
      background: rgba(15, 23, 42, 0.96);
      border: 1px solid rgba(148, 163, 184, 0.28);
      color: var(--text-primary);
      font-size: 12.5px;
      line-height: 1.4;
      box-shadow: 0 10px 26px rgba(0, 0, 0, 0.55);
      opacity: 0;
      transform: translateY(4px);
      transition: opacity 0.14s ease, transform 0.14s ease;
    }}

    #tooltip.visible {{
      opacity: 1;
      transform: translateY(0);
    }}

    .mm-edge {{
      fill: none;
      stroke-linecap: round;
      transition: opacity 0.2s ease, stroke-width 0.2s ease;
    }}

    .mm-node {{
      cursor: pointer;
      transition: opacity 0.2s ease;
    }}

    .mm-node rect.node-box {{
      transition: filter 0.18s ease, stroke-width 0.18s ease, fill 0.18s ease;
    }}

    .mm-node:hover rect.node-box {{
      filter: url(#node-glow);
      stroke-width: 2.6;
    }}

    .mm-node.dimmed, .mm-edge.dimmed {{
      opacity: 0.18;
    }}

    .mm-node.highlighted rect.node-box {{
      stroke-width: 2.8;
      filter: url(#node-glow);
    }}

    .mm-edge.highlighted {{
      opacity: 1;
      stroke-width: 3.6;
    }}

    .mm-node.search-hit rect.node-box {{
      stroke: #fde047 !important;
      stroke-width: 3 !important;
      filter: url(#node-glow);
    }}
  </style>
</head>
<body>
  <div id="canvas-wrap">
    <div id="hud-top-left" class="hud-panel">
      <div id="hud-title">{escaped_title}</div>
      <div id="hud-meta">{branch_count} branches &middot; {nodes_count} nodes</div>
    </div>

    <div id="hud-top-right" class="hud-panel">
      <input id="search-input" type="search" placeholder="Filter nodes..." aria-label="Filter nodes" />
      <button class="hud-btn" id="btn-expand-all" type="button">Expand All</button>
      <button class="hud-btn" id="btn-collapse-all" type="button">Collapse All</button>
      <button class="hud-btn" id="btn-zoom-in" type="button" title="Zoom In">+</button>
      <button class="hud-btn" id="btn-zoom-out" type="button" title="Zoom Out">&minus;</button>
      <button class="hud-btn" id="btn-fit" type="button">Reset View</button>
    </div>

    <div id="hud-bottom-left" class="hud-panel">
      Click any branch to expand/collapse &bull; Drag to pan &bull; Scroll to zoom
    </div>

    <div id="tooltip"></div>

    <svg id="mindmap-svg" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <linearGradient id="center-grad" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stop-color="#0ea5e9" />
          <stop offset="100%" stop-color="#6366f1" />
        </linearGradient>
        <filter id="center-glow" x="-35%" y="-35%" width="170%" height="170%">
          <feDropShadow dx="0" dy="0" stdDeviation="8" flood-color="#38bdf8" flood-opacity="0.45" />
        </filter>
        <filter id="node-glow" x="-25%" y="-25%" width="150%" height="150%">
          <feDropShadow dx="0" dy="4" stdDeviation="6" flood-color="#000000" flood-opacity="0.55" />
        </filter>
      </defs>
      <g id="viewport">
        <g id="edges-layer"></g>
        <g id="nodes-layer"></g>
      </g>
    </svg>
  </div>

  <script id="mindmap-data" type="application/json">{tree_json}</script>
  <script>
    (function () {{
      const SVG_NS = "http://www.w3.org/2000/svg";
      const dataEl = document.getElementById("mindmap-data");
      const rootData = JSON.parse(dataEl.textContent);

      const svg = document.getElementById("mindmap-svg");
      const viewport = document.getElementById("viewport");
      const edgesLayer = document.getElementById("edges-layer");
      const nodesLayer = document.getElementById("nodes-layer");
      const tooltip = document.getElementById("tooltip");
      const searchInput = document.getElementById("search-input");

      const state = {{
        panX: window.innerWidth / 2,
        panY: window.innerHeight / 2,
        scale: 1,
        dragging: false,
        dragMoved: false,
        dragStartX: 0,
        dragStartY: 0,
        originPanX: 0,
        originPanY: 0,
        searchQuery: "",
        hoveredId: null
      }};

      const nodeMap = new Map();
      const parentMap = new Map();

      function indexTree(node, parent) {{
        nodeMap.set(node.id, node);
        if (parent) {{
          parentMap.set(node.id, parent.id);
        }}
        if (typeof node._collapsed !== "boolean") {{
          node._collapsed = false;
        }}
        (node.children || []).forEach(function (child) {{
          indexTree(child, node);
        }});
      }}
      indexTree(rootData, null);

      function wrapLabel(text, maxChars, maxLines) {{
        const words = String(text || "").split(/\\s+/).filter(Boolean);
        if (!words.length) return [""];
        const lines = [];
        let current = "";
        for (let i = 0; i < words.length; i++) {{
          const word = words[i];
          const candidate = current ? current + " " + word : word;
          if (candidate.length <= maxChars) {{
            current = candidate;
          }} else {{
            if (current) {{
              lines.push(current);
              current = word.length > maxChars ? word.slice(0, maxChars - 1) + "…" : word;
            }} else {{
              lines.push(word.slice(0, maxChars - 1) + "…");
              current = "";
            }}
            if (lines.length === maxLines - 1 && i < words.length - 1) {{
              const rest = [current].concat(words.slice(i + 1)).filter(Boolean).join(" ");
              lines.push(rest.length > maxChars ? rest.slice(0, maxChars - 1) + "…" : rest);
              current = "";
              break;
            }}
          }}
        }}
        if (current && lines.length < maxLines) {{
          lines.push(current);
        }}
        return lines;
      }}

      function measureBox(node) {{
        const isRoot = node.depth === 0;
        const maxChars = isRoot ? 24 : (node.depth === 1 ? 22 : 20);
        const maxLines = isRoot ? 3 : 2;
        const lines = wrapLabel(node.label, maxChars, maxLines);
        const longest = lines.reduce(function (m, l) {{ return Math.max(m, l.length); }}, 4);
        const charWidth = isRoot ? 8.5 : (node.depth === 1 ? 7.4 : 6.9);
        const padX = isRoot ? 30 : 22;
        const lineHeight = isRoot ? 20 : 17;
        const padY = isRoot ? 18 : 13;
        const width = Math.max(isRoot ? 150 : 96, Math.round(longest * charWidth + padX * 2));
        const height = Math.round(lines.length * lineHeight + padY * 2);
        return {{ lines: lines, width: width, height: height, lineHeight: lineHeight }};
      }}

      function visibleLeafWeight(node) {{
        const kids = (!node._collapsed && node.children) ? node.children : [];
        if (!kids.length) return 1;
        let sum = 0;
        for (let i = 0; i < kids.length; i++) {{
          sum += visibleLeafWeight(kids[i]);
        }}
        return Math.max(1, sum);
      }}

      function countDescendants(node) {{
        let total = 0;
        const kids = node.children || [];
        for (let i = 0; i < kids.length; i++) {{
          total += 1 + countDescendants(kids[i]);
        }}
        return total;
      }}

      function computeLayout() {{
        const positions = new Map();
        const edges = [];

        positions.set(rootData.id, {{
          node: rootData,
          x: 0,
          y: 0,
          angle: 0,
          radius: 0,
          box: measureBox(rootData)
        }});

        const branches = (!rootData._collapsed && rootData.children) ? rootData.children : [];
        const n = branches.length;
        if (!n) {{
          return {{ positions: positions, edges: edges }};
        }}

        const baseR1 = Math.max(235, n * 38);
        const equalStep = (Math.PI * 2) / n;
        const maxSector = n === 1 ? Math.PI * 0.9 : (n === 2 ? Math.PI * 0.85 : equalStep * 0.92);

        function layoutSubtree(node, parentId, angle, radius, sector) {{
          const box = measureBox(node);
          const x = Math.cos(angle) * radius;
          const y = Math.sin(angle) * radius;
          positions.set(node.id, {{
            node: node,
            x: x,
            y: y,
            angle: angle,
            radius: radius,
            box: box
          }});
          edges.push({{
            from: parentId,
            to: node.id,
            color: node.color || "#38bdf8",
            depth: node.depth
          }});

          const kids = (!node._collapsed && node.children) ? node.children : [];
          if (!kids.length) return;

          const totalWeight = kids.reduce(function (acc, c) {{
            return acc + visibleLeafWeight(c);
          }}, 0);

          const stepR = node.depth === 1 ? 200 : 170;
          const minArcNeeded = kids.length * 76;
          const safeSector = Math.max(sector, 0.35);
          const nextRadius = Math.max(radius + stepR, Math.round(minArcNeeded / safeSector));
          const startAngle = angle - sector / 2;
          let cursor = startAngle;

          for (let i = 0; i < kids.length; i++) {{
            const child = kids[i];
            const w = visibleLeafWeight(child);
            const childSector = (sector * w) / totalWeight;
            const childAngle = cursor + childSector / 2;
            layoutSubtree(child, node.id, childAngle, nextRadius, childSector * 0.9);
            cursor += childSector;
          }}
        }}

        for (let i = 0; i < n; i++) {{
          const branchAngle = -Math.PI / 2 + equalStep * i;
          layoutSubtree(branches[i], rootData.id, branchAngle, baseR1, maxSector);
        }}

        return {{ positions: positions, edges: edges }};
      }}

      function svgEl(tag, attrs) {{
        const el = document.createElementNS(SVG_NS, tag);
        if (attrs) {{
          Object.keys(attrs).forEach(function (k) {{
            el.setAttribute(k, String(attrs[k]));
          }});
        }}
        return el;
      }}

      function applyTransform() {{
        viewport.setAttribute(
          "transform",
          "translate(" + state.panX.toFixed(2) + "," + state.panY.toFixed(2) + ") scale(" + state.scale.toFixed(4) + ")"
        );
      }}

      function getRelatedSet(targetId) {{
        const relatedNodes = new Set();
        const relatedEdges = new Set();
        if (!targetId) return {{ nodes: relatedNodes, edges: relatedEdges }};

        let cur = targetId;
        while (cur) {{
          relatedNodes.add(cur);
          const p = parentMap.get(cur);
          if (p) {{
            relatedEdges.add(p + "->" + cur);
          }}
          cur = p;
        }}

        function collectDown(node) {{
          relatedNodes.add(node.id);
          if (node._collapsed) return;
          (node.children || []).forEach(function (c) {{
            relatedEdges.add(node.id + "->" + c.id);
            collectDown(c);
          }});
        }}
        const startNode = nodeMap.get(targetId);
        if (startNode) collectDown(startNode);
        return {{ nodes: relatedNodes, edges: relatedEdges }};
      }}

      function updateHoverClasses() {{
        const rel = getRelatedSet(state.hoveredId);
        const active = Boolean(state.hoveredId);

        nodesLayer.querySelectorAll(".mm-node").forEach(function (el) {{
          const id = el.getAttribute("data-id");
          el.classList.toggle("dimmed", active && !rel.nodes.has(id));
          el.classList.toggle("highlighted", active && rel.nodes.has(id));
        }});

        edgesLayer.querySelectorAll(".mm-edge").forEach(function (el) {{
          const key = el.getAttribute("data-edge");
          el.classList.toggle("dimmed", active && !rel.edges.has(key));
          el.classList.toggle("highlighted", active && rel.edges.has(key));
        }});
      }}

      function render() {{
        const layout = computeLayout();
        edgesLayer.innerHTML = "";
        nodesLayer.innerHTML = "";

        layout.edges.forEach(function (edge) {{
          const p1 = layout.positions.get(edge.from);
          const p2 = layout.positions.get(edge.to);
          if (!p1 || !p2) return;

          const midR = (p1.radius + p2.radius) / 2;
          const cx1 = p1.radius === 0 ? p2.x * 0.35 : Math.cos(p1.angle) * midR;
          const cy1 = p1.radius === 0 ? p2.y * 0.35 : Math.sin(p1.angle) * midR;
          const cx2 = Math.cos(p2.angle) * midR;
          const cy2 = Math.sin(p2.angle) * midR;

          const d = "M " + p1.x.toFixed(1) + " " + p1.y.toFixed(1) +
                    " C " + cx1.toFixed(1) + " " + cy1.toFixed(1) + ", " +
                    cx2.toFixed(1) + " " + cy2.toFixed(1) + ", " +
                    p2.x.toFixed(1) + " " + p2.y.toFixed(1);

          const strokeWidth = edge.depth === 1 ? 3 : (edge.depth === 2 ? 2.1 : 1.5);
          const path = svgEl("path", {{
            "class": "mm-edge",
            "data-edge": edge.from + "->" + edge.to,
            "d": d,
            "stroke": edge.color,
            "stroke-width": strokeWidth,
            "stroke-opacity": edge.depth === 1 ? "0.78" : "0.6"
          }});
          edgesLayer.appendChild(path);
        }});

        const query = state.searchQuery.trim().toLowerCase();

        layout.positions.forEach(function (pos) {{
          const node = pos.node;
          const isRoot = node.depth === 0;
          const hasChildren = (node.children || []).length > 0;
          const isHit = Boolean(query && node.label.toLowerCase().includes(query));

          const g = svgEl("g", {{
            "class": "mm-node" + (isHit ? " search-hit" : ""),
            "data-id": node.id,
            "transform": "translate(" + pos.x.toFixed(1) + "," + pos.y.toFixed(1) + ")"
          }});

          const w = pos.box.width;
          const h = pos.box.height;
          const rx = isRoot ? 20 : 12;

          const rect = svgEl("rect", {{
            "class": "node-box",
            "x": (-w / 2).toFixed(1),
            "y": (-h / 2).toFixed(1),
            "width": w,
            "height": h,
            "rx": rx,
            "ry": rx,
            "fill": isRoot ? "url(#center-grad)" : (node.depth === 1 ? "#151f33" : "#0f172a"),
            "stroke": isRoot ? "#bae6fd" : node.color,
            "stroke-width": isRoot ? 2.2 : (node.depth === 1 ? 2 : 1.4),
            "filter": isRoot ? "url(#center-glow)" : "none"
          }});
          g.appendChild(rect);

          const text = svgEl("text", {{
            "text-anchor": "middle",
            "fill": isRoot ? "#ffffff" : "#f1f5f9",
            "font-size": isRoot ? "15" : (node.depth === 1 ? "13" : "12"),
            "font-weight": isRoot ? "700" : (node.depth === 1 ? "600" : "500")
          }});

          const totalTextH = pos.box.lines.length * pos.box.lineHeight;
          const startY = -totalTextH / 2 + pos.box.lineHeight * 0.76;
          pos.box.lines.forEach(function (line, idx) {{
            const tspan = svgEl("tspan", {{
              "x": "0",
              "y": (startY + idx * pos.box.lineHeight).toFixed(1)
            }});
            tspan.textContent = line;
            text.appendChild(tspan);
          }});
          g.appendChild(text);

          if (hasChildren && !isRoot) {{
            const badgeX = w / 2 - 2;
            const badgeY = -h / 2 + 2;
            const badgeText = node._collapsed ? "+" + countDescendants(node) : "−";
            const badgeW = node._collapsed ? Math.max(20, badgeText.length * 7 + 8) : 18;
            const badgeRect = svgEl("rect", {{
              "x": (badgeX - badgeW / 2).toFixed(1),
              "y": (badgeY - 9).toFixed(1),
              "width": badgeW,
              "height": 18,
              "rx": 9,
              "fill": node._collapsed ? node.color : "#1e293b",
              "stroke": node.color,
              "stroke-width": 1.3
            }});
            const badgeLabel = svgEl("text", {{
              "x": badgeX.toFixed(1),
              "y": (badgeY + 4).toFixed(1),
              "text-anchor": "middle",
              "font-size": "11",
              "font-weight": "700",
              "fill": node._collapsed ? "#090d16" : "#e2e8f0"
            }});
            badgeLabel.textContent = badgeText;
            g.appendChild(badgeRect);
            g.appendChild(badgeLabel);
          }}

          g.addEventListener("pointerenter", function (ev) {{
            state.hoveredId = node.id;
            updateHoverClasses();
            const childInfo = hasChildren
              ? " (" + (node.children || []).length + " sub-branches" + (node._collapsed ? ", collapsed" : "") + ")"
              : "";
            tooltip.textContent = node.label + childInfo;
            tooltip.classList.add("visible");
            positionTooltip(ev);
          }});

          g.addEventListener("pointermove", positionTooltip);

          g.addEventListener("pointerleave", function () {{
            if (state.hoveredId === node.id) {{
              state.hoveredId = null;
              updateHoverClasses();
            }}
            tooltip.classList.remove("visible");
          }});

          g.addEventListener("click", function (ev) {{
            if (state.dragMoved) return;
            ev.stopPropagation();
            if (!hasChildren) return;
            node._collapsed = !node._collapsed;
            render();
            if (state.hoveredId === node.id) {{
              updateHoverClasses();
            }}
          }});

          nodesLayer.appendChild(g);
        }});

        applyTransform();
        updateHoverClasses();
        return layout;
      }}

      function positionTooltip(ev) {{
        const pad = 14;
        const maxX = window.innerWidth - 340;
        const maxY = window.innerHeight - 80;
        const left = Math.min(maxX, ev.clientX + pad);
        const top = Math.min(maxY, ev.clientY + pad);
        tooltip.style.left = left + "px";
        tooltip.style.top = top + "px";
      }}

      function fitToView() {{
        const layout = computeLayout();
        let minX = -160, maxX = 160, minY = -120, maxY = 120;
        layout.positions.forEach(function (pos) {{
          minX = Math.min(minX, pos.x - pos.box.width / 2 - 30);
          maxX = Math.max(maxX, pos.x + pos.box.width / 2 + 30);
          minY = Math.min(minY, pos.y - pos.box.height / 2 - 30);
          maxY = Math.max(maxY, pos.y + pos.box.height / 2 + 30);
        }});
        const contentW = Math.max(1, maxX - minX);
        const contentH = Math.max(1, maxY - minY);
        const padW = window.innerWidth * 0.86;
        const padH = window.innerHeight * 0.82;
        state.scale = Math.max(0.25, Math.min(1.15, Math.min(padW / contentW, padH / contentH)));
        const cx = (minX + maxX) / 2;
        const cy = (minY + maxY) / 2;
        state.panX = window.innerWidth / 2 - cx * state.scale;
        state.panY = window.innerHeight / 2 - cy * state.scale;
        applyTransform();
      }}

      function setAllCollapsed(node, collapsed) {{
        if (node.depth >= 1 && (node.children || []).length > 0) {{
          node._collapsed = collapsed;
        }}
        (node.children || []).forEach(function (child) {{
          setAllCollapsed(child, collapsed);
        }});
      }}

      function expandMatches(query) {{
        if (!query) return;
        const q = query.toLowerCase();
        function visit(node, ancestors) {{
          if (node.label.toLowerCase().includes(q)) {{
            ancestors.forEach(function (a) {{ a._collapsed = false; }});
          }}
          const nextAncestors = ancestors.concat([node]);
          (node.children || []).forEach(function (child) {{
            visit(child, nextAncestors);
          }});
        }}
        visit(rootData, []);
      }}

      svg.addEventListener("pointerdown", function (ev) {{
        if (ev.button !== 0) return;
        state.dragging = true;
        state.dragMoved = false;
        state.dragStartX = ev.clientX;
        state.dragStartY = ev.clientY;
        state.originPanX = state.panX;
        state.originPanY = state.panY;
        svg.classList.add("dragging");
      }});

      window.addEventListener("pointermove", function (ev) {{
        if (!state.dragging) return;
        const dx = ev.clientX - state.dragStartX;
        const dy = ev.clientY - state.dragStartY;
        if (Math.abs(dx) > 4 || Math.abs(dy) > 4) {{
          state.dragMoved = true;
        }}
        state.panX = state.originPanX + dx;
        state.panY = state.originPanY + dy;
        applyTransform();
      }});

      window.addEventListener("pointerup", function () {{
        if (!state.dragging) return;
        state.dragging = false;
        svg.classList.remove("dragging");
        setTimeout(function () {{ state.dragMoved = false; }}, 0);
      }});

      svg.addEventListener("wheel", function (ev) {{
        ev.preventDefault();
        const factor = ev.deltaY < 0 ? 1.1 : 0.91;
        const nextScale = Math.max(0.22, Math.min(2.8, state.scale * factor));
        const ratio = nextScale / state.scale;
        state.panX = ev.clientX - (ev.clientX - state.panX) * ratio;
        state.panY = ev.clientY - (ev.clientY - state.panY) * ratio;
        state.scale = nextScale;
        applyTransform();
      }}, {{ passive: false }});

      svg.addEventListener("dblclick", function (ev) {{
        if (ev.target === svg) {{
          fitToView();
        }}
      }});

      document.getElementById("btn-expand-all").addEventListener("click", function () {{
        setAllCollapsed(rootData, false);
        render();
        fitToView();
      }});

      document.getElementById("btn-collapse-all").addEventListener("click", function () {{
        setAllCollapsed(rootData, true);
        render();
        fitToView();
      }});

      document.getElementById("btn-zoom-in").addEventListener("click", function () {{
        const cx = window.innerWidth / 2;
        const cy = window.innerHeight / 2;
        const nextScale = Math.min(2.8, state.scale * 1.18);
        const ratio = nextScale / state.scale;
        state.panX = cx - (cx - state.panX) * ratio;
        state.panY = cy - (cy - state.panY) * ratio;
        state.scale = nextScale;
        applyTransform();
      }});

      document.getElementById("btn-zoom-out").addEventListener("click", function () {{
        const cx = window.innerWidth / 2;
        const cy = window.innerHeight / 2;
        const nextScale = Math.max(0.22, state.scale * 0.85);
        const ratio = nextScale / state.scale;
        state.panX = cx - (cx - state.panX) * ratio;
        state.panY = cy - (cy - state.panY) * ratio;
        state.scale = nextScale;
        applyTransform();
      }});

      document.getElementById("btn-fit").addEventListener("click", fitToView);

      searchInput.addEventListener("input", function () {{
        state.searchQuery = searchInput.value;
        expandMatches(state.searchQuery);
        render();
      }});

      window.addEventListener("resize", fitToView);

      render();
      fitToView();
    }})();
  </script>
</body>
</html>
"""
