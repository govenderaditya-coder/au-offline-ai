#!/usr/bin/env python3
"""
AU Inbuilt Studio HTTP Server (127.0.0.1:8765)

Powers AU.app's embedded in-app workspace so ALL Study, Exam Prep, Visualization,
Coding, OCR, Pomodoro, Planning, and Productivity features run directly inside AU.app
without launching external Terminal windows or external browser tabs.
"""

import os
import sys
import json
import html
import base64
import mimetypes
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

STUDIO_PORT = 8765
ALLOWED_VIEW_ROOTS = (
    os.path.abspath(os.path.expanduser("~/Documents/AU_Notes")),
    os.path.abspath(os.path.expanduser("~/.offline-ai")),
)


def _safe_json(data: Any) -> bytes:
    return json.dumps(data, default=str, ensure_ascii=False).encode("utf-8")


def _is_safe_path(target_path: str) -> bool:
    if not target_path:
        return False
    abs_p = os.path.abspath(os.path.expanduser(target_path))
    return any(abs_p.startswith(root + os.sep) or abs_p == root for root in ALLOWED_VIEW_ROOTS)


def _render_file_viewer_html(file_path: str) -> bytes:
    abs_p = os.path.abspath(os.path.expanduser(file_path))
    if not _is_safe_path(abs_p) or not os.path.isfile(abs_p):
        msg = html.escape(f"File unavailable or outside AU workspace: {file_path}")
        return f"<html><body style='background:#0d1117;color:#f85149;font-family:-apple-system;padding:24px;'><h3>{msg}</h3></body></html>".encode("utf-8")

    ext = os.path.splitext(abs_p)[1].lower()
    raw_url = "/raw?path=" + urllib.parse.quote(abs_p, safe="")
    fname = html.escape(os.path.basename(abs_p))

    if ext in (".html", ".htm"):
        with open(abs_p, "rb") as f:
            return f.read()

    if ext in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"):
        return f"""<!DOCTYPE html><html><body style="margin:0;background:#0d1117;color:#e6edf3;font-family:-apple-system;padding:20px;text-align:center;">
        <div style="margin-bottom:12px;color:#8b949e;font-size:13px;">{fname}</div>
        <img src="{raw_url}" style="max-width:100%;border-radius:10px;border:1px solid #30363d;"/>
        </body></html>""".encode("utf-8")

    if ext in (".m4a", ".mp3", ".wav", ".aiff", ".aac"):
        return f"""<!DOCTYPE html><html><body style="margin:0;background:#0d1117;color:#e6edf3;font-family:-apple-system;padding:36px;">
        <div style="max-width:620px;margin:auto;background:#161b22;border:1px solid #30363d;border-radius:14px;padding:28px;">
          <div style="color:#58a6ff;font-size:12px;font-weight:700;letter-spacing:1px;text-transform:uppercase;">AU Audio Lesson Player</div>
          <h2 style="margin:10px 0 18px 0;">🎙️ {fname}</h2>
          <audio controls autoplay style="width:100%;"><source src="{raw_url}"></audio>
        </div></body></html>""".encode("utf-8")

    if ext in (".mov", ".mp4", ".webm"):
        return f"""<!DOCTYPE html><html><body style="margin:0;background:#0d1117;color:#e6edf3;font-family:-apple-system;padding:24px;text-align:center;">
        <h3 style="margin-bottom:12px;">🎥 {fname}</h3>
        <video controls autoplay style="max-width:100%;max-height:80vh;border-radius:10px;border:1px solid #30363d;"><source src="{raw_url}"></video>
        </body></html>""".encode("utf-8")

    with open(abs_p, "r", encoding="utf-8", errors="replace") as f:
        text = f.read()
    escaped = html.escape(text)
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
    body {{ background:#0d1117; color:#c9d1d9; font-family:-apple-system,BlinkMacSystemFont,'SF Pro Text',sans-serif; padding:24px; margin:0; line-height:1.65; }}
    .hdr {{ display:flex; justify-content:space-between; align-items:center; border-bottom:1px solid #30363d; padding-bottom:12px; margin-bottom:18px; }}
    .title {{ font-weight:700; color:#58a6ff; font-size:15px; }}
    pre {{ white-space:pre-wrap; background:#161b22; border:1px solid #30363d; padding:18px; border-radius:10px; font-size:13.5px; line-height:1.6; overflow-x:auto; }}
    </style></head><body>
    <div class="hdr"><span class="title">📄 {fname}</span><span style="color:#8b949e;font-size:12px;">Inbuilt AU Reader</span></div>
    <pre>{escaped}</pre></body></html>""".encode("utf-8")


STUDIO_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AU Study & Productivity Studio</title>
<style>
  :root {
    --bg: #0b0e14;
    --panel: #131822;
    --card: #181f2c;
    --border: #273245;
    --accent: #58a6ff;
    --accent2: #8b5cf6;
    --green: #3fb950;
    --gold: #d29922;
    --red: #f85149;
    --text: #e6edf3;
    --muted: #8b949e;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    background: var(--bg);
    color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "Segoe UI", sans-serif;
    display: flex;
    height: 100vh;
    overflow: hidden;
  }
  .sidebar {
    width: 210px;
    min-width: 195px;
    background: var(--panel);
    border-right: 1px solid var(--border);
    display: flex;
    flex-direction: column;
    overflow-y: auto;
    padding: 12px 10px;
    gap: 3px;
  }
  .brand {
    font-weight: 800;
    font-size: 14px;
    color: var(--accent);
    padding: 8px 10px 12px;
    border-bottom: 1px solid var(--border);
    margin-bottom: 6px;
  }
  .section-lbl {
    font-size: 10px;
    text-transform: uppercase;
    letter-spacing: 0.9px;
    color: var(--muted);
    padding: 10px 10px 4px;
    font-weight: 700;
  }
  .nav-btn {
    background: transparent;
    border: none;
    color: var(--text);
    text-align: left;
    padding: 8px 10px;
    border-radius: 8px;
    cursor: pointer;
    font-size: 12.5px;
    font-weight: 500;
    display: flex;
    align-items: center;
    gap: 8px;
    transition: background 0.15s;
  }
  .nav-btn:hover { background: rgba(88,166,255,0.12); }
  .nav-btn.active { background: rgba(88,166,255,0.22); color: #fff; font-weight: 700; }
  .main {
    flex: 1;
    overflow-y: auto;
    padding: 20px 24px;
    display: flex;
    flex-direction: column;
    gap: 16px;
  }
  .view { display: none; flex-direction: column; gap: 14px; }
  .view.active { display: flex; }
  .card {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 16px 18px;
  }
  h2 { font-size: 18px; font-weight: 700; margin-bottom: 6px; }
  h3 { font-size: 14px; font-weight: 700; color: var(--accent); margin-bottom: 8px; }
  .sub { color: var(--muted); font-size: 12.5px; margin-bottom: 10px; }
  .row { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }
  input[type=text], input[type=number], input[type=password], select, textarea {
    background: #0d1117;
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 9px 12px;
    font-size: 13px;
    font-family: inherit;
    width: 100%;
  }
  textarea { min-height: 90px; resize: vertical; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
  .btn {
    background: #238636;
    color: #fff;
    border: none;
    border-radius: 8px;
    padding: 8px 14px;
    font-size: 12.5px;
    font-weight: 600;
    cursor: pointer;
    transition: opacity 0.15s;
    white-space: nowrap;
  }
  .btn:hover { opacity: 0.9; }
  .btn-blue { background: #1f6feb; }
  .btn-purple { background: #7c3aed; }
  .btn-sec { background: #21262d; border: 1px solid var(--border); color: var(--text); }
  .btn-red { background: #b91c1c; }
  .dropzone {
    border: 2px dashed #3b4b68;
    border-radius: 12px;
    padding: 22px;
    text-align: center;
    background: rgba(88,166,255,0.04);
    cursor: pointer;
    transition: border-color 0.2s, background 0.2s;
  }
  .dropzone.drag { border-color: var(--accent); background: rgba(88,166,255,0.12); }
  .chips { display: flex; flex-wrap: wrap; gap: 7px; margin: 10px 0; }
  .chip {
    background: #1f293b;
    border: 1px solid #334155;
    color: var(--text);
    padding: 5px 11px;
    border-radius: 20px;
    font-size: 12px;
    cursor: pointer;
    user-select: none;
  }
  .chip.sel { background: #1f6feb; border-color: var(--accent); font-weight: 600; }
  .output-box {
    background: #0d1117;
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 14px;
    font-size: 13px;
    line-height: 1.6;
    white-space: pre-wrap;
    max-height: 440px;
    overflow-y: auto;
  }
  iframe.inapp {
    width: 100%;
    height: 620px;
    border: 1px solid var(--border);
    border-radius: 10px;
    background: #0d1117;
  }
  .grid-2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; }
  .stat-tile { background: #0d1117; border: 1px solid var(--border); border-radius: 10px; padding: 12px; }
  .stat-num { font-size: 22px; font-weight: 800; color: var(--accent); }
  .stat-lbl { font-size: 11.5px; color: var(--muted); }
  .q-card { background: #0d1117; border: 1px solid var(--border); border-radius: 10px; padding: 14px; margin-bottom: 10px; }
  .opt-lbl { display: block; padding: 6px 10px; margin: 4px 0; border-radius: 6px; cursor: pointer; background: #161b22; }
  .flash-card { background: #0d1117; border: 1px solid #30363d; border-radius: 14px; padding: 28px; text-align: center; min-height: 180px; display:flex; flex-direction:column; justify-content:center; gap:14px; }
  .status-bar { font-size: 12px; color: var(--gold); padding: 6px 0; min-height: 22px; }
</style>
</head>
<body>
  <nav class="sidebar">
    <div class="brand">🎓 AU Study Model &amp; Studio</div>
    <div class="section-lbl">Study Model</div>
    <button class="nav-btn active" data-tab="study">📚 File-First Study Hub</button>
    <button class="nav-btn" data-tab="exam">📝 Timed Exam Simulator</button>
    <button class="nav-btn" data-tab="srs">🗂️ SRS Flashcards</button>
    <button class="nav-btn" data-tab="socratic">🧑‍🏫 Socratic Tutor</button>
    <button class="nav-btn" data-tab="mindmap">🗺️ Mind Maps</button>
    <button class="nav-btn" data-tab="concepts">💡 Concepts &amp; Audio</button>
    <button class="nav-btn" data-tab="projects">📁 Projects &amp; RAG</button>
    <div class="section-lbl">Progress &amp; Plan</div>
    <button class="nav-btn" data-tab="dashboard">📊 Study Dashboard</button>
    <button class="nav-btn" data-tab="pomodoro">🍅 Pomodoro Timer</button>
    <button class="nav-btn" data-tab="planner">📅 Daily Study Planner</button>
    <button class="nav-btn" data-tab="ocr">📸 Photo / Handwriting OCR</button>
    <div class="section-lbl">Tools &amp; Utilities</div>
    <button class="nav-btn" data-tab="code">🐍 Code Interpreter</button>
    <button class="nav-btn" data-tab="visualizer">📈 Data Visualizer</button>
    <button class="nav-btn" data-tab="youtube">▶️ Video / Transcript</button>
    <button class="nav-btn" data-tab="clipboard">📋 Clipboard History</button>
    <button class="nav-btn" data-tab="calendar">📆 Calendar &amp; Mail</button>
    <button class="nav-btn" data-tab="recorder">🎥 Screen Recorder</button>
    <button class="nav-btn" data-tab="organizer">🧹 File Organizer</button>
    <button class="nav-btn" data-tab="resume">📄 Resume / CV Builder</button>
    <button class="nav-btn" data-tab="models">☁️ AI Models &amp; Keys</button>
  </nav>

  <main class="main">
    <div id="global-status" class="status-bar">Ready inside AU — zero external tabs needed.</div>

    <!-- 1. FILE-FIRST STUDY HUB -->
    <section id="view-study" class="view active">
      <div class="card">
        <h2>📚 Study Model — Upload Any Files, Master Everything</h2>
        <p class="sub">Upload PDFs, PPTX slides, Word docs, handwritten photos, CSVs, or notes (multiple files supported). AU automatically extracts <b>all topics</b> and builds anything from your files inside AU.</p>
        <div class="dropzone" id="study-dropzone">
          <div style="font-size:24px;margin-bottom:6px;">📂</div>
          <div><b>Drop files here</b> or click to choose PDFs, Slides, Images, Docs, Notes</div>
          <input type="file" id="study-file-input" multiple style="display:none">
        </div>
        <div class="row" style="margin-top:10px;">
          <input type="text" id="study-free-prompt" placeholder="Optional: ask anything, paste notes, or type specific topics (leave empty to auto-extract ALL from uploaded files)..." style="flex:1;">
          <button class="btn btn-blue" onclick="loadExistingWebUIUploads()">↻ Import From Chat Uploads</button>
        </div>
        <div id="chat-uploads-box" style="margin-top:8px;"></div>
      </div>

      <div class="card" id="study-topics-card" style="display:none;">
        <h3 id="ws-title">Extracted Topics</h3>
        <p class="sub" id="ws-summary"></p>
        <div class="chips" id="topic-chips"></div>
        <div class="row" style="margin-top:10px;">
          <button class="btn" onclick="genFromStudy('all_pack')">🎒 Generate Everything</button>
          <button class="btn btn-blue" onclick="genFromStudy('study_guide')">📘 Study Guide</button>
          <button class="btn btn-blue" onclick="genFromStudy('quiz')">❓ Practice Quiz</button>
          <button class="btn btn-purple" onclick="genFromStudy('exam')">⏱️ Timed Mock Exam</button>
          <button class="btn" onclick="genFromStudy('flashcards')">🗂️ Flashcards + SRS</button>
          <button class="btn btn-blue" onclick="genFromStudy('mindmap')">🗺️ Mind Map</button>
          <button class="btn btn-purple" onclick="genFromStudy('concept_card')">💡 Concept Card</button>
          <button class="btn btn-sec" onclick="genFromStudy('audio_lesson')">🎙️ Audio Lesson</button>
          <button class="btn btn-sec" onclick="genFromStudy('feynman')">🧠 Feynman 3-Tier</button>
          <button class="btn btn-sec" onclick="genFromStudy('socratic')">🧑‍🏫 Socratic Coach</button>
        </div>
      </div>

      <div class="card">
        <h3>In-App Study Output</h3>
        <div id="study-inline-viewer"></div>
        <div id="study-text-output" class="output-box">Upload a file above or enter anything you want to master!</div>
      </div>
    </section>

    <!-- 2. EXAM SIMULATOR -->
    <section id="view-exam" class="view">
      <div class="card">
        <h2>📝 Timed Mock Exam Simulator</h2>
        <div class="row">
          <input type="text" id="exam-topic" placeholder="Topic(s) or leave blank to use active Study files..." style="flex:2;">
          <input type="number" id="exam-num" value="5" min="1" max="30" style="width:90px;" title="Questions">
          <input type="number" id="exam-mins" value="20" min="1" max="180" style="width:90px;" title="Minutes">
          <button class="btn btn-purple" onclick="startExamUI()">Start Timed Exam</button>
          <button class="btn btn-sec" onclick="loadExamHistory()">History</button>
        </div>
        <div id="exam-timer" class="status-bar"></div>
        <div id="exam-container"></div>
      </div>
    </section>

    <!-- 3. SRS FLASHCARDS -->
    <section id="view-srs" class="view">
      <div class="card">
        <h2>🗂️ Spaced Repetition (SM-2) Review &amp; Bilingual Cards</h2>
        <div id="srs-stats-bar" class="grid-2" style="margin-bottom:12px;"></div>
        <div class="row" style="margin-bottom:12px;">
          <button class="btn" onclick="loadSRSDue()">Review Due Cards</button>
          <input type="text" id="bilingual-topic" placeholder="Bilingual flashcards topic (e.g. Spanish Verbs / Greetings)" style="flex:1;">
          <input type="text" id="bilingual-lang" value="Spanish" style="width:120px;">
          <button class="btn btn-blue" onclick="genBilingualUI()">Generate Bilingual</button>
        </div>
        <div id="srs-review-area"></div>
        <div id="bilingual-out" class="output-box" style="margin-top:10px;display:none;"></div>
      </div>
    </section>

    <!-- 4. SOCRATIC TUTOR -->
    <section id="view-socratic" class="view">
      <div class="card">
        <h2>🧑‍🏫 Conversational Socratic Tutor</h2>
        <div class="row">
          <input type="text" id="soc-topic" placeholder="Topic (e.g. Deadlocks, Recursion, Thermodynamics)..." style="flex:1;">
          <button class="btn btn-purple" onclick="startSocraticUI()">Start Coaching</button>
          <button class="btn btn-sec" onclick="hintSocraticUI()">Hint</button>
          <button class="btn btn-red" onclick="endSocraticUI()">End Session</button>
        </div>
        <div id="soc-log" class="output-box" style="margin-top:10px;min-height:240px;">Start a Socratic session to begin guided questioning.</div>
        <div class="row" style="margin-top:10px;">
          <input type="text" id="soc-answer" placeholder="Type your reasoning / answer..." style="flex:1;" onkeydown="if(event.key==='Enter')sendSocraticAnswer()">
          <button class="btn" onclick="sendSocraticAnswer()">Submit Answer</button>
        </div>
      </div>
    </section>

    <!-- 5. MIND MAP VIEWER -->
    <section id="view-mindmap" class="view">
      <div class="card">
        <h2>🗺️ Interactive Mind Map Studio</h2>
        <div class="row">
          <input type="text" id="mm-topic" placeholder="Enter any topic or leave empty to map active uploaded file..." style="flex:1;">
          <button class="btn btn-blue" onclick="genMindMapUI()">Generate Mind Map</button>
        </div>
        <div id="mm-viewer" style="margin-top:12px;"></div>
      </div>
    </section>

    <!-- 6. CONCEPT MEDIA -->
    <section id="view-concepts" class="view">
      <div class="card">
        <h2>💡 Multimodal Concept Cards &amp; Audio Lectures</h2>
        <div class="row">
          <input type="text" id="cm-topic" placeholder="Concept or topic (or active uploaded file)..." style="flex:1;">
          <button class="btn btn-purple" onclick="genConceptCardUI()">Animated Concept Card</button>
          <button class="btn btn-blue" onclick="genAudioLessonUI()">Audio Lecture (.m4a)</button>
        </div>
        <div id="cm-viewer" style="margin-top:12px;"></div>
      </div>
    </section>

    <!-- 7. PROJECTS & RAG -->
    <section id="view-projects" class="view">
      <div class="card">
        <h2>📁 NotebookLM Projects &amp; Hybrid Semantic RAG</h2>
        <div class="row">
          <input type="text" id="proj-new-name" placeholder="New Project name..." style="flex:1;">
          <button class="btn" onclick="createProjectUI()">Create Project</button>
          <button class="btn btn-sec" onclick="loadProjectsUI()">Refresh</button>
        </div>
        <div class="row" style="margin-top:10px;">
          <select id="proj-select" style="flex:1;" onchange="loadProjectSourcesUI()"></select>
          <input type="text" id="proj-rag-query" placeholder="Semantic + FTS5 search across project..." style="flex:2;">
          <button class="btn btn-blue" onclick="searchProjectRAGUI()">Hybrid Search</button>
        </div>
        <div id="proj-sources-out" class="output-box" style="margin-top:10px;">Select a project to inspect sources and search results.</div>
      </div>
    </section>

    <!-- 8. DASHBOARD -->
    <section id="view-dashboard" class="view">
      <div class="card">
        <div class="row" style="justify-content:space-between;">
          <h2>📊 Study Progress Dashboard</h2>
          <button class="btn btn-blue" onclick="loadDashboardUI()">Refresh Dashboard</button>
        </div>
        <div id="dash-viewer" style="margin-top:10px;"></div>
      </div>
    </section>

    <!-- 9. POMODORO -->
    <section id="view-pomodoro" class="view">
      <div class="card">
        <h2>🍅 Pomodoro Study Timer</h2>
        <div class="row">
          <input type="text" id="pomo-topic" value="Exam Study" style="flex:1;">
          <input type="number" id="pomo-mins" value="25" min="1" max="120" style="width:90px;">
          <button class="btn" onclick="startPomodoroUI()">Start</button>
          <button class="btn btn-red" onclick="stopPomodoroUI()">Stop</button>
          <button class="btn btn-sec" onclick="refreshPomodoroUI()">Stats</button>
        </div>
        <div id="pomo-clock" style="font-size:44px;font-weight:800;color:var(--accent);margin:16px 0;">25:00</div>
        <div id="pomo-stats" class="output-box"></div>
      </div>
    </section>

    <!-- 10. DAILY PLANNER -->
    <section id="view-planner" class="view">
      <div class="card">
        <h2>📅 Smart Daily Study Planner</h2>
        <div class="row">
          <input type="text" id="plan-subj" placeholder="Upcoming Exam Subject..." style="flex:1;">
          <input type="text" id="plan-date" placeholder="YYYY-MM-DD" style="width:140px;">
          <button class="btn btn-sec" onclick="addExamDateUI()">Add Exam Date</button>
          <button class="btn btn-blue" onclick="generateDailyPlanUI()">Generate Today's Plan</button>
        </div>
        <div id="planner-out" class="output-box" style="margin-top:12px;"></div>
      </div>
    </section>

    <!-- 11. PHOTO OCR -->
    <section id="view-ocr" class="view">
      <div class="card">
        <h2>📸 Handwriting &amp; Photo OCR (Apple Vision)</h2>
        <div class="row">
          <input type="file" id="ocr-file-input" accept="image/*" style="flex:1;">
          <button class="btn btn-blue" onclick="runPhotoOCRUI(false)">Extract &amp; Save Note</button>
          <button class="btn btn-purple" onclick="runPhotoOCRUI(true)">OCR → Study Topics</button>
        </div>
        <div id="ocr-out" class="output-box" style="margin-top:12px;">Choose any photo, whiteboard snap, or handwritten notes image.</div>
      </div>
    </section>

    <!-- 12. CODE INTERPRETER -->
    <section id="view-code" class="view">
      <div class="card">
        <h2>🐍 Sandboxed Python Code Interpreter &amp; Plotter</h2>
        <textarea id="code-editor">import math
vals = [x**2 for x in range(1, 8)]
print("Squares:", vals)
print("Sum:", sum(vals), "Pi:", round(math.pi, 4))</textarea>
        <div class="row" style="margin-top:8px;">
          <button class="btn" onclick="runCodeUI('execute')">Run Python</button>
          <button class="btn btn-purple" onclick="runCodeUI('plot')">Run as Plot (PNG)</button>
          <input type="text" id="math-expr" placeholder="Quick math eval e.g. sqrt(144)+2**8" style="flex:1;">
          <button class="btn btn-sec" onclick="runCodeUI('math')">Eval Math</button>
        </div>
        <div id="code-plot-viewer" style="margin-top:10px;"></div>
        <div id="code-out" class="output-box" style="margin-top:10px;"></div>
      </div>
    </section>

    <!-- 13. VISUALIZER -->
    <section id="view-visualizer" class="view">
      <div class="card">
        <h2>📈 Data Visualization Engine (SVG / HTML5)</h2>
        <div class="row">
          <select id="viz-type" style="width:140px;">
            <option value="bar">Bar Chart</option>
            <option value="line">Line Chart</option>
            <option value="pie">Pie Chart</option>
            <option value="scatter">Scatter</option>
            <option value="histogram">Histogram</option>
          </select>
          <input type="text" id="viz-title" value="Exam Readiness" style="flex:1;">
          <button class="btn btn-blue" onclick="runVisualizerUI()">Render Chart</button>
        </div>
        <textarea id="viz-json" style="margin-top:8px;">{"labels": ["HTML", "CSS", "JS", "OS", "Algorithms"], "values": [88, 82, 74, 91, 79]}</textarea>
        <div id="viz-viewer" style="margin-top:12px;"></div>
      </div>
    </section>

    <!-- 14. YOUTUBE / TRANSCRIPT -->
    <section id="view-youtube" class="view">
      <div class="card">
        <h2>▶️ YouTube &amp; Lecture Transcript Summarizer</h2>
        <div class="row">
          <input type="text" id="yt-url" placeholder="https://www.youtube.com/watch?v=..." style="flex:1;">
          <button class="btn btn-blue" onclick="runYTUI()">Summarize Video</button>
        </div>
        <textarea id="yt-text" placeholder="Or paste any lecture / podcast transcript here..." style="margin-top:8px;"></textarea>
        <div class="row" style="margin-top:8px;">
          <button class="btn" onclick="runTranscriptUI()">Summarize Pasted Transcript</button>
        </div>
        <div id="yt-out" class="output-box" style="margin-top:12px;"></div>
      </div>
    </section>

    <!-- 15. CLIPBOARD -->
    <section id="view-clipboard" class="view">
      <div class="card">
        <h2>📋 Clipboard History Manager</h2>
        <div class="row">
          <input type="text" id="clip-query" placeholder="Search clipboard history..." style="flex:1;">
          <button class="btn btn-blue" onclick="loadClipboardUI(true)">Search</button>
          <button class="btn" onclick="captureClipboardUI()">Capture Current</button>
          <button class="btn btn-sec" onclick="loadClipboardUI(false)">Show Recent</button>
        </div>
        <div id="clip-out" class="output-box" style="margin-top:12px;"></div>
      </div>
    </section>

    <!-- 16. CALENDAR & MAIL -->
    <section id="view-calendar" class="view">
      <div class="card">
        <h2>📆 Calendar Events &amp; Apple Mail Drafts</h2>
        <div class="row">
          <button class="btn btn-blue" onclick="loadCalendarTodayUI()">Today's Events</button>
          <input type="text" id="cal-topic" placeholder="Study block topic..." style="flex:1;">
          <input type="text" id="cal-date" placeholder="YYYY-MM-DD" style="width:130px;">
          <input type="text" id="cal-time" value="18:00" style="width:85px;">
          <button class="btn" onclick="scheduleStudyCalUI()">Add Study Block</button>
        </div>
        <div id="cal-out" class="output-box" style="margin-top:12px;"></div>
      </div>
    </section>

    <!-- 17. SCREEN RECORDER -->
    <section id="view-recorder" class="view">
      <div class="card">
        <h2>🎥 Screen Recording &amp; Tutorial Maker</h2>
        <div class="row">
          <input type="number" id="rec-sec" value="10" min="3" max="300" style="width:90px;">
          <button class="btn btn-red" onclick="startRecUI()">Start Recording (sec)</button>
          <button class="btn btn-sec" onclick="stopRecUI()">Stop Recording</button>
        </div>
        <div id="rec-viewer" style="margin-top:12px;"></div>
      </div>
    </section>

    <!-- 18. FILE ORGANIZER -->
    <section id="view-organizer" class="view">
      <div class="card">
        <h2>🧹 Smart Downloads Auto-Organizer</h2>
        <div class="row">
          <input type="text" id="org-dir" value="~/Downloads" style="flex:1;">
          <button class="btn btn-sec" onclick="runOrganizerUI('preview')">Preview Plan</button>
          <button class="btn" onclick="runOrganizerUI('organize')">Organize Now</button>
          <button class="btn btn-red" onclick="runOrganizerUI('undo')">Undo Last</button>
        </div>
        <div id="org-out" class="output-box" style="margin-top:12px;"></div>
      </div>
    </section>

    <!-- 19. RESUME BUILDER -->
    <section id="view-resume" class="view">
      <div class="card">
        <h2>📄 Resume / CV Builder</h2>
        <div class="row">
          <select id="res-tpl" style="width:160px;">
            <option value="professional">Professional</option>
            <option value="academic">Academic</option>
            <option value="creative">Creative</option>
            <option value="minimal">Minimal</option>
          </select>
          <button class="btn btn-purple" onclick="runResumeUI()">Generate Resume Inside AU</button>
        </div>
        <textarea id="res-prompt" style="margin-top:8px;" placeholder="Describe your degree, experience, projects &amp; skills, or paste JSON details..."></textarea>
        <div id="res-viewer" style="margin-top:12px;"></div>
      </div>
    </section>

    <!-- 20. MODELS & OPENROUTER -->
    <section id="view-models" class="view">
      <div class="card">
        <h2>☁️ AI Models &amp; OpenRouter Configuration</h2>
        <div class="row">
          <input type="password" id="or-key" placeholder="sk-or-v1-..." style="flex:1;">
          <button class="btn btn-blue" onclick="saveORKeyUI()">Save OpenRouter Key</button>
          <button class="btn btn-sec" onclick="loadModelsUI()">Refresh Models</button>
        </div>
        <div id="models-out" class="output-box" style="margin-top:12px;"></div>
      </div>
    </section>
  </main>

<script>
const state = {
  workspaceId: "",
  topics: [],
  selectedTopics: new Set(),
  examId: "",
  examTimerHandle: null,
  socraticId: "",
  srsCards: [],
  srsIdx: 0,
  srsRevealed: false,
  pomoInterval: null
};

function setStatus(msg) {
  document.getElementById("global-status").innerText = msg;
}

function switchTab(tab) {
  document.querySelectorAll(".nav-btn").forEach(b => b.classList.toggle("active", b.dataset.tab === tab));
  document.querySelectorAll(".view").forEach(v => v.classList.toggle("active", v.id === "view-" + tab));
  if (tab === "dashboard") loadDashboardUI();
  if (tab === "srs") loadSRSDue();
  if (tab === "projects") loadProjectsUI();
  if (tab === "models") loadModelsUI();
  if (tab === "pomodoro") refreshPomodoroUI();
}

document.querySelectorAll(".nav-btn").forEach(btn => {
  btn.addEventListener("click", () => switchTab(btn.dataset.tab));
});

async function api(path, body = null) {
  const opts = body !== null
    ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
    : { method: "GET" };
  const r = await fetch(path, opts);
  return await r.json();
}

function showInAppIframe(targetElId, filePath) {
  const el = document.getElementById(targetElId);
  if (!filePath) { el.innerHTML = ""; return; }
  const url = "/viewer?path=" + encodeURIComponent(filePath);
  el.innerHTML = `<iframe class="inapp" src="${url}"></iframe>`;
}

// File Drag & Drop + Multi-Upload
const dz = document.getElementById("study-dropzone");
const fi = document.getElementById("study-file-input");
dz.addEventListener("click", () => fi.click());
dz.addEventListener("dragover", e => { e.preventDefault(); dz.classList.add("drag"); });
dz.addEventListener("dragleave", () => dz.classList.remove("drag"));
dz.addEventListener("drop", e => {
  e.preventDefault();
  dz.classList.remove("drag");
  if (e.dataTransfer.files.length) uploadStudyFiles(e.dataTransfer.files);
});
fi.addEventListener("change", () => { if (fi.files.length) uploadStudyFiles(fi.files); });

function fileToBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const res = reader.result.split(",")[1] || "";
      resolve({ name: file.name, b64: res });
    };
    reader.onerror = reject;
    reader.readAsDataURL(file);
  });
}

async function uploadStudyFiles(fileList) {
  setStatus("📚 Reading & extracting ALL topics from " + fileList.length + " file(s)...");
  const files = [];
  for (const f of fileList) files.push(await fileToBase64(f));
  const data = await api("/api/study/upload", { files });
  applyWorkspaceData(data);
}

async function loadExistingWebUIUploads() {
  const res = await api("/api/study/webui_uploads");
  const box = document.getElementById("chat-uploads-box");
  if (!res.files || !res.files.length) {
    box.innerHTML = "<span class='sub'>No previous Open WebUI chat uploads found.</span>";
    return;
  }
  box.innerHTML = "<div class='sub'>Click a file previously uploaded in AU chat to analyze ALL its topics:</div><div class='chips'>" +
    res.files.slice(0, 12).map(f =>
      `<span class="chip" onclick='analyzeWebUIFile(${JSON.stringify(f.id)})'>📄 ${escapeHtml(f.filename)}</span>`
    ).join("") + "</div>";
}

async function analyzeWebUIFile(fileId) {
  setStatus("📚 Extracting topics from uploaded chat file...");
  const data = await api("/api/study/upload", { webui_file_ids: [fileId] });
  applyWorkspaceData(data);
}

function applyWorkspaceData(data) {
  if (data.error) { setStatus("❌ " + data.error); return; }
  state.workspaceId = data.workspace_id || "";
  state.topics = data.topic_names || [];
  state.selectedTopics = new Set(); // empty = ALL topics
  document.getElementById("study-topics-card").style.display = "block";
  document.getElementById("ws-title").innerText = "📂 " + (data.title || "Study Set") + " — " + state.topics.length + " Topics Found";
  document.getElementById("ws-summary").innerText = data.summary || "";
  renderTopicChips();
  document.getElementById("study-text-output").innerText =
    `Analyzed ${(data.files || []).join(", ")} (${data.word_count || 0} words).\nDiscovered Topics:\n- ` + state.topics.join("\n- ");
  setStatus("✅ Extracted " + state.topics.length + " topics! Click any generation action below.");
}

function renderTopicChips() {
  const box = document.getElementById("topic-chips");
  const allChip = `<span class="chip ${state.selectedTopics.size === 0 ? 'sel' : ''}" onclick="toggleTopicChip('__ALL__')">✨ ALL Topics (${state.topics.length})</span>`;
  const chips = state.topics.map(t => {
    const sel = state.selectedTopics.has(t) ? "sel" : "";
    return `<span class="chip ${sel}" onclick='toggleTopicChip(${JSON.stringify(t)})'>${escapeHtml(t)}</span>`;
  });
  box.innerHTML = allChip + chips.join("");
}

function toggleTopicChip(t) {
  if (t === "__ALL__") { state.selectedTopics.clear(); }
  else if (state.selectedTopics.has(t)) state.selectedTopics.delete(t);
  else state.selectedTopics.add(t);
  renderTopicChips();
}

async function genFromStudy(mode) {
  const prompt = document.getElementById("study-free-prompt").value.trim();
  const topics = Array.from(state.selectedTopics);
  if (!state.workspaceId && !prompt && !topics.length) {
    setStatus("⚠️ Please upload a file or enter a prompt/topic first.");
    return;
  }
  setStatus("⚙️ Generating `" + mode + "` directly inside AU...");
  const res = await api("/api/study/generate", {
    mode,
    workspace_id: state.workspaceId,
    topics,
    query: prompt
  });
  if (!res.success && res.error) { setStatus("❌ " + res.error); return; }
  const out = res.result || {};
  const viewer = document.getElementById("study-inline-viewer");
  const textBox = document.getElementById("study-text-output");
  viewer.innerHTML = "";

  if (mode === "all_pack") {
    const htmlUrl = out.mindmap?.html_path || out.concept_card?.html_path || "";
    if (htmlUrl) showInAppIframe("study-inline-viewer", htmlUrl);
    textBox.innerText =
      `🎒 COMPLETE STUDY PACK GENERATED:\n` +
      `• Study Guide: ${out.study_guide?.file_path || ""}\n` +
      `• Flashcards: ${out.flashcards?.card_count || 0} cards (${out.flashcards?.srs_imported || 0} added to SRS)\n` +
      `• Mind Map: ${out.mindmap?.html_path || ""}\n` +
      `• Concept Card: ${out.concept_card?.html_path || ""}\n` +
      `• Exam Simulator ID: ${out.exam?.exam_id || ""}\n\n` +
      (out.study_guide?.markdown || "");
  } else if (mode === "exam") {
    state.examId = out.exam_id || "";
    switchTab("exam");
    renderExamQuestions(out);
  } else if (mode === "socratic") {
    state.socraticId = out.session_id || "";
    switchTab("socratic");
    document.getElementById("soc-log").innerText = "Q1: " + (out.question || "");
  } else if (out.html_path) {
    showInAppIframe("study-inline-viewer", out.html_path);
    textBox.innerText = "Interactive view loaded above inside AU (" + out.html_path + ")";
  } else if (out.audio_path) {
    showInAppIframe("study-inline-viewer", out.audio_path);
    textBox.innerText = out.script || "Audio lesson generated.";
  } else {
    textBox.innerText = out.markdown || out.explanation || JSON.stringify(out, null, 2);
  }
  setStatus("✅ Done!");
}

// EXAM SIMULATOR
async function startExamUI() {
  const topic = document.getElementById("exam-topic").value.trim() || state.topics.join(", ") || "General Study";
  const num_questions = parseInt(document.getElementById("exam-num").value || "5", 10);
  const time_limit_min = parseInt(document.getElementById("exam-mins").value || "20", 10);
  setStatus("📝 Generating timed mock exam...");
  const data = await api("/api/exam/start", { topic, num_questions, time_limit_min, workspace_id: state.workspaceId });
  renderExamQuestions(data);
  setStatus("✅ Exam ready!");
}

function renderExamQuestions(exam) {
  state.examId = exam.exam_id;
  if (state.examTimerHandle) clearInterval(state.examTimerHandle);
  let secs = (exam.time_limit_min || 20) * 60;
  const timerEl = document.getElementById("exam-timer");
  state.examTimerHandle = setInterval(() => {
    secs = Math.max(0, secs - 1);
    const m = String(Math.floor(secs / 60)).padStart(2, "0");
    const s = String(secs % 60).padStart(2, "0");
    timerEl.innerText = `⏱️ Time Remaining: ${m}:${s} — Exam ID: ${exam.exam_id}`;
    if (secs === 0) clearInterval(state.examTimerHandle);
  }, 1000);

  const box = document.getElementById("exam-container");
  const qs = exam.questions || [];
  let html = qs.map(q => {
    if (q.options && q.options.length) {
      const opts = q.options.map((opt, idx) =>
        `<label class="opt-lbl"><input type="radio" name="q_${q.num}" value="${escapeHtml(opt)}"> ${escapeHtml(opt)}</label>`
      ).join("");
      return `<div class="q-card"><b>Q${q.num}.</b> ${escapeHtml(q.question)}<div style="margin-top:8px;">${opts}</div></div>`;
    }
    return `<div class="q-card"><b>Q${q.num}.</b> ${escapeHtml(q.question)}<input type="text" id="qtext_${q.num}" placeholder="Type your answer..." style="margin-top:8px;"></div>`;
  }).join("");
  html += `<button class="btn" onclick="submitExamUI(${qs.length})">Submit &amp; Auto-Grade Exam</button>`;
  box.innerHTML = html;
}

async function submitExamUI(totalQs) {
  if (state.examTimerHandle) clearInterval(state.examTimerHandle);
  const answers = {};
  for (let i = 1; i <= totalQs; i++) {
    const checked = document.querySelector(`input[name="q_${i}"]:checked`);
    const txt = document.getElementById(`qtext_${i}`);
    if (checked) answers[String(i)] = checked.value;
    else if (txt) answers[String(i)] = txt.value;
  }
  setStatus("📊 Grading your exam...");
  const res = await api("/api/exam/submit", { exam_id: state.examId, answers });
  const details = (res.results || []).map(r =>
    `Q${r.num} [${r.is_correct ? "✅" : "❌"}]: ${r.question}\n   Your answer: ${r.student_answer} | Expected: ${r.correct_answer}`
  ).join("\n");
  document.getElementById("exam-container").innerHTML =
    `<div class="output-box">🏆 SCORE: ${res.score}/${res.total} (${res.percentage}% — Grade ${res.grade})\nWeak Areas: ${(res.weak_areas || []).join(", ") || "None"}\n\n${details}</div>`;
  setStatus("✅ Exam graded!");
}

async function loadExamHistory() {
  const res = await api("/api/exam/history");
  document.getElementById("exam-container").innerHTML = `<div class="output-box">${escapeHtml(JSON.stringify(res.history || [], null, 2))}</div>`;
}

// SRS FLASHCARDS
async function loadSRSDue() {
  const stats = await api("/api/srs/stats");
  document.getElementById("srs-stats-bar").innerHTML = `
    <div class="stat-tile"><div class="stat-num">${stats.due_today || 0}</div><div class="stat-lbl">Due Today</div></div>
    <div class="stat-tile"><div class="stat-num">${stats.total_cards || 0}</div><div class="stat-lbl">Total Cards</div></div>
    <div class="stat-tile"><div class="stat-num">${stats.mastered || 0}</div><div class="stat-lbl">Mastered</div></div>
    <div class="stat-tile"><div class="stat-num">${stats.review_streak || 0}d</div><div class="stat-lbl">Streak</div></div>`;
  const due = await api("/api/srs/due");
  state.srsCards = due.cards || [];
  state.srsIdx = 0;
  state.srsRevealed = false;
  renderCurrentSRSCard();
}

function renderCurrentSRSCard() {
  const area = document.getElementById("srs-review-area");
  if (!state.srsCards.length || state.srsIdx >= state.srsCards.length) {
    area.innerHTML = `<div class="flash-card"><h3>🎉 All caught up! No cards due right now.</h3><p class="sub">Generate flashcards from a file in Study Hub to add more cards.</p></div>`;
    return;
  }
  const c = state.srsCards[state.srsIdx];
  area.innerHTML = `
    <div class="flash-card">
      <div class="sub">${escapeHtml(c.topic || "General")} • Card ${state.srsIdx + 1} / ${state.srsCards.length}</div>
      <div style="font-size:18px;font-weight:700;">${escapeHtml(c.front)}</div>
      ${state.srsRevealed ? `<div style="font-size:15px;color:#3fb950;border-top:1px solid #30363d;padding-top:12px;">${escapeHtml(c.back)}</div>` : ""}
      <div class="row" style="justify-content:center;">
        ${!state.srsRevealed
          ? `<button class="btn btn-blue" onclick="state.srsRevealed=true;renderCurrentSRSCard()">Reveal Answer</button>`
          : `<button class="btn btn-red" onclick="gradeSRS('${c.card_id}',1)">1 Again</button>
             <button class="btn btn-sec" onclick="gradeSRS('${c.card_id}',3)">3 Hard</button>
             <button class="btn btn-blue" onclick="gradeSRS('${c.card_id}',4)">4 Good</button>
             <button class="btn" onclick="gradeSRS('${c.card_id}',5)">5 Easy</button>`}
      </div>
    </div>`;
}

async function gradeSRS(card_id, quality) {
  await api("/api/srs/grade", { card_id, quality });
  state.srsIdx += 1;
  state.srsRevealed = false;
  renderCurrentSRSCard();
}

async function genBilingualUI() {
  const topic = document.getElementById("bilingual-topic").value.trim() || state.topics.join(", ") || "Everyday Vocabulary";
  const target_lang = document.getElementById("bilingual-lang").value.trim() || "Spanish";
  setStatus("🌍 Generating bilingual flashcards...");
  const res = await api("/api/study/generate", { mode: "bilingual", topics: [topic], target_lang, count: 10 });
  const box = document.getElementById("bilingual-out");
  box.style.display = "block";
  box.innerText = JSON.stringify(res.result?.flashcards || res.result, null, 2);
  setStatus("✅ Bilingual flashcards ready!");
}

// SOCRATIC TUTOR
async function startSocraticUI() {
  const topic = document.getElementById("soc-topic").value.trim() || state.topics.join(", ") || "Core Concepts";
  const res = await api("/api/socratic/start", { topic });
  state.socraticId = res.session_id;
  document.getElementById("soc-log").innerText = `🧑‍🏫 AU Coach (${topic}):\nQ1: ${res.question}\n`;
}

async function sendSocraticAnswer() {
  const inp = document.getElementById("soc-answer");
  const response = inp.value.trim();
  if (!response || !state.socraticId) return;
  inp.value = "";
  const log = document.getElementById("soc-log");
  log.innerText += `\nYou: ${response}\n`;
  const res = await api("/api/socratic/answer", { session_id: state.socraticId, response });
  log.innerText += `\nFeedback (${res.is_correct ? "✅" : "💡"}): ${res.evaluation}\nQ${res.turn}: ${res.next_question}\n`;
  log.scrollTop = log.scrollHeight;
}

async function hintSocraticUI() {
  if (!state.socraticId) return;
  const res = await api("/api/socratic/hint", { session_id: state.socraticId });
  document.getElementById("soc-log").innerText += `\n💡 Hint: ${res.hint}\n`;
}

async function endSocraticUI() {
  if (!state.socraticId) return;
  const res = await api("/api/socratic/end", { session_id: state.socraticId });
  document.getElementById("soc-log").innerText += `\n🏁 Session Ended — Score: ${res.score_pct}%\n${res.recommendation || ""}\n`;
}

// MIND MAP & CONCEPTS
async function genMindMapUI() {
  const t = document.getElementById("mm-topic").value.trim();
  setStatus("🗺️ Building interactive Mind Map...");
  const res = await api("/api/study/generate", { mode: "mindmap", workspace_id: state.workspaceId, topics: t ? [t] : state.topics });
  showInAppIframe("mm-viewer", res.result?.html_path);
  setStatus("✅ Mind Map loaded inside AU!");
}

async function genConceptCardUI() {
  const t = document.getElementById("cm-topic").value.trim();
  setStatus("💡 Generating animated Concept Card...");
  const res = await api("/api/study/generate", { mode: "concept_card", workspace_id: state.workspaceId, topics: t ? [t] : state.topics });
  showInAppIframe("cm-viewer", res.result?.html_path);
  setStatus("✅ Concept Card loaded inside AU!");
}

async function genAudioLessonUI() {
  const t = document.getElementById("cm-topic").value.trim();
  setStatus("🎙️ Synthesizing Audio Lecture (.m4a)...");
  const res = await api("/api/study/generate", { mode: "audio_lesson", workspace_id: state.workspaceId, topics: t ? [t] : state.topics });
  showInAppIframe("cm-viewer", res.result?.audio_path);
  setStatus("✅ Audio Lecture playing inside AU!");
}

// PROJECTS & RAG
async function loadProjectsUI() {
  const res = await api("/api/projects/list");
  const sel = document.getElementById("proj-select");
  sel.innerHTML = (res.projects || []).map(p => `<option value="${escapeHtml(p.id)}">${escapeHtml(p.name)} (${p.source_count || 0} sources)</option>`).join("");
  loadProjectSourcesUI();
}

async function createProjectUI() {
  const name = document.getElementById("proj-new-name").value.trim();
  if (!name) return;
  await api("/api/projects/create", { name });
  document.getElementById("proj-new-name").value = "";
  loadProjectsUI();
}

async function loadProjectSourcesUI() {
  const pid = document.getElementById("proj-select").value;
  if (!pid) return;
  const res = await api("/api/projects/sources?project_id=" + encodeURIComponent(pid));
  document.getElementById("proj-sources-out").innerText = (res.sources || []).map(s => `• [${s.source_type}] ${s.title} (${s.word_count || 0} words)`).join("\n") || "No sources in this project yet.";
}

async function searchProjectRAGUI() {
  const pid = document.getElementById("proj-select").value;
  const query = document.getElementById("proj-rag-query").value.trim();
  if (!query) return;
  const res = await api("/api/projects/query", { project_id: pid, query });
  document.getElementById("proj-sources-out").innerText = (res.chunks || []).map((c, i) => `[${i+1}] (${c.retrieval || 'hybrid'}) ${c.source_title}:\n${c.content}`).join("\n\n---\n\n") || "No matches.";
}

// DASHBOARD
async function loadDashboardUI() {
  setStatus("📊 Refreshing Study Progress Dashboard...");
  const res = await api("/api/dashboard/generate");
  showInAppIframe("dash-viewer", res.html_path);
  setStatus("✅ Dashboard updated inside AU!");
}

// POMODORO
async function startPomodoroUI() {
  const topic = document.getElementById("pomo-topic").value.trim() || "Study";
  const duration_min = parseInt(document.getElementById("pomo-mins").value || "25", 10);
  await api("/api/pomodoro/start", { topic, duration_min });
  refreshPomodoroUI();
}

async function stopPomodoroUI() {
  await api("/api/pomodoro/stop", {});
  refreshPomodoroUI();
}

async function refreshPomodoroUI() {
  const st = await api("/api/pomodoro/status");
  const stats = await api("/api/pomodoro/stats");
  if (st.active) {
    const mins = Math.floor(st.remaining_min || 0);
    const secs = Math.floor(((st.remaining_min || 0) - mins) * 60);
    document.getElementById("pomo-clock").innerText = `${String(mins).padStart(2,'0')}:${String(secs).padStart(2,'0')} (${st.topic})`;
  } else {
    document.getElementById("pomo-clock").innerText = "Idle — Ready to Focus";
  }
  document.getElementById("pomo-stats").innerText = JSON.stringify(stats, null, 2);
}

// PLANNER
async function addExamDateUI() {
  const subject = document.getElementById("plan-subj").value.trim();
  const date = document.getElementById("plan-date").value.trim();
  if (!subject || !date) return;
  const res = await api("/api/planner/exam_date", { subject, date });
  document.getElementById("planner-out").innerText = JSON.stringify(res, null, 2);
}

async function generateDailyPlanUI() {
  setStatus("📅 Building smart daily study plan...");
  const res = await api("/api/planner/daily", { available_hours: 6.0 });
  showInAppIframe("planner-out", res.plan_path);
  setStatus("✅ Daily Plan loaded!");
}

// PHOTO OCR
async function runPhotoOCRUI(toStudy) {
  const file = document.getElementById("ocr-file-input").files[0];
  if (!file) return;
  setStatus("📸 Running Apple Vision OCR...");
  const b64 = await fileToBase64(file);
  const res = await api("/api/ocr/upload", { file: b64, to_study: toStudy });
  document.getElementById("ocr-out").innerText = res.text || res.error || "No text found.";
  if (toStudy && res.workspace) {
    applyWorkspaceData(res.workspace);
    switchTab("study");
  }
  setStatus("✅ OCR Complete!");
}

// CODE INTERPRETER
async function runCodeUI(kind) {
  const code = document.getElementById("code-editor").value;
  if (kind === "math") {
    const res = await api("/api/code/math", { expression: document.getElementById("math-expr").value });
    document.getElementById("code-out").innerText = JSON.stringify(res, null, 2);
    return;
  }
  const endpoint = kind === "plot" ? "/api/code/plot" : "/api/code/execute";
  const res = await api(endpoint, { code });
  if (res.image_path) showInAppIframe("code-plot-viewer", res.image_path);
  document.getElementById("code-out").innerText = (res.stdout || "") + (res.return_value ? "\nReturn: " + res.return_value : "") + (res.stderr ? "\nStderr:\n" + res.stderr : "");
}

// VISUALIZER
async function runVisualizerUI() {
  const data = JSON.parse(document.getElementById("viz-json").value);
  const res = await api("/api/visualizer/chart", {
    data,
    chart_type: document.getElementById("viz-type").value,
    title: document.getElementById("viz-title").value
  });
  showInAppIframe("viz-viewer", res.html_path);
}

// YOUTUBE
async function runYTUI() {
  setStatus("▶️ Summarizing YouTube video...");
  const res = await api("/api/youtube/summarize", { url: document.getElementById("yt-url").value.trim() });
  document.getElementById("yt-out").innerText = res.summary || JSON.stringify(res, null, 2);
  setStatus("✅ Done!");
}

async function runTranscriptUI() {
  setStatus("▶️ Summarizing pasted transcript...");
  const res = await api("/api/youtube/summarize", { text: document.getElementById("yt-text").value.trim() });
  document.getElementById("yt-out").innerText = res.summary || JSON.stringify(res, null, 2);
  setStatus("✅ Done!");
}

// CLIPBOARD
async function captureClipboardUI() {
  await api("/api/clipboard/capture", {});
  loadClipboardUI(false);
}

async function loadClipboardUI(isSearch) {
  const q = document.getElementById("clip-query").value.trim();
  const res = await api(isSearch && q ? "/api/clipboard/search?q=" + encodeURIComponent(q) : "/api/clipboard/history");
  document.getElementById("clip-out").innerText = (res.entries || []).map(e => `#${e.id} [${e.content_type}] ${e.timestamp}\n${e.content_preview}`).join("\n\n---\n\n") || "Clipboard history empty.";
}

// CALENDAR
async function loadCalendarTodayUI() {
  const res = await api("/api/calendar/today");
  document.getElementById("cal-out").innerText = JSON.stringify(res, null, 2);
}

async function scheduleStudyCalUI() {
  const res = await api("/api/calendar/study", {
    topic: document.getElementById("cal-topic").value.trim() || "Study Block",
    date: document.getElementById("cal-date").value.trim(),
    start_time: document.getElementById("cal-time").value.trim() || "18:00"
  });
  document.getElementById("cal-out").innerText = JSON.stringify(res, null, 2);
}

// RECORDER
async function startRecUI() {
  setStatus("🎥 Recording screen...");
  const duration = parseInt(document.getElementById("rec-sec").value || "10", 10);
  const res = await api("/api/screen/start", { duration });
  if (res.recording_path) showInAppIframe("rec-viewer", res.recording_path);
  setStatus("✅ Recording saved!");
}

async function stopRecUI() {
  const res = await api("/api/screen/stop", {});
  if (res.recording_path) showInAppIframe("rec-viewer", res.recording_path);
}

// ORGANIZER
async function runOrganizerUI(action) {
  const directory = document.getElementById("org-dir").value.trim() || "~/Downloads";
  const res = await api("/api/organizer/" + action, { directory });
  document.getElementById("org-out").innerText = JSON.stringify(res, null, 2);
}

// RESUME
async function runResumeUI() {
  setStatus("📄 Building Resume...");
  const res = await api("/api/resume/generate", {
    prompt: document.getElementById("res-prompt").value.trim(),
    template: document.getElementById("res-tpl").value
  });
  if (res.html_path) showInAppIframe("res-viewer", res.html_path);
  setStatus("✅ Resume rendered inside AU!");
}

// MODELS & OPENROUTER
async function loadModelsUI() {
  const res = await api("/api/models/overview");
  document.getElementById("models-out").innerText = JSON.stringify(res, null, 2);
}

async function saveORKeyUI() {
  const key = document.getElementById("or-key").value.trim();
  if (!key) return;
  await api("/api/models/set_key", { key });
  document.getElementById("or-key").value = "";
  loadModelsUI();
}

function escapeHtml(s) {
  return String(s || "").replace(/[&<>'"]/g, c => ({ "&":"&amp;", "<":"&lt;", ">":"&gt;", "'":"&#39;", '"':"&quot;" }[c]));
}

// Deep-link boot params
(async function boot() {
  const params = new URLSearchParams(window.location.search);
  const hashTab = (window.location.hash || "").replace("#", "");
  if (hashTab) switchTab(hashTab);
  const ws = params.get("ws");
  if (ws) {
    const data = await api("/api/study/workspace?id=" + encodeURIComponent(ws));
    if (data && !data.error) applyWorkspaceData(data);
  }
  const ex = params.get("exam");
  if (ex) {
    switchTab("exam");
  }
})();
</script>
</body>
</html>
"""


class AUStudioHandler(BaseHTTPRequestHandler):
    """HTTP handler serving AU Study Studio UI and JSON endpoints for all 18 Tier 1-3 tools."""

    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):
        pass  # Keep stdout/logs clean

    def _send(self, status: int, content_type: str, body: bytes):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, data: Any, status: int = 200):
        self._send(status, "application/json; charset=utf-8", _safe_json(data))

    def _read_json(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return {}

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        path = parsed.path

        if path == "/health":
            return self._send_json({"status": "ok", "service": "au-studio"})
        if path == "/" or path == "/index.html":
            return self._send(200, "text/html; charset=utf-8", STUDIO_HTML.encode("utf-8"))
        if path == "/viewer":
            fp = (qs.get("path") or [""])[0]
            return self._send(200, "text/html; charset=utf-8", _render_file_viewer_html(fp))
        if path == "/raw":
            fp = (qs.get("path") or [""])[0]
            abs_p = os.path.abspath(os.path.expanduser(fp))
            if not _is_safe_path(abs_p) or not os.path.isfile(abs_p):
                return self._send(404, "text/plain", b"Not found")
            ctype, _ = mimetypes.guess_type(abs_p)
            with open(abs_p, "rb") as f:
                return self._send(200, ctype or "application/octet-stream", f.read())

        try:
            if path == "/api/study/webui_uploads":
                from au_study_engine import AUStudyEngine
                return self._send_json({"files": AUStudyEngine().list_webui_uploads()})

            if path == "/api/study/workspace":
                from au_study_engine import AUStudyEngine
                wid = (qs.get("id") or [""])[0]
                ws = AUStudyEngine().get_workspace(wid)
                if not ws:
                    return self._send_json({"error": "Workspace not found"}, 404)
                ws["topic_names"] = [t["name"] if isinstance(t, dict) else str(t) for t in ws.get("topics", [])]
                return self._send_json(ws)

            if path == "/api/exam/history":
                from au_exam_sim import AUExamSimulator
                return self._send_json({"history": AUExamSimulator().history(limit=20)})

            if path == "/api/srs/stats":
                from au_srs import AUSRSScheduler
                return self._send_json(AUSRSScheduler().stats())

            if path == "/api/srs/due":
                from au_srs import AUSRSScheduler
                return self._send_json({"cards": AUSRSScheduler().review_today()})

            if path == "/api/projects/list":
                from au_projects import AUProjectHub
                return self._send_json({"projects": AUProjectHub().list_projects()})

            if path == "/api/projects/sources":
                from au_projects import AUProjectHub
                pid = (qs.get("project_id") or [""])[0]
                return self._send_json({"sources": AUProjectHub().list_sources(pid)})

            if path == "/api/dashboard/generate":
                from au_dashboard import AUDashboard
                return self._send_json(AUDashboard().generate(auto_open=False))

            if path == "/api/pomodoro/status":
                from au_pomodoro import AUPomodoroTimer
                return self._send_json(AUPomodoroTimer().status())

            if path == "/api/pomodoro/stats":
                from au_pomodoro import AUPomodoroTimer
                return self._send_json(AUPomodoroTimer().stats())

            if path == "/api/clipboard/history":
                from au_clipboard import AUClipboardManager
                return self._send_json({"entries": AUClipboardManager().history(limit=30)})

            if path == "/api/clipboard/search":
                from au_clipboard import AUClipboardManager
                q = (qs.get("q") or [""])[0]
                return self._send_json({"entries": AUClipboardManager().search(q, limit=20)})

            if path == "/api/calendar/today":
                from au_calendar import AUCalendarEngine
                return self._send_json(AUCalendarEngine().today_events())

            if path == "/api/models/overview":
                from au_multimodel import AUMultiModelEngine
                return self._send_json(AUMultiModelEngine().get_models_overview())

        except Exception as e:
            return self._send_json({"error": str(e)}, 500)

        return self._send_json({"error": "Not found"}, 404)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        data = self._read_json()

        try:
            if path == "/api/study/upload":
                from au_study_engine import AUStudyEngine
                eng = AUStudyEngine()
                saved_paths = []
                for fobj in data.get("files", []):
                    fname = os.path.basename(fobj.get("name") or "upload.txt")
                    raw = base64.b64decode(fobj.get("b64") or "")
                    dest = os.path.join(eng.UPLOAD_COPY_DIR, f"{int(os.times()[4]*1000)}_{fname}")
                    with open(dest, "wb") as fh:
                        fh.write(raw)
                    saved_paths.append(dest)
                webui_files = [{"id": fid} for fid in data.get("webui_file_ids", [])]
                res = eng.analyze_sources(file_paths=saved_paths, webui_files=webui_files, use_llm=True)
                res.pop("context_text", None)
                return self._send_json(res)

            if path == "/api/study/generate":
                from au_study_engine import AUStudyEngine
                res = AUStudyEngine().generate(
                    mode=data.get("mode", "study_guide"),
                    workspace_id=data.get("workspace_id", ""),
                    topics=data.get("topics") or [],
                    query=data.get("query", ""),
                    project_id=data.get("project_id", ""),
                    count=int(data.get("count", 10)),
                    target_lang=data.get("target_lang", "Spanish"),
                )
                return self._send_json(res)

            if path == "/api/exam/start":
                from au_study_engine import AUStudyEngine
                out = AUStudyEngine().generate(
                    mode="exam",
                    workspace_id=data.get("workspace_id", ""),
                    query=data.get("topic", "General"),
                    count=int(data.get("num_questions", 5)),
                    time_limit_min=int(data.get("time_limit_min", 20)),
                )
                return self._send_json(out["result"])

            if path == "/api/exam/submit":
                from au_exam_sim import AUExamSimulator
                return self._send_json(AUExamSimulator().submit_answers(data.get("exam_id", ""), data.get("answers", {})))

            if path == "/api/srs/grade":
                from au_srs import AUSRSScheduler
                return self._send_json(AUSRSScheduler().grade_card(data["card_id"], int(data["quality"])))

            if path == "/api/socratic/start":
                from au_socratic import AUSocraticTutor
                return self._send_json(AUSocraticTutor().start(data.get("topic", "General")))

            if path == "/api/socratic/answer":
                from au_socratic import AUSocraticTutor
                return self._send_json(AUSocraticTutor().answer(data["session_id"], data["response"]))

            if path == "/api/socratic/hint":
                from au_socratic import AUSocraticTutor
                return self._send_json(AUSocraticTutor().hint(data["session_id"]))

            if path == "/api/socratic/end":
                from au_socratic import AUSocraticTutor
                return self._send_json(AUSocraticTutor().end_session(data["session_id"]))

            if path == "/api/projects/create":
                from au_projects import AUProjectHub
                pid = AUProjectHub().create_project(data.get("name", "Study Project"))
                return self._send_json({"id": pid})

            if path == "/api/projects/query":
                from au_projects import AUProjectHub
                chunks = AUProjectHub().query_project(data.get("project_id", ""), data.get("query", ""), top_k=6)
                return self._send_json({"chunks": chunks})

            if path == "/api/pomodoro/start":
                from au_pomodoro import AUPomodoroTimer
                return self._send_json(AUPomodoroTimer().start(topic=data.get("topic", "Study"), duration_min=int(data.get("duration_min", 25))))

            if path == "/api/pomodoro/stop":
                from au_pomodoro import AUPomodoroTimer
                return self._send_json(AUPomodoroTimer().stop())

            if path == "/api/planner/exam_date":
                from au_planner_daily import AUDailyPlanner
                return self._send_json(AUDailyPlanner().add_exam_date(data["subject"], data["date"]))

            if path == "/api/planner/daily":
                from au_planner_daily import AUDailyPlanner
                return self._send_json(AUDailyPlanner().daily_plan(available_hours=float(data.get("available_hours", 6.0))))

            if path == "/api/ocr/upload":
                from au_photo_ocr import AUPhotoOCR
                from au_study_engine import AUStudyEngine
                fobj = data.get("file", {})
                fname = os.path.basename(fobj.get("name") or "ocr.png")
                dest = os.path.join(AUStudyEngine.UPLOAD_COPY_DIR, f"ocr_{fname}")
                with open(dest, "wb") as fh:
                    fh.write(base64.b64decode(fobj.get("b64") or ""))
                ocr_res = AUPhotoOCR().ocr_to_notes(dest, title=os.path.splitext(fname)[0])
                if data.get("to_study"):
                    ws = AUStudyEngine().analyze_sources(file_paths=[dest], use_llm=True)
                    ws.pop("context_text", None)
                    ocr_res["workspace"] = ws
                return self._send_json(ocr_res)

            if path == "/api/code/execute":
                from au_code_interpreter import AUCodeInterpreter
                return self._send_json(AUCodeInterpreter().execute(data.get("code", "")))

            if path == "/api/code/plot":
                from au_code_interpreter import AUCodeInterpreter
                return self._send_json(AUCodeInterpreter().plot(data.get("code", "")))

            if path == "/api/code/math":
                from au_code_interpreter import AUCodeInterpreter
                return self._send_json(AUCodeInterpreter().math_eval(data.get("expression", "")))

            if path == "/api/visualizer/chart":
                from au_visualizer import AUVisualizer
                return self._send_json(AUVisualizer().visualize_data(data.get("data", {}), chart_type=data.get("chart_type", "bar"), title=data.get("title", "Chart")))

            if path == "/api/youtube/summarize":
                from au_yt_summarizer import AUTranscriptSummarizer
                yt = AUTranscriptSummarizer()
                if data.get("url"):
                    return self._send_json(yt.summarize_youtube(data["url"]))
                return self._send_json(yt.summarize_transcript(data.get("text", ""), title=data.get("title", "Transcript")))

            if path == "/api/clipboard/capture":
                from au_clipboard import AUClipboardManager
                return self._send_json(AUClipboardManager().capture())

            if path == "/api/calendar/study":
                from au_calendar import AUCalendarEngine
                return self._send_json(AUCalendarEngine().schedule_study(data.get("topic", "Study"), data.get("date", "2026-12-01"), start_time=data.get("start_time", "18:00")))

            if path == "/api/screen/start":
                from au_screen_record import AUScreenRecorder
                return self._send_json(AUScreenRecorder().start(duration=int(data.get("duration", 10))))

            if path == "/api/screen/stop":
                from au_screen_record import AUScreenRecorder
                return self._send_json(AUScreenRecorder().stop())

            if path == "/api/organizer/preview":
                from au_file_organizer import AUFileOrganizer
                return self._send_json(AUFileOrganizer().preview(directory=data.get("directory", "~/Downloads")))

            if path == "/api/organizer/organize":
                from au_file_organizer import AUFileOrganizer
                return self._send_json(AUFileOrganizer().organize(directory=data.get("directory", "~/Downloads")))

            if path == "/api/organizer/undo":
                from au_file_organizer import AUFileOrganizer
                return self._send_json(AUFileOrganizer().undo_last())

            if path == "/api/resume/generate":
                from au_resume import AUResumeBuilder
                rb = AUResumeBuilder()
                p = (data.get("prompt") or "").strip()
                tpl = data.get("template", "professional")
                if p.startswith("{"):
                    return self._send_json(rb.generate(json.loads(p), template=tpl))
                return self._send_json(rb.from_prompt(p or "Experienced Engineer", template=tpl))

            if path == "/api/models/set_key":
                from au_multimodel import AUMultiModelEngine
                AUMultiModelEngine().set_api_key(data.get("key", ""))
                return self._send_json({"ok": True})

        except Exception as e:
            return self._send_json({"error": str(e)}, 500)

        return self._send_json({"error": "Unknown POST endpoint"}, 404)


def _prewarm_embeddings():
    try:
        from au_embeddings import AUEmbeddingEngine
        AUEmbeddingEngine()._get_st_model()
    except Exception:
        pass


def run_server(port: int = STUDIO_PORT):
    import threading
    threading.Thread(target=_prewarm_embeddings, daemon=True).start()
    server = ThreadingHTTPServer(("127.0.0.1", port), AUStudioHandler)
    print(f"🎓 AU Studio Server listening on http://127.0.0.1:{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    p = int(sys.argv[1]) if len(sys.argv) > 1 else STUDIO_PORT
    run_server(p)
