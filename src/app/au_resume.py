#!/usr/bin/env python3
"""Offline AI Resume/CV builder with multiple print-friendly HTML and Markdown templates."""


class AUResumeBuilder:
    """Builds, persists, and updates Markdown and print-friendly A4 HTML resumes."""

    VALID_TEMPLATES = ("professional", "academic", "creative", "minimal")

    def __init__(self, db_path: str = None, output_dir: str = None):
        """Initialize database and output directories for generated resumes."""
        import os

        self.db_path = os.path.expanduser(db_path or "~/.offline-ai/resumes.db")
        self.output_dir = os.path.expanduser(output_dir or "~/Documents/AU_Notes/Resumes")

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

    def _get_conn(self):
        import sqlite3

        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        conn = self._get_conn()
        try:
            with conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS resumes (
                        id TEXT PRIMARY KEY,
                        name TEXT NOT NULL,
                        template TEXT NOT NULL,
                        details_json TEXT NOT NULL,
                        md_path TEXT NOT NULL,
                        html_path TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS resume_history (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        resume_id TEXT NOT NULL,
                        action TEXT NOT NULL,
                        section TEXT,
                        details_json TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    )
                    """
                )
        finally:
            conn.close()

    def _now_iso(self) -> str:
        from datetime import datetime

        return datetime.now().isoformat(timespec="seconds")

    def _slugify(self, text: str) -> str:
        import re

        cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", (text or "resume").strip()).strip("_")
        return (cleaned[:40] or "resume").lower()

    def _normalize_list(self, value) -> list:
        if not value:
            return []
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        if isinstance(value, (list, tuple)):
            return [str(item).strip() for item in value if str(item).strip()]
        return [str(value).strip()]

    def _normalize_details(self, details: dict) -> dict:
        raw = details if isinstance(details, dict) else {}

        experience = []
        for item in raw.get("experience") or []:
            if isinstance(item, dict):
                bullets = item.get("bullets") or []
                if isinstance(bullets, str):
                    bullets = [b.strip(" -*\t") for b in bullets.splitlines() if b.strip()]
                else:
                    bullets = [str(b).strip() for b in bullets if str(b).strip()]
                entry = {
                    "title": str(item.get("title") or "").strip(),
                    "company": str(item.get("company") or "").strip(),
                    "dates": str(item.get("dates") or "").strip(),
                    "bullets": bullets,
                }
                if any(entry.values()):
                    experience.append(entry)

        education = []
        for item in raw.get("education") or []:
            if isinstance(item, dict):
                entry = {
                    "degree": str(item.get("degree") or "").strip(),
                    "institution": str(item.get("institution") or "").strip(),
                    "dates": str(item.get("dates") or "").strip(),
                    "gpa": str(item.get("gpa") or "").strip(),
                }
                if any(entry.values()):
                    education.append(entry)

        projects = []
        for item in raw.get("projects") or []:
            if isinstance(item, dict):
                entry = {
                    "name": str(item.get("name") or "").strip(),
                    "description": str(item.get("description") or "").strip(),
                    "tech": self._normalize_list(item.get("tech")),
                }
                if entry["name"] or entry["description"] or entry["tech"]:
                    projects.append(entry)

        return {
            "name": str(raw.get("name") or "Candidate Name").strip(),
            "email": str(raw.get("email") or "").strip(),
            "phone": str(raw.get("phone") or "").strip(),
            "location": str(raw.get("location") or "").strip(),
            "summary": str(raw.get("summary") or "").strip(),
            "experience": experience,
            "education": education,
            "skills": self._normalize_list(raw.get("skills")),
            "projects": projects,
            "certifications": self._normalize_list(raw.get("certifications")),
        }

    def _encode_meta_comment(self, details: dict, template: str) -> str:
        import base64
        import json

        payload = json.dumps({"template": template, "details": details}, ensure_ascii=False)
        encoded = base64.b64encode(payload.encode("utf-8")).decode("ascii")
        return f"<!-- AU_RESUME_META_B64:{encoded} -->"

    def _extract_meta_from_file(self, path: str) -> tuple:
        import base64
        import json
        import re

        with open(path, "r", encoding="utf-8") as fh:
            text = fh.read()

        match = re.search(r"<!--\s*AU_RESUME_META_B64:([A-Za-z0-9+/=]+)\s*-->", text)
        if match:
            decoded = base64.b64decode(match.group(1).encode("ascii")).decode("utf-8")
            parsed = json.loads(decoded)
            return parsed.get("template", "professional"), self._normalize_details(parsed.get("details", {}))

        # Fallback: parse basic Markdown structure if file lacks embedded metadata
        lines = [line.rstrip() for line in text.splitlines()]
        details = {
            "name": "Candidate Name",
            "email": "",
            "phone": "",
            "location": "",
            "summary": "",
            "experience": [],
            "education": [],
            "skills": [],
            "projects": [],
            "certifications": [],
        }
        current_section = ""
        current_exp = None
        for line in lines:
            stripped = line.strip()
            if not stripped:
                continue
            if stripped.startswith("# ") and details["name"] == "Candidate Name":
                details["name"] = stripped[2:].strip()
                continue
            if stripped.startswith("## "):
                current_section = stripped[3:].strip().lower()
                current_exp = None
                continue
            if not current_section and ("@" in stripped or "|" in stripped):
                parts = [p.strip() for p in stripped.split("|")]
                for part in parts:
                    if "@" in part and not details["email"]:
                        details["email"] = part
                    elif any(ch.isdigit() for ch in part) and not details["phone"]:
                        details["phone"] = part
                    elif part and not details["location"]:
                        details["location"] = part
                continue
            if current_section == "summary":
                details["summary"] = (details["summary"] + " " + stripped).strip()
            elif current_section == "skills":
                clean = stripped.lstrip("-* ").strip()
                details["skills"].extend([s.strip() for s in clean.split(",") if s.strip()])
            elif current_section == "certifications":
                details["certifications"].append(stripped.lstrip("-* ").strip())
            elif current_section == "experience":
                if stripped.startswith("### "):
                    header = stripped[4:].strip()
                    title, company, dates = header, "", ""
                    if "|" in header:
                        left, dates = [x.strip() for x in header.split("|", 1)]
                    else:
                        left = header
                    if " — " in left:
                        title, company = [x.strip() for x in left.split(" — ", 1)]
                    elif " at " in left:
                        title, company = [x.strip() for x in left.split(" at ", 1)]
                    else:
                        title = left
                    current_exp = {"title": title, "company": company, "dates": dates, "bullets": []}
                    details["experience"].append(current_exp)
                elif stripped.startswith(("- ", "* ")) and current_exp is not None:
                    current_exp["bullets"].append(stripped[2:].strip())
        return "professional", self._normalize_details(details)

    def _render_markdown(self, details: dict, template: str) -> str:
        lines = [f"# {details['name']}"]
        contact_parts = [p for p in (details["email"], details["phone"], details["location"]) if p]
        if contact_parts:
            lines.append(" | ".join(contact_parts))
        lines.append("")

        def add_summary():
            if details["summary"]:
                lines.extend(["## Summary", details["summary"], ""])

        def add_experience():
            if details["experience"]:
                lines.append("## Experience")
                for exp in details["experience"]:
                    role = exp["title"] or "Role"
                    if exp["company"]:
                        role = f"{role} — {exp['company']}"
                    if exp["dates"]:
                        role = f"{role} | {exp['dates']}"
                    lines.append(f"### {role}")
                    for bullet in exp["bullets"]:
                        lines.append(f"- {bullet}")
                    lines.append("")

        def add_education():
            if details["education"]:
                lines.append("## Education")
                for edu in details["education"]:
                    heading = edu["degree"] or "Degree"
                    if edu["institution"]:
                        heading = f"{heading} — {edu['institution']}"
                    meta = []
                    if edu["dates"]:
                        meta.append(edu["dates"])
                    if edu["gpa"]:
                        meta.append(f"GPA: {edu['gpa']}")
                    if meta:
                        heading = f"{heading} ({' | '.join(meta)})"
                    lines.append(f"- **{heading}**")
                lines.append("")

        def add_projects():
            if details["projects"]:
                lines.append("## Projects")
                for proj in details["projects"]:
                    title = proj["name"] or "Project"
                    tech_str = f" _[{', '.join(proj['tech'])}]_" if proj["tech"] else ""
                    lines.append(f"### {title}{tech_str}")
                    if proj["description"]:
                        lines.append(proj["description"])
                    lines.append("")

        def add_skills():
            if details["skills"]:
                lines.extend(["## Skills", ", ".join(details["skills"]), ""])

        def add_certifications():
            if details["certifications"]:
                lines.append("## Certifications")
                for cert in details["certifications"]:
                    lines.append(f"- {cert}")
                lines.append("")

        add_summary()
        if template == "academic":
            add_education()
            add_experience()
            add_projects()
            add_skills()
            add_certifications()
        else:
            add_experience()
            add_projects()
            add_skills()
            add_education()
            add_certifications()

        lines.append(self._encode_meta_comment(details, template))
        return "\n".join(lines).strip() + "\n"

    def _template_css(self, template: str) -> str:
        themes = {
            "professional": {
                "font_body": "'SF Pro Text', -apple-system, BlinkMacSystemFont, 'Segoe UI', 'Helvetica Neue', Arial, sans-serif",
                "font_heading": "'SF Pro Display', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif",
                "accent_light": "#1e3a5f",
                "accent_soft_light": "#e8eef5",
                "accent_dark": "#60a5fa",
                "accent_soft_dark": "#1e293b",
                "extra": """
                    .resume-header { border-bottom: 2.5px solid var(--accent); padding-bottom: 14px; margin-bottom: 18px; }
                    .resume-name { font-size: 26pt; font-weight: 700; letter-spacing: -0.02em; color: var(--accent); }
                    .section-title { font-size: 10.5pt; font-weight: 700; text-transform: uppercase; letter-spacing: 0.08em; color: var(--accent); border-bottom: 1px solid var(--border); padding-bottom: 4px; margin-bottom: 10px; }
                """,
            },
            "academic": {
                "font_body": "'Charter', 'Georgia', 'Palatino Linotype', 'Book Antiqua', serif",
                "font_heading": "'Charter', 'Georgia', 'Palatino Linotype', serif",
                "accent_light": "#1f2937",
                "accent_soft_light": "#f3f4f6",
                "accent_dark": "#e5e7eb",
                "accent_soft_dark": "#1f2937",
                "extra": """
                    .resume-header { text-align: center; border-bottom: 3px double var(--border-strong); padding-bottom: 12px; margin-bottom: 18px; }
                    .resume-name { font-size: 24pt; font-weight: 700; letter-spacing: 0.02em; }
                    .contact-row { justify-content: center; }
                    .section-title { font-size: 11pt; font-weight: 700; font-variant: small-caps; letter-spacing: 0.06em; border-bottom: 1px solid var(--border-strong); padding-bottom: 3px; margin-bottom: 10px; }
                """,
            },
            "creative": {
                "font_body": "'Avenir Next', 'SF Pro Text', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif",
                "font_heading": "'Avenir Next', 'SF Pro Display', -apple-system, sans-serif",
                "accent_light": "#4f46e5",
                "accent_soft_light": "#eef2ff",
                "accent_dark": "#818cf8",
                "accent_soft_dark": "#1e1b4b",
                "extra": """
                    .resume-page { padding: 0; overflow: hidden; }
                    .top-accent-bar { height: 6px; background: linear-gradient(90deg, var(--accent), #0d9488); }
                    .creative-grid { display: grid; grid-template-columns: 32% 68%; min-height: calc(297mm - 6px); }
                    .creative-sidebar { background: var(--sidebar-bg); padding: 24px 20px; border-right: 1px solid var(--border); }
                    .creative-main { padding: 24px 26px; }
                    .resume-name { font-size: 22pt; font-weight: 800; letter-spacing: -0.025em; color: var(--accent); line-height: 1.15; }
                    .section-title { font-size: 10pt; font-weight: 700; text-transform: uppercase; letter-spacing: 0.09em; color: var(--accent); margin-bottom: 9px; display: flex; align-items: center; gap: 8px; }
                    .section-title::after { content: ''; flex: 1; height: 1px; background: var(--border); }
                    .creative-sidebar .contact-row { flex-direction: column; align-items: flex-start; gap: 5px; margin-top: 10px; }
                    .creative-sidebar .contact-sep { display: none; }
                    .creative-main .entry { border-left: 2px solid var(--accent-soft); padding-left: 12px; }
                    @media (max-width: 680px) {
                        .creative-grid { grid-template-columns: 1fr; }
                        .creative-sidebar { border-right: none; border-bottom: 1px solid var(--border); }
                    }
                """,
            },
            "minimal": {
                "font_body": "'Helvetica Neue', -apple-system, BlinkMacSystemFont, 'Segoe UI', Arial, sans-serif",
                "font_heading": "'Helvetica Neue', -apple-system, BlinkMacSystemFont, sans-serif",
                "accent_light": "#111827",
                "accent_soft_light": "#f3f4f6",
                "accent_dark": "#f9fafb",
                "accent_soft_dark": "#27272a",
                "extra": """
                    .resume-header { margin-bottom: 22px; padding-bottom: 14px; border-bottom: 1px solid var(--border); }
                    .resume-name { font-size: 24pt; font-weight: 300; letter-spacing: -0.02em; }
                    .minimal-section { display: grid; grid-template-columns: 126px 1fr; gap: 16px; margin-bottom: 18px; padding-top: 2px; }
                    .minimal-section .section-title { font-family: 'SF Mono', ui-monospace, Menlo, monospace; font-size: 8.5pt; font-weight: 600; text-transform: uppercase; letter-spacing: 0.1em; color: var(--text-muted); margin: 2px 0 0 0; }
                    @media (max-width: 640px) {
                        .minimal-section { grid-template-columns: 1fr; gap: 6px; }
                    }
                """,
            },
        }
        cfg = themes[template]
        return f"""
        :root {{
            --canvas-bg: #eef2f6;
            --page-bg: #ffffff;
            --sidebar-bg: #f8fafc;
            --text: #111827;
            --text-muted: #4b5563;
            --accent: {cfg['accent_light']};
            --accent-soft: {cfg['accent_soft_light']};
            --border: #e5e7eb;
            --border-strong: #9ca3af;
            --tag-bg: #f3f4f6;
            --tag-text: #1f2937;
            --shadow: 0 10px 30px rgba(15, 23, 42, 0.08);
        }}
        @media (prefers-color-scheme: dark) {{
            :root:not([data-theme="light"]) {{
                --canvas-bg: #090d16;
                --page-bg: #111827;
                --sidebar-bg: #0f172a;
                --text: #f3f4f6;
                --text-muted: #9ca3af;
                --accent: {cfg['accent_dark']};
                --accent-soft: {cfg['accent_soft_dark']};
                --border: #263142;
                --border-strong: #4b5563;
                --tag-bg: #1f2937;
                --tag-text: #e5e7eb;
                --shadow: 0 12px 32px rgba(0, 0, 0, 0.45);
            }}
        }}
        :root[data-theme="dark"] {{
            --canvas-bg: #090d16;
            --page-bg: #111827;
            --sidebar-bg: #0f172a;
            --text: #f3f4f6;
            --text-muted: #9ca3af;
            --accent: {cfg['accent_dark']};
            --accent-soft: {cfg['accent_soft_dark']};
            --border: #263142;
            --border-strong: #4b5563;
            --tag-bg: #1f2937;
            --tag-text: #e5e7eb;
            --shadow: 0 12px 32px rgba(0, 0, 0, 0.45);
        }}
        * {{ box-sizing: border-box; }}
        html, body {{
            margin: 0;
            padding: 0;
            background: var(--canvas-bg);
            color: var(--text);
            font-family: {cfg['font_body']};
            font-size: 10pt;
            line-height: 1.48;
            -webkit-font-smoothing: antialiased;
        }}
        .toolbar {{
            position: fixed;
            top: 14px;
            right: 18px;
            z-index: 100;
            display: flex;
            gap: 8px;
        }}
        .toolbar button {{
            background: var(--page-bg);
            color: var(--text);
            border: 1px solid var(--border-strong);
            border-radius: 6px;
            padding: 6px 12px;
            font-size: 12px;
            font-weight: 600;
            cursor: pointer;
            box-shadow: 0 2px 8px rgba(0,0,0,0.08);
        }}
        .toolbar button:hover {{
            border-color: var(--accent);
            color: var(--accent);
        }}
        .resume-page {{
            width: 210mm;
            max-width: calc(100vw - 32px);
            min-height: 297mm;
            margin: 26px auto;
            padding: 16mm 18mm;
            background: var(--page-bg);
            box-shadow: var(--shadow);
            border-radius: 4px;
        }}
        h1, h2, h3 {{
            font-family: {cfg['font_heading']};
            margin: 0;
        }}
        .contact-row {{
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            gap: 6px 10px;
            margin-top: 6px;
            color: var(--text-muted);
            font-size: 9.2pt;
        }}
        .section {{
            margin-bottom: 16px;
        }}
        .section-title {{
            break-after: avoid;
            page-break-after: avoid;
        }}
        .summary-text {{
            margin: 0;
            color: var(--text);
        }}
        .entry {{
            margin-bottom: 12px;
            break-inside: avoid;
            page-break-inside: avoid;
        }}
        .entry:last-child {{
            margin-bottom: 0;
        }}
        .entry-head {{
            display: flex;
            justify-content: space-between;
            align-items: baseline;
            gap: 12px;
        }}
        .entry-title {{
            font-weight: 700;
            font-size: 10.3pt;
            color: var(--text);
        }}
        .entry-org {{
            font-weight: 500;
            color: var(--text-muted);
        }}
        .entry-dates {{
            font-size: 8.8pt;
            color: var(--text-muted);
            white-space: nowrap;
        }}
        .bullets {{
            margin: 5px 0 0 0;
            padding-left: 17px;
        }}
        .bullets li {{
            margin-bottom: 3px;
        }}
        .tags {{
            display: flex;
            flex-wrap: wrap;
            gap: 6px;
        }}
        .tag {{
            display: inline-block;
            background: var(--tag-bg);
            color: var(--tag-text);
            border: 1px solid var(--border);
            border-radius: 4px;
            padding: 2px 8px;
            font-size: 8.6pt;
            font-weight: 500;
        }}
        .project-desc {{
            margin: 3px 0 5px 0;
            font-size: 9.5pt;
        }}
        .cert-list {{
            margin: 0;
            padding-left: 17px;
        }}
        .cert-list li {{
            margin-bottom: 3px;
        }}
        {cfg['extra']}
        @page {{
            size: A4 portrait;
            margin: 12mm 14mm;
        }}
        @media print {{
            :root, :root[data-theme="dark"] {{
                --canvas-bg: #ffffff;
                --page-bg: #ffffff;
                --sidebar-bg: #f8fafc;
                --text: #111827;
                --text-muted: #4b5563;
                --accent: {cfg['accent_light']};
                --accent-soft: {cfg['accent_soft_light']};
                --border: #d1d5db;
                --border-strong: #6b7280;
                --tag-bg: #f3f4f6;
                --tag-text: #111827;
            }}
            html, body {{
                background: #ffffff !important;
                color: #111827 !important;
                -webkit-print-color-adjust: exact;
                print-color-adjust: exact;
            }}
            .no-print {{
                display: none !important;
            }}
            .resume-page {{
                width: 100%;
                max-width: none;
                min-height: 0;
                margin: 0;
                padding: 0;
                box-shadow: none;
                border-radius: 0;
            }}
            .creative-grid {{
                min-height: 0;
            }}
        }}
        """

    def _render_html(self, details: dict, template: str) -> str:
        import html

        esc = lambda val: html.escape(str(val or ""), quote=True)

        contact_items = [esc(x) for x in (details["email"], details["phone"], details["location"]) if x]
        contact_html = '<span class="contact-sep">&bull;</span>'.join(
            f"<span>{item}</span>" for item in contact_items
        )

        def build_summary() -> str:
            if not details["summary"]:
                return ""
            return f'<p class="summary-text">{esc(details["summary"])}</p>'

        def build_experience() -> str:
            if not details["experience"]:
                return ""
            blocks = []
            for exp in details["experience"]:
                org_part = f' <span class="entry-org">&mdash; {esc(exp["company"])}</span>' if exp["company"] else ""
                dates_part = f'<span class="entry-dates">{esc(exp["dates"])}</span>' if exp["dates"] else ""
                bullets_html = ""
                if exp["bullets"]:
                    items = "".join(f"<li>{esc(b)}</li>" for b in exp["bullets"])
                    bullets_html = f'<ul class="bullets">{items}</ul>'
                blocks.append(
                    f'<div class="entry">'
                    f'<div class="entry-head">'
                    f'<div class="entry-title">{esc(exp["title"] or "Role")}{org_part}</div>'
                    f'{dates_part}'
                    f'</div>'
                    f'{bullets_html}'
                    f'</div>'
                )
            return "".join(blocks)

        def build_education() -> str:
            if not details["education"]:
                return ""
            blocks = []
            for edu in details["education"]:
                inst_part = f' <span class="entry-org">&mdash; {esc(edu["institution"])}</span>' if edu["institution"] else ""
                right_parts = [p for p in (edu["dates"], f"GPA: {edu['gpa']}" if edu["gpa"] else "") if p]
                dates_part = f'<span class="entry-dates">{esc(" | ".join(right_parts))}</span>' if right_parts else ""
                blocks.append(
                    f'<div class="entry">'
                    f'<div class="entry-head">'
                    f'<div class="entry-title">{esc(edu["degree"] or "Degree")}{inst_part}</div>'
                    f'{dates_part}'
                    f'</div>'
                    f'</div>'
                )
            return "".join(blocks)

        def build_projects() -> str:
            if not details["projects"]:
                return ""
            blocks = []
            for proj in details["projects"]:
                desc_html = f'<p class="project-desc">{esc(proj["description"])}</p>' if proj["description"] else ""
                tech_html = ""
                if proj["tech"]:
                    chips = "".join(f'<span class="tag">{esc(t)}</span>' for t in proj["tech"])
                    tech_html = f'<div class="tags">{chips}</div>'
                blocks.append(
                    f'<div class="entry">'
                    f'<div class="entry-title">{esc(proj["name"] or "Project")}</div>'
                    f'{desc_html}{tech_html}'
                    f'</div>'
                )
            return "".join(blocks)

        def build_skills() -> str:
            if not details["skills"]:
                return ""
            chips = "".join(f'<span class="tag">{esc(s)}</span>' for s in details["skills"])
            return f'<div class="tags">{chips}</div>'

        def build_certifications() -> str:
            if not details["certifications"]:
                return ""
            items = "".join(f"<li>{esc(c)}</li>" for c in details["certifications"])
            return f'<ul class="cert-list">{items}</ul>'

        def wrap_section(title: str, body: str) -> str:
            if not body:
                return ""
            if template == "minimal":
                return (
                    f'<section class="section minimal-section">'
                    f'<h2 class="section-title">{esc(title)}</h2>'
                    f'<div>{body}</div>'
                    f'</section>'
                )
            return (
                f'<section class="section">'
                f'<h2 class="section-title">{esc(title)}</h2>'
                f'{body}'
                f'</section>'
            )

        summary_sec = wrap_section("Summary", build_summary())
        exp_sec = wrap_section("Experience", build_experience())
        edu_sec = wrap_section("Education", build_education())
        proj_sec = wrap_section("Projects", build_projects())
        skills_sec = wrap_section("Skills", build_skills())
        cert_sec = wrap_section("Certifications", build_certifications())

        if template == "creative":
            body_html = (
                f'<div class="top-accent-bar"></div>'
                f'<div class="creative-grid">'
                f'<aside class="creative-sidebar">'
                f'<header class="resume-header">'
                f'<h1 class="resume-name">{esc(details["name"])}</h1>'
                f'<div class="contact-row">{contact_html}</div>'
                f'</header>'
                f'{skills_sec}{cert_sec}'
                f'</aside>'
                f'<main class="creative-main">'
                f'{summary_sec}{exp_sec}{proj_sec}{edu_sec}'
                f'</main>'
                f'</div>'
            )
        elif template == "academic":
            body_html = (
                f'<header class="resume-header">'
                f'<h1 class="resume-name">{esc(details["name"])}</h1>'
                f'<div class="contact-row">{contact_html}</div>'
                f'</header>'
                f'{summary_sec}{edu_sec}{exp_sec}{proj_sec}{skills_sec}{cert_sec}'
            )
        else:
            body_html = (
                f'<header class="resume-header">'
                f'<h1 class="resume-name">{esc(details["name"])}</h1>'
                f'<div class="contact-row">{contact_html}</div>'
                f'</header>'
                f'{summary_sec}{exp_sec}{proj_sec}{skills_sec}{edu_sec}{cert_sec}'
            )

        css = self._template_css(template)
        meta_comment = self._encode_meta_comment(details, template)

        return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(details['name'])} - Resume ({esc(template.title())})</title>
<style>{css}</style>
</head>
<body>
<div class="toolbar no-print">
  <button type="button" onclick="toggleTheme()">Toggle Light / Dark</button>
  <button type="button" onclick="window.print()">Print / Save A4 PDF</button>
</div>
<article class="resume-page">
{body_html}
</article>
<script>
function toggleTheme() {{
  var root = document.documentElement;
  var current = root.getAttribute('data-theme');
  if (!current) {{
    current = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  }}
  root.setAttribute('data-theme', current === 'dark' ? 'light' : 'dark');
}}
</script>
{meta_comment}
</body>
</html>
"""

    def generate(self, details: dict, template: str = "professional") -> dict:
        """Generate Markdown and print-friendly A4 HTML resume files from structured details."""
        import json
        import os
        import uuid

        chosen = (template or "professional").strip().lower()
        if chosen not in self.VALID_TEMPLATES:
            return {
                "success": False,
                "md_path": "",
                "html_path": "",
                "template": chosen,
                "error": f"Unknown template '{template}'. Valid templates: {', '.join(self.VALID_TEMPLATES)}",
            }

        if not isinstance(details, dict):
            return {
                "success": False,
                "md_path": "",
                "html_path": "",
                "template": chosen,
                "error": "details must be a dictionary",
            }

        normalized = self._normalize_details(details)
        os.makedirs(self.output_dir, exist_ok=True)

        from datetime import datetime

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        slug = self._slugify(normalized["name"])
        short_id = uuid.uuid4().hex[:6]
        base_name = f"{slug}_{chosen}_{stamp}_{short_id}"

        md_path = os.path.join(self.output_dir, f"{base_name}.md")
        html_path = os.path.join(self.output_dir, f"{base_name}.html")

        md_content = self._render_markdown(normalized, chosen)
        html_content = self._render_html(normalized, chosen)

        with open(md_path, "w", encoding="utf-8") as fh:
            fh.write(md_content)
        with open(html_path, "w", encoding="utf-8") as fh:
            fh.write(html_content)

        now = self._now_iso()
        resume_id = uuid.uuid4().hex
        details_json = json.dumps(normalized, ensure_ascii=False)

        conn = self._get_conn()
        try:
            with conn:
                conn.execute(
                    """
                    INSERT INTO resumes (id, name, template, details_json, md_path, html_path, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (resume_id, normalized["name"], chosen, details_json, md_path, html_path, now, now),
                )
                conn.execute(
                    """
                    INSERT INTO resume_history (resume_id, action, section, details_json, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (resume_id, "generate", "all", details_json, now),
                )
        finally:
            conn.close()

        return {
            "success": True,
            "md_path": md_path,
            "html_path": html_path,
            "template": chosen,
        }

    def _extract_json_from_llm(self, text: str) -> dict:
        import json
        import re

        if not text or text == "Brain unavailable":
            return {}

        cleaned = re.sub(r"```(?:json)?|```", "", text).strip()
        try:
            parsed = json.loads(cleaned)
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            pass

        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end > start:
            candidate = cleaned[start : end + 1]
            candidate = re.sub(r",\s*([}\]])", r"\1", candidate)
            try:
                parsed = json.loads(candidate)
                return parsed if isinstance(parsed, dict) else {}
            except Exception:
                return {}
        return {}

    def _fallback_parse_prompt(self, prompt: str) -> dict:
        import re

        text = (prompt or "").strip()
        email_match = re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text)
        phone_match = re.search(r"(?:\+?\d[\d\s\-()]{7,}\d)", text)

        name = "Candidate Name"
        name_match = re.search(
            r"(?:named|name is|i am|i'm|for)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,2})",
            text,
        )
        if name_match:
            name = name_match.group(1).strip()

        location = ""
        loc_match = re.search(r"(?:based in|located in|from|in)\s+([A-Z][A-Za-z\s]+,\s*[A-Z]{2,}|[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)", text)
        if loc_match:
            location = loc_match.group(1).strip().rstrip(".,;")

        skills = []
        skills_match = re.search(r"(?:skills?(?:\s+include|\s*:)?|proficient in|experienced with)\s+([^.;\n]+)", text, re.IGNORECASE)
        if skills_match:
            raw_skills = skills_match.group(1)
            skills = [s.strip() for s in re.split(r",|\band\b", raw_skills) if s.strip()][:12]

        return {
            "name": name,
            "email": email_match.group(0) if email_match else "",
            "phone": phone_match.group(0).strip() if phone_match else "",
            "location": location,
            "summary": text[:500] if text else "Experienced professional seeking impactful opportunities.",
            "experience": [],
            "education": [],
            "skills": skills,
            "projects": [],
            "certifications": [],
        }

    def from_prompt(self, prompt: str, template: str = "professional") -> dict:
        """Generate structured resume details from a natural language prompt via Ollama, then build files."""
        llm_prompt = (
            "Convert the following career description into a valid JSON object for a resume.\n"
            "Return ONLY raw JSON (no markdown fences, no commentary) using this exact schema:\n"
            "{\n"
            '  "name": "Full Name",\n'
            '  "email": "email@example.com",\n'
            '  "phone": "+1-555-0100",\n'
            '  "location": "City, State/Country",\n'
            '  "summary": "Concise 2-3 sentence professional summary.",\n'
            '  "experience": [{"title": "Job Title", "company": "Company", "dates": "2022 - Present", "bullets": ["Achievement 1"]}],\n'
            '  "education": [{"degree": "Degree Name", "institution": "University", "dates": "2018 - 2022", "gpa": "3.8/4.0"}],\n'
            '  "skills": ["Skill 1", "Skill 2"],\n'
            '  "projects": [{"name": "Project Name", "description": "Short summary", "tech": ["Tech 1"]}],\n'
            '  "certifications": ["Certification 1"]\n'
            "}\n\n"
            f"User Description:\n{prompt}"
        )

        response = self._query_brain(llm_prompt)
        parsed = self._extract_json_from_llm(response)
        if not parsed:
            parsed = self._fallback_parse_prompt(prompt)

        return self.generate(parsed, template=template)

    def list_templates(self) -> list:
        """Return available resume templates with descriptions and text/HTML previews."""
        return [
            {
                "name": "professional",
                "display_name": "Professional",
                "description": "Classic single-column executive layout with crisp navy accents and clear date alignment.",
                "best_for": "Corporate, software engineering, product, finance, and management roles.",
                "typography": "SF Pro Display / SF Pro Text / System Sans",
                "accent_color": "#1e3a5f",
                "preview_text": (
                    "ALEXANDER CHEN\n"
                    "alex@example.com | San Francisco, CA\n"
                    "----------------------------------------\n"
                    "SUMMARY\n"
                    "EXPERIENCE  [Title — Company | Dates]\n"
                    "PROJECTS    • Impact bullets\n"
                    "SKILLS      [Python] [SQL] [Architecture]\n"
                    "EDUCATION   [Degree — University]"
                ),
                "preview_html": (
                    '<div style="font-family:sans-serif;border-top:3px solid #1e3a5f;padding:8px;">'
                    '<strong style="color:#1e3a5f;">NAME</strong><br>'
                    '<small>Summary &bull; Experience &bull; Projects &bull; Skills &bull; Education</small></div>'
                ),
            },
            {
                "name": "academic",
                "display_name": "Academic",
                "description": "Scholarly serif CV layout with centered header, double rules, and education prioritized.",
                "best_for": "Research, PhD/graduate applications, faculty positions, and scientific fellowships.",
                "typography": "Charter / Georgia / Palatino Serif",
                "accent_color": "#1f2937",
                "preview_text": (
                    "          DR. MAYA LIN\n"
                    "     maya@uni.edu | Boston, MA\n"
                    "========================================\n"
                    "SUMMARY\n"
                    "EDUCATION   [Ph.D. — Institution | GPA]\n"
                    "EXPERIENCE  [Research & Teaching]\n"
                    "PROJECTS    [Publications & Labs]\n"
                    "SKILLS & CERTIFICATIONS"
                ),
                "preview_html": (
                    '<div style="font-family:Georgia,serif;text-align:center;border-bottom:3px double #9ca3af;padding:8px;">'
                    '<strong>NAME</strong><br>'
                    '<small>Education First &bull; Research Experience &bull; Projects</small></div>'
                ),
            },
            {
                "name": "creative",
                "display_name": "Creative",
                "description": "Modern two-column grid with indigo-to-teal gradient bar and dedicated skills sidebar.",
                "best_for": "Designers, frontend engineers, creative technologists, and startups.",
                "typography": "Avenir Next / SF Pro Display",
                "accent_color": "#4f46e5",
                "preview_text": (
                    "========================================\n"
                    " JORDAN LEE    | SUMMARY\n"
                    " email / loc   | EXPERIENCE (timeline)\n"
                    " SKILLS [tags] | PROJECTS\n"
                    " CERTS         | EDUCATION\n"
                    "========================================"
                ),
                "preview_html": (
                    '<div style="font-family:sans-serif;border-top:4px solid #4f46e5;display:flex;gap:8px;padding:8px;">'
                    '<div style="width:32%;background:#eef2ff;padding:4px;"><small>Contact &amp; Skills</small></div>'
                    '<div style="width:68%;padding:4px;"><small>Summary, Experience &amp; Projects</small></div></div>'
                ),
            },
            {
                "name": "minimal",
                "display_name": "Minimal",
                "description": "Swiss-inspired monochrome layout with left rail monospace section labels and generous whitespace.",
                "best_for": "Staff engineers, architects, minimalism enthusiasts, and clean ATS parsing.",
                "typography": "Helvetica Neue + SF Mono Labels",
                "accent_color": "#111827",
                "preview_text": (
                    "Samira Patel\n"
                    "samira@example.com | Austin, TX\n"
                    "----------------------------------------\n"
                    "SUMMARY      Concise profile\n"
                    "EXPERIENCE   Role — Company (Dates)\n"
                    "PROJECTS     Project [Tech]\n"
                    "SKILLS       Skill 1, Skill 2"
                ),
                "preview_html": (
                    '<div style="font-family:Helvetica,sans-serif;padding:8px;border-bottom:1px solid #e5e7eb;">'
                    '<span style="font-weight:300;font-size:15px;">Name</span><br>'
                    '<small style="font-family:monospace;">LABEL &rarr; Clean two-column grid</small></div>'
                ),
            },
        ]

    def _resolve_resume_paths(self, resume_path: str) -> tuple:
        import json
        import os

        candidate = os.path.expanduser(resume_path or "")
        if not candidate:
            return None, None, None, None, None

        if not os.path.exists(candidate):
            alt = os.path.join(self.output_dir, os.path.basename(candidate))
            if os.path.exists(alt):
                candidate = alt

        abs_candidate = os.path.abspath(candidate)
        conn = self._get_conn()
        try:
            row = conn.execute(
                "SELECT * FROM resumes WHERE md_path = ? OR html_path = ? OR id = ?",
                (candidate, candidate, resume_path),
            ).fetchone()
            if not row and abs_candidate != candidate:
                row = conn.execute(
                    "SELECT * FROM resumes WHERE md_path = ? OR html_path = ?",
                    (abs_candidate, abs_candidate),
                ).fetchone()
            if row:
                return (
                    row["id"],
                    row["md_path"],
                    row["html_path"],
                    row["template"],
                    self._normalize_details(json.loads(row["details_json"])),
                )
        finally:
            conn.close()

        if os.path.exists(candidate):
            template, details = self._extract_meta_from_file(candidate)
            stem, ext = os.path.splitext(candidate)
            if ext.lower() == ".md":
                md_path, html_path = candidate, f"{stem}.html"
            else:
                md_path, html_path = f"{stem}.md", candidate
            return None, md_path, html_path, template, details

        return None, None, None, None, None

    def update_section(self, resume_path: str, section: str, content: dict) -> dict:
        """Update a specific section of an existing resume and regenerate both Markdown and HTML files."""
        import json
        import uuid

        resume_id, md_path, html_path, template, details = self._resolve_resume_paths(resume_path)
        if not details or not md_path or not html_path:
            return {
                "success": False,
                "md_path": "",
                "html_path": "",
                "template": "",
                "error": f"Resume not found at '{resume_path}'",
            }

        sec = (section or "").strip().lower()
        valid_sections = {
            "name",
            "email",
            "phone",
            "location",
            "contact",
            "header",
            "personal",
            "summary",
            "experience",
            "education",
            "skills",
            "projects",
            "certifications",
        }
        if sec not in valid_sections:
            return {
                "success": False,
                "md_path": md_path,
                "html_path": html_path,
                "template": template,
                "error": f"Unsupported section '{section}'",
            }

        mode = "replace"
        if isinstance(content, dict):
            mode = str(content.get("mode") or content.get("action") or "replace").strip().lower()

        if sec in ("contact", "header", "personal"):
            if isinstance(content, dict):
                for key in ("name", "email", "phone", "location"):
                    if key in content and content[key] is not None:
                        details[key] = str(content[key]).strip()
        elif sec in ("name", "email", "phone", "location"):
            if isinstance(content, dict):
                val = content.get(sec, content.get("value", ""))
            else:
                val = content
            details[sec] = str(val or "").strip()
        elif sec == "summary":
            if isinstance(content, dict):
                val = content.get("summary", content.get("text", content.get("value", "")))
            else:
                val = content
            details["summary"] = str(val or "").strip()
        elif sec in ("skills", "certifications"):
            if isinstance(content, dict):
                raw_items = content.get(sec, content.get("items", content.get("value", [])))
            else:
                raw_items = content
            new_items = self._normalize_list(raw_items)
            if mode == "append":
                existing_lower = {x.lower() for x in details[sec]}
                for item in new_items:
                    if item.lower() not in existing_lower:
                        details[sec].append(item)
                        existing_lower.add(item.lower())
            else:
                details[sec] = new_items
        elif sec in ("experience", "education", "projects"):
            if isinstance(content, dict):
                if sec in content and isinstance(content[sec], list):
                    raw_entries = content[sec]
                elif "items" in content and isinstance(content["items"], list):
                    raw_entries = content["items"]
                else:
                    # Single item dict provided
                    raw_entries = [content]
                    if "mode" not in content and "action" not in content:
                        mode = "append"
            elif isinstance(content, list):
                raw_entries = content
            else:
                raw_entries = []

            normalized_new = self._normalize_details({sec: raw_entries})[sec]
            if mode == "append":
                details[sec].extend(normalized_new)
            else:
                details[sec] = normalized_new

        normalized = self._normalize_details(details)
        md_content = self._render_markdown(normalized, template)
        html_content = self._render_html(normalized, template)

        with open(md_path, "w", encoding="utf-8") as fh:
            fh.write(md_content)
        with open(html_path, "w", encoding="utf-8") as fh:
            fh.write(html_content)

        now = self._now_iso()
        details_json = json.dumps(normalized, ensure_ascii=False)
        conn = self._get_conn()
        try:
            with conn:
                if resume_id:
                    conn.execute(
                        """
                        UPDATE resumes
                        SET name = ?, details_json = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (normalized["name"], details_json, now, resume_id),
                    )
                else:
                    resume_id = uuid.uuid4().hex
                    conn.execute(
                        """
                        INSERT INTO resumes (id, name, template, details_json, md_path, html_path, created_at, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (resume_id, normalized["name"], template, details_json, md_path, html_path, now, now),
                    )
                conn.execute(
                    """
                    INSERT INTO resume_history (resume_id, action, section, details_json, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (resume_id, "update_section", sec, details_json, now),
                )
        finally:
            conn.close()

        return {
            "success": True,
            "md_path": md_path,
            "html_path": html_path,
            "template": template,
        }
