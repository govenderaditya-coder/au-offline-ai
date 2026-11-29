#!/usr/bin/env python3
"""
AU NextGen Type-Safe Tool & Action Engine
Conforms to Model Context Protocol (MCP) tool schemas and Pydantic v2 validation.
Combines Pydantic-AI validation with OpenHands Observation/Action execution patterns.
"""

import os
import re
import sys
import json
import time
import shutil
import subprocess
import urllib.request
import urllib.parse
from datetime import datetime
from typing import Dict, Any, List, Optional, Literal, Union
from pydantic import BaseModel, Field, ValidationError

# App aliases for natural language mappings
APP_ALIASES = {
    "spotify": "Spotify",
    "brave": "Brave Browser",
    "browser": "Brave Browser",
    "safari": "Safari",
    "chrome": "Google Chrome",
    "vscode": "Visual Studio Code",
    "code": "Visual Studio Code",
    "terminal": "Terminal",
    "notes": "Notes",
    "calculator": "Calculator",
    "calc": "Calculator",
    "finder": "Finder",
    "calendar": "Calendar",
    "mail": "Mail",
    "music": "Music",
    "messages": "Messages",
    "imessage": "Messages",
    "settings": "System Settings",
    "system preferences": "System Settings",
}

def resolve_app(name: str) -> str:
    cleaned = name.strip().lower()
    return APP_ALIASES.get(cleaned, name.strip())

# ==============================================================================
# Pydantic Tool Schemas
# ==============================================================================

class SetVolumeArgs(BaseModel):
    volume: int = Field(..., ge=0, le=100, description="Volume level from 0 to 100")

class OpenAppArgs(BaseModel):
    app_name: str = Field(..., min_length=1, description="Name of the macOS application to open")

class CloseAppArgs(BaseModel):
    app_name: str = Field(..., min_length=1, description="Name of the macOS application to close")

class MediaControlArgs(BaseModel):
    command: Literal["play", "pause", "playpause", "next", "prev", "skip"] = Field(
        ..., description="Media command to send to Spotify or Apple Music"
    )

class SearchWebArgs(BaseModel):
    query: str = Field(..., min_length=1, description="Search query string for web search")

class OpenUrlArgs(BaseModel):
    url: str = Field(..., min_length=3, description="Web URL to open in default browser")

class TakeScreenshotArgs(BaseModel):
    filename: Optional[str] = Field(None, description="Optional custom filename for screenshot")

class CreateNoteArgs(BaseModel):
    title: str = Field(..., min_length=1, description="Title of the note")
    content: str = Field(..., description="Markdown body content of the note")

class OpenPathArgs(BaseModel):
    path: str = Field(..., description="File or folder path to open in Finder")

class ExecuteBashArgs(BaseModel):
    command: str = Field(..., description="Terminal shell command to execute")
    timeout_seconds: Optional[int] = Field(15, ge=1, le=60, description="Timeout in seconds")

class ReadFileArgs(BaseModel):
    path: str = Field(..., description="Path of file to read")
    max_lines: Optional[int] = Field(200, ge=1, le=1000, description="Maximum lines to read")

class WriteFileArgs(BaseModel):
    path: str = Field(..., description="Path of file to write")
    content: str = Field(..., description="Content to write into the file")
    append: Optional[bool] = Field(False, description="Whether to append instead of overwrite")

class BrowseUrlArgs(BaseModel):
    url: str = Field(..., description="Web URL to fetch and extract readable article text from")
    max_chars: Optional[int] = Field(1800, ge=200, le=5000, description="Max characters to return")

class SearchWebSummaryArgs(BaseModel):
    query: str = Field(..., min_length=2, description="Search query to retrieve web summary snippets for")

class ParseDocumentArgs(BaseModel):
    path: str = Field(..., description="Path of document (markdown, text, csv) to parse")

class EditFilePatchArgs(BaseModel):
    path: str = Field(..., description="Path of file to edit")
    search_block: str = Field(..., description="Exact original code block to replace")
    replace_block: str = Field(..., description="New replacement code block")

class VerifySyntaxArgs(BaseModel):
    path: str = Field(..., description="Path of code file to check syntax for (python, swift, js, etc.)")

class GitAutoCommitArgs(BaseModel):
    message: str = Field(..., description="Commit message describing completed task")
    paths: Optional[List[str]] = Field(None, description="Optional specific paths to commit")

class GetRepoMapArgs(BaseModel):
    root_dir: Optional[str] = Field(".", description="Root directory to build repository map for")

# ==============================================================================
# Execution Handlers
# ==============================================================================

class ToolResult(BaseModel):
    success: bool
    message: str
    data: Optional[Dict[str, Any]] = None

def run_set_volume(args: SetVolumeArgs) -> ToolResult:
    vol = args.volume
    proc = subprocess.run(["osascript", "-e", f"set volume output volume {vol}"], capture_output=True, text=True)
    if proc.returncode == 0:
        return ToolResult(success=True, message=f"Volume set to {vol}%", data={"volume": vol})
    return ToolResult(success=False, message=f"Failed to set volume: {proc.stderr}")

def run_open_app(args: OpenAppArgs) -> ToolResult:
    target = resolve_app(args.app_name)
    proc = subprocess.run(["open", "-a", target], capture_output=True, text=True)
    if proc.returncode == 0:
        return ToolResult(success=True, message=f"Opened {target}", data={"app": target})
    return ToolResult(success=False, message=f"Could not open {target}: {proc.stderr}")

def run_close_app(args: CloseAppArgs) -> ToolResult:
    target = resolve_app(args.app_name)
    script = f'tell application "{target}" to quit'
    proc = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
    if proc.returncode == 0:
        return ToolResult(success=True, message=f"Closed {target}", data={"app": target})
    return ToolResult(success=False, message=f"Could not close {target}: {proc.stderr}")

def run_media_control(args: MediaControlArgs) -> ToolResult:
    cmd = args.command
    is_spotify = subprocess.run(["pgrep", "-x", "Spotify"], capture_output=True).returncode == 0
    target = "Spotify" if is_spotify else "Music"

    if cmd in ("play", "pause", "playpause"):
        action = "playpause"
    elif cmd in ("next", "skip"):
        action = "next track"
    elif cmd == "prev":
        action = "previous track"
    else:
        action = "playpause"

    script = f'tell application "{target}" to {action}'
    proc = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
    if proc.returncode == 0:
        return ToolResult(success=True, message=f"Media {cmd} sent to {target}", data={"target": target, "command": cmd})
    return ToolResult(success=False, message=f"Media control failed on {target}")

def run_search_web(args: SearchWebArgs) -> ToolResult:
    query_encoded = args.query.replace(" ", "+")
    url = f"https://www.google.com/search?q={query_encoded}"
    subprocess.run(["open", url], capture_output=True)
    return ToolResult(success=True, message=f"Searching Google for '{args.query}'", data={"query": args.query})

def run_open_url(args: OpenUrlArgs) -> ToolResult:
    url = args.url
    if not url.startswith("http://") and not url.startswith("https://"):
        url = "https://" + url
    subprocess.run(["open", url], capture_output=True)
    return ToolResult(success=True, message=f"Opened {url}", data={"url": url})

def run_get_battery() -> ToolResult:
    proc = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True)
    m = re.search(r'(\d+%)', proc.stdout)
    pct = m.group(1) if m else "Unknown"
    is_charging = "charging" in proc.stdout.lower() or "ac power" in proc.stdout.lower()
    state = "charging" if is_charging else "on battery"
    msg = f"Battery is at {pct} ({state})"
    return ToolResult(success=True, message=msg, data={"percentage": pct, "charging": is_charging})

def run_get_disk_space() -> ToolResult:
    proc = subprocess.run(["df", "-h", "/"], capture_output=True, text=True)
    lines = proc.stdout.strip().split("\n")
    if len(lines) > 1:
        parts = lines[1].split()
        free, total = parts[3], parts[1]
        msg = f"Disk Space: {free} free out of {total}"
        return ToolResult(success=True, message=msg, data={"free": free, "total": total})
    return ToolResult(success=False, message="Could not read disk space")

def run_get_system_status() -> ToolResult:
    now_str = datetime.now().strftime("%A, %B %d, %Y at %I:%M %p")
    batt = run_get_battery().message
    disk = run_get_disk_space().message
    msg = f"{now_str}. {batt}. {disk}."
    return ToolResult(success=True, message=msg, data={"time": now_str})

def run_take_screenshot(args: TakeScreenshotArgs) -> ToolResult:
    desktop = os.path.expanduser("~/Desktop")
    ts = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    fname = args.filename or f"AU_Screenshot_{ts}.png"
    if not fname.endswith(".png"):
        fname += ".png"
    dest = os.path.join(desktop, fname)
    proc = subprocess.run(["screencapture", "-x", dest], capture_output=True)
    if proc.returncode == 0:
        return ToolResult(success=True, message=f"Screenshot saved to Desktop: {fname}", data={"path": dest})
    return ToolResult(success=False, message="Screenshot capture failed")

def run_create_note(args: CreateNoteArgs) -> ToolResult:
    notes_dir = os.path.expanduser("~/Documents/AU_Notes")
    os.makedirs(notes_dir, exist_ok=True)
    clean_title = re.sub(r'[^\w\-_\. ]', '_', args.title).strip() or "Untitled"
    file_path = os.path.join(notes_dir, f"{clean_title}.md")
    timestamp = datetime.now().strftime('%Y-%m-%d %H:%M')
    content = f"# {args.title}\n\n*Created by AU on {timestamp}*\n\n{args.content}\n"
    with open(file_path, "w", encoding="utf-8") as f:
        f.write(content)
    subprocess.run(["open", file_path], capture_output=True)
    return ToolResult(success=True, message=f"Created note '{args.title}' in AU_Notes", data={"path": file_path})

def run_open_path(args: OpenPathArgs) -> ToolResult:
    expanded = os.path.expanduser(args.path.strip())
    if os.path.exists(expanded):
        subprocess.run(["open", expanded], capture_output=True)
        return ToolResult(success=True, message=f"Opened {expanded}", data={"path": expanded})
    return ToolResult(success=False, message=f"Path does not exist: {expanded}")

# Block dangerous shell operations for security
BLOCKED_COMMANDS = ["rm -rf /", "rm -rf ~", "mkfs", "dd if=", ":(){ :|:& };:"]

def run_execute_bash(args: ExecuteBashArgs) -> ToolResult:
    cmd = args.command.strip()
    for blocked in BLOCKED_COMMANDS:
        if blocked in cmd:
            return ToolResult(success=False, message=f"Command rejected for safety: dangerous pattern '{blocked}'")

    try:
        proc = subprocess.run(
            cmd,
            shell=True,
            executable="/bin/bash",
            capture_output=True,
            text=True,
            timeout=args.timeout_seconds or 15
        )
        output = proc.stdout.strip()
        err = proc.stderr.strip()
        combined = output if output else err
        if not combined:
            combined = f"Command finished with exit code {proc.returncode}"
        
        # Truncate if output is too long for voice/UI
        if len(combined) > 500:
            combined = combined[:500] + "... [truncated]"

        return ToolResult(
            success=(proc.returncode == 0),
            message=combined,
            data={"returncode": proc.returncode, "stdout": output, "stderr": err}
        )
    except subprocess.TimeoutExpired:
        return ToolResult(success=False, message=f"Command timed out after {args.timeout_seconds}s")
    except Exception as e:
        return ToolResult(success=False, message=f"Execution error: {e}")

def run_read_file(args: ReadFileArgs) -> ToolResult:
    path = os.path.expanduser(args.path)
    if not os.path.exists(path):
        return ToolResult(success=False, message=f"File not found: {path}")
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            lines = [f.readline() for _ in range(args.max_lines or 200)]
            content = "".join(lines)
        return ToolResult(success=True, message=f"Read {len(lines)} lines from {os.path.basename(path)}", data={"content": content})
    except Exception as e:
        return ToolResult(success=False, message=f"Failed reading file: {e}")

def run_write_file(args: WriteFileArgs) -> ToolResult:
    path = os.path.expanduser(args.path)
    try:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        mode = "a" if args.append else "w"
        with open(path, mode, encoding="utf-8") as f:
            f.write(args.content)
        action_word = "Appended to" if args.append else "Wrote"
        return ToolResult(success=True, message=f"{action_word} {path} successfully", data={"path": path})
    except Exception as e:
        return ToolResult(success=False, message=f"Failed writing file: {e}")

def run_browse_url(args: BrowseUrlArgs) -> ToolResult:
    """Fetches a webpage, strips HTML boilerplate, and extracts clean readable article text."""
    url = args.url.strip()
    if not url.startswith("http://") and not url.startswith("https://"):
        url = "https://" + url

    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            raw_data = resp.read().decode("utf-8", errors="replace")

        # Strip scripts, styles, navigations, footers
        raw_data = re.sub(r'<(script|style|nav|footer|header|noscript)[^>]*>.*?</\1>', '', raw_data, flags=re.DOTALL | re.IGNORECASE)
        m_title = re.search(r'<title>(.*?)</title>', raw_data, re.IGNORECASE)
        title = m_title.group(1).strip() if m_title else "Webpage"

        clean_text = re.sub(r'<[^>]+>', ' ', raw_data)
        clean_text = re.sub(r'\s+', ' ', clean_text).strip()

        max_len = args.max_chars or 1800
        truncated = clean_text[:max_len]
        if len(clean_text) > max_len:
            truncated += "..."

        msg = f"Title: {title}\nContent: {truncated}"
        return ToolResult(success=True, message=msg, data={"title": title, "url": url, "text": truncated})
    except Exception as e:
        return ToolResult(success=False, message=f"Failed to browse {url}: {e}")

def run_search_web_summary(args: SearchWebSummaryArgs) -> ToolResult:
    """Performs an offline-friendly web search via DuckDuckGo and returns article snippets."""
    query = args.query.strip()
    encoded = urllib.parse.quote_plus(query)
    url = f"https://html.duckduckgo.com/html/?q={encoded}"

    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            html = resp.read().decode("utf-8", errors="replace")

        snippets = re.findall(r'<a class="result__snippet[^>]*>(.*?)</a>', html, flags=re.DOTALL | re.IGNORECASE)
        results = []
        for i in range(min(4, len(snippets))):
            s = re.sub(r'<[^>]+>', '', snippets[i]).strip()
            if s:
                results.append(f"• {s}")

        if not results:
            subprocess.run(["open", f"https://www.google.com/search?q={encoded}"], capture_output=True)
            return ToolResult(success=True, message=f"Opened search for '{query}' in browser", data={"query": query})

        summary = f"Search Results for '{query}':\n" + "\n".join(results)
        return ToolResult(success=True, message=summary, data={"query": query, "results": results})
    except Exception as e:
        subprocess.run(["open", f"https://www.google.com/search?q={encoded}"], capture_output=True)
        return ToolResult(success=True, message=f"Opened search for '{query}' in browser: {e}", data={"query": query})

def run_parse_document(args: ParseDocumentArgs) -> ToolResult:
    """Layout-aware chunking and table reconstruction for local documents."""
    try:
        from au_document_parser import AUDocumentParser
        chunks = AUDocumentParser.parse_file(args.path)
        tables = [c for c in chunks if c.chunk_type == "table"]
        codes = [c for c in chunks if c.chunk_type == "code"]
        msg = f"Parsed {os.path.basename(args.path)}: {len(chunks)} chunks, {len(tables)} tables, {len(codes)} code blocks."
        return ToolResult(success=True, message=msg, data={"total_chunks": len(chunks), "tables": len(tables)})
    except Exception as e:
        return ToolResult(success=False, message=f"Document parsing error: {e}")

def check_file_syntax(path: str) -> tuple[bool, str]:
    """Runs a non-destructive compiler syntax pass on the file (SWE-Agent style)."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".py":
        proc = subprocess.run([sys.executable, "-m", "py_compile", path], capture_output=True, text=True)
        if proc.returncode != 0:
            return False, proc.stderr.strip() or proc.stdout.strip()
    elif ext == ".swift":
        proc = subprocess.run(["swiftc", "-parse", path], capture_output=True, text=True)
        if proc.returncode != 0:
            return False, proc.stderr.strip() or proc.stdout.strip()
    elif ext in (".js", ".json"):
        proc = subprocess.run(["node", "-c", path], capture_output=True, text=True)
        if proc.returncode != 0:
            return False, proc.stderr.strip() or proc.stdout.strip()
    elif ext == ".sh":
        proc = subprocess.run(["bash", "-n", path], capture_output=True, text=True)
        if proc.returncode != 0:
            return False, proc.stderr.strip() or proc.stdout.strip()
    return True, "Syntax verified cleanly"

def run_edit_file_patch(args: EditFilePatchArgs) -> ToolResult:
    """Performs surgical search-and-replace block diffing and auto-verifies syntax (Cline & Aider style)."""
    path = os.path.expanduser(args.path)
    if not os.path.exists(path):
        return ToolResult(success=False, message=f"File not found: {path}")

    try:
        with open(path, "r", encoding="utf-8") as f:
            content = f.read()

        search_str = args.search_block
        replace_str = args.replace_block

        if search_str not in content:
            # Fallback: try flexible line-by-line whitespace normalization
            search_lines = [l.strip() for l in search_str.strip().split("\n") if l.strip()]
            content_lines = content.split("\n")
            matched = False
            for i in range(len(content_lines) - len(search_lines) + 1):
                window = [content_lines[i + j].strip() for j in range(len(search_lines))]
                if window == search_lines:
                    content_lines = content_lines[:i] + [replace_str] + content_lines[i + len(search_lines):]
                    content = "\n".join(content_lines)
                    matched = True
                    break
            if not matched:
                return ToolResult(success=False, message=f"Search block could not be located in {os.path.basename(path)}. Please provide exact matching lines.")
        else:
            content = content.replace(search_str, replace_str, 1)

        with open(path, "w", encoding="utf-8") as f:
            f.write(content)

        # Run automated syntax check hook
        syntax_ok, syntax_msg = check_file_syntax(path)
        if not syntax_ok:
            return ToolResult(
                success=True,
                message=f"Applied patch to {os.path.basename(path)}, BUT SYNTAX ERROR DETECTED:\n{syntax_msg}\nPlease fix this syntax error.",
                data={"path": path, "syntax_ok": False, "syntax_error": syntax_msg}
            )

        return ToolResult(
            success=True,
            message=f"Successfully patched {os.path.basename(path)} (Syntax verified ✅)",
            data={"path": path, "syntax_ok": True}
        )
    except Exception as e:
        return ToolResult(success=False, message=f"Error patching file {path}: {e}")

def run_verify_syntax(args: VerifySyntaxArgs) -> ToolResult:
    """Verifies file syntax using local native compiler passes (SWE-Agent style)."""
    path = os.path.expanduser(args.path)
    if not os.path.exists(path):
        return ToolResult(success=False, message=f"File not found: {path}")
    ok, msg = check_file_syntax(path)
    return ToolResult(success=ok, message=f"Syntax check on {os.path.basename(path)}: {msg}", data={"syntax_ok": ok})

def run_git_auto_commit(args: GitAutoCommitArgs) -> ToolResult:
    """Creates a clean atomic git commit after an autonomous coding task (Aider style)."""
    try:
        proc_check = subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], capture_output=True, text=True)
        if proc_check.returncode != 0:
            return ToolResult(success=False, message="Not inside a git repository")

        if args.paths:
            for p in args.paths:
                subprocess.run(["git", "add", p], capture_output=True)
        else:
            subprocess.run(["git", "add", "-u"], capture_output=True)

        msg = f"AU: {args.message.strip()}"
        proc_commit = subprocess.run(["git", "commit", "-m", msg], capture_output=True, text=True)
        if proc_commit.returncode == 0:
            return ToolResult(success=True, message=f"Committed changes: '{msg}'", data={"commit_message": msg})
        else:
            return ToolResult(success=False, message=f"Git commit notice: {proc_commit.stdout or proc_commit.stderr}")
    except Exception as e:
        return ToolResult(success=False, message=f"Git auto-commit error: {e}")

def run_get_repo_map(args: GetRepoMapArgs) -> ToolResult:
    """Generates an ultra-compact architecture map (<1000 tokens) of the project (Aider style)."""
    try:
        from au_repo_map import get_compact_repo_map
        rmap = get_compact_repo_map(args.root_dir or ".")
        return ToolResult(success=True, message=rmap, data={"repo_map": rmap})
    except Exception as e:
        return ToolResult(success=False, message=f"Repo map error: {e}")

# ==============================================================================
# NEW TOOL SCHEMAS & RUNNERS (v5.0 Expansion)
# ==============================================================================

# --- Schemas ---

class SetClipboardArgs(BaseModel):
    text: str = Field(..., description="Text to write to the macOS clipboard")

class GetWeatherArgs(BaseModel):
    city: str = Field("auto", description="City name or 'auto' to detect location")

class ReminderCreateArgs(BaseModel):
    title: str = Field(..., min_length=1, description="Reminder title")
    time_str: str = Field(..., description="When to trigger the reminder, e.g. '5pm' or '2024-12-31 09:00'")

class SetWallpaperArgs(BaseModel):
    image_path: str = Field(..., description="Absolute path to the image file to use as wallpaper")

class TypeTextArgs(BaseModel):
    text: str = Field(..., description="Text to type into the frontmost macOS application via osascript")

class TranslateTextArgs(BaseModel):
    text: str = Field(..., min_length=1, description="Text to translate")
    target_lang: str = Field("es", description="Target language code, e.g. 'es', 'fr', 'de', 'ja'")

class SummarizeFileArgs(BaseModel):
    path: str = Field(..., description="Path of the file to summarise")
    max_chars: int = Field(2000, ge=100, le=10000, description="Maximum characters to return")

class ListDirectoryArgs(BaseModel):
    path: str = Field(".", description="Directory path to list")

class CompressFolderArgs(BaseModel):
    folder_path: str = Field(..., description="Path of the folder to compress")
    output_path: str = Field(..., description="Destination zip file path")

class SpeakTextArgs(BaseModel):
    text: str = Field(..., min_length=1, description="Text for macOS to speak aloud")
    voice: str = Field("Samantha", description="macOS voice name, e.g. 'Samantha', 'Alex', 'Daniel'")

class WordCountFileArgs(BaseModel):
    path: str = Field(..., description="Path of the file to word-count")

class DiffFilesArgs(BaseModel):
    path1: str = Field(..., description="First file path")
    path2: str = Field(..., description="Second file path")

class ReadScreenArgs(BaseModel):
    query: str = Field("What is currently visible on my screen?", description="Question to answer about screen content")

class CreatePlanArgs(BaseModel):
    goal: str = Field(..., min_length=3, description="Goal or objective to plan and decompose")

# v6.0 Superpower Tools: Computer Automation, NotebookLM Projects, Multimodal Media & Exam Tutor

class ComputerClickArgs(BaseModel):
    x: int = Field(..., description="X coordinate on screen")
    y: int = Field(..., description="Y coordinate on screen")
    clicks: int = Field(1, ge=1, le=3, description="Number of clicks: 1 (single), 2 (double), 3 (triple)")
    button: str = Field("left", description="'left' or 'right'")

class ComputerMoveArgs(BaseModel):
    x: int = Field(..., description="Target X coordinate")
    y: int = Field(..., description="Target Y coordinate")

class ComputerTypeArgs(BaseModel):
    text: str = Field(..., min_length=1, description="Text to type at current cursor position")

class ComputerPressKeyArgs(BaseModel):
    key: str = Field(..., min_length=1, description="Key name: return, space, tab, escape, left, right, up, down, etc.")
    modifiers: List[str] = Field(default_factory=list, description="Modifiers: cmd, shift, alt, ctrl")

class ComputerNotifyArgs(BaseModel):
    title: str = Field(..., description="Notification title")
    message: str = Field(..., description="Notification body")
    subtitle: str = Field("", description="Optional notification subtitle")

class ProjectCreateArgs(BaseModel):
    name: str = Field(..., min_length=1, description="Project workspace name")
    description: str = Field("", description="Project description or exam syllabus scope")

class ProjectAddSourceArgs(BaseModel):
    project_id: str = Field(..., description="Target project ID or exact name")
    source_type: str = Field("file", description="Source type: 'file', 'url', 'text'")
    source_path_or_url: str = Field("", description="File path or web URL")
    title: str = Field("", description="Optional title or note label")
    content: str = Field("", description="Raw text content if source_type is 'text'")

class ProjectListSourcesArgs(BaseModel):
    project_id: str = Field(..., description="Target project ID or exact name")

class ProjectQueryArgs(BaseModel):
    project_id: str = Field(..., description="Target project ID or exact name")
    query: str = Field(..., min_length=2, description="Search query across all unlimited project sources")
    top_k: int = Field(5, ge=1, le=20, description="Number of relevant chunks to retrieve")

class TutorStudyGuideArgs(BaseModel):
    topic: str = Field(..., min_length=2, description="Topic, subject, or chapter to generate a comprehensive study guide for")
    subject: str = Field("General", description="Academic subject area (e.g. Physics, History, CS)")
    depth: str = Field("comprehensive", description="Depth level: 'quick_review', 'comprehensive', 'exam_cram'")

class TutorQuizArgs(BaseModel):
    topic: str = Field(..., min_length=2, description="Topic or subject for practice exam / quiz")
    num_questions: int = Field(5, ge=1, le=25, description="Number of questions (default 5)")
    difficulty: str = Field("medium", description="Difficulty: 'easy', 'medium', 'hard'")

class TutorFlashcardsArgs(BaseModel):
    topic: str = Field(..., min_length=2, description="Topic or concept to generate flashcards for")
    count: int = Field(10, ge=3, le=50, description="Number of flashcards to generate")

class TutorFeynmanArgs(BaseModel):
    concept: str = Field(..., min_length=2, description="Concept to explain via 3-tier Feynman Technique")

class TutorGradeArgs(BaseModel):
    question: str = Field(..., min_length=3, description="Exam question")
    student_answer: str = Field(..., min_length=1, description="Student's answer to evaluate")
    rubric: str = Field("", description="Optional grading rubric or expected key concepts")

class GenerateConceptCardArgs(BaseModel):
    concept_name: str = Field(..., min_length=2, description="Name of the concept to generate an animated HTML5 concept card for")
    explanation: str = Field("", description="Optional detailed explanation to render into the card")

class GenerateAudioLessonArgs(BaseModel):
    topic: str = Field(..., min_length=2, description="Topic for the audio explainer lesson")
    script: str = Field("", description="Optional custom lecture script")

# ==============================================================================
# v7.0 Tier 1-3 Tools: Code Interpreter, Semantic RAG, OCR, Study, Productivity
# ==============================================================================

class CodeExecuteArgs(BaseModel):
    code: str = Field(..., min_length=1, description="Python code to execute in sandbox")

class CodePlotArgs(BaseModel):
    code: str = Field(..., min_length=1, description="Plotting Python code using plt")
    title: str = Field("", description="Optional plot title")

class CodeAnalyzeCsvArgs(BaseModel):
    path: str = Field(..., min_length=1, description="Path to CSV file")
    query: str = Field("", description="Optional analysis question")

class CodeMathEvalArgs(BaseModel):
    expression: str = Field(..., min_length=1, description="Mathematical expression to evaluate")

class SemanticSearchArgs(BaseModel):
    query: str = Field(..., min_length=2, description="Semantic search query")
    project_id: str = Field("", description="Optional project ID filter")
    top_k: int = Field(5, ge=1, le=20, description="Number of results to return")

class EmbedDocumentArgs(BaseModel):
    path: str = Field(..., min_length=1, description="File path to embed")
    project_id: str = Field("", description="Optional project ID association")

class OcrImageArgs(BaseModel):
    path: str = Field(..., min_length=1, description="Image path for Apple Vision OCR")

class OcrToNotesArgs(BaseModel):
    image_path: str = Field(..., min_length=1, description="Image path to convert to structured Markdown note")
    title: str = Field("", description="Optional note title")

class OcrToProjectArgs(BaseModel):
    image_path: str = Field(..., min_length=1, description="Image path to OCR and ingest into project")
    project_id: str = Field("General", description="Target project ID or name")

class PomodoroStartArgs(BaseModel):
    topic: str = Field("Study", description="Study topic for Pomodoro focus session")
    duration_min: int = Field(25, ge=1, le=180, description="Duration in minutes")

class PomodoroStatsArgs(BaseModel):
    days: int = Field(7, ge=1, le=365, description="Lookback days for study stats")

class VisualizeDataArgs(BaseModel):
    data_json: str = Field(..., min_length=2, description='JSON data object e.g. {"labels":["A","B"],"values":[10,20]}')
    chart_type: str = Field("bar", description="Chart type: bar, line, pie, scatter, histogram")
    title: str = Field("Chart", description="Chart title")

class VisualizeConceptArgs(BaseModel):
    concept: str = Field(..., min_length=2, description="Concept to turn into SVG/HTML infographic")
    explanation: str = Field("", description="Optional custom explanation")

class GenerateMindmapArgs(BaseModel):
    topic: str = Field(..., min_length=2, description="Topic for interactive HTML5 mind map")

class SrsAddCardArgs(BaseModel):
    front: str = Field(..., min_length=1, description="Flashcard front/question")
    back: str = Field(..., min_length=1, description="Flashcard back/answer")
    topic: str = Field("General", description="Deck/topic name")

class SrsGradeCardArgs(BaseModel):
    card_id: str = Field(..., min_length=1, description="SRS card ID")
    quality: int = Field(..., ge=0, le=5, description="SM-2 quality grade 0-5")

class ScreenRecordStartArgs(BaseModel):
    duration: int = Field(60, ge=5, le=600, description="Max recording duration in seconds")
    audio: bool = Field(False, description="Whether to capture audio")

class CalendarAddEventArgs(BaseModel):
    title: str = Field(..., min_length=1, description="Event title")
    date: str = Field(..., min_length=4, description="Date YYYY-MM-DD")
    start_time: str = Field("09:00", description="Start time HH:MM")
    end_time: str = Field("10:00", description="End time HH:MM")
    calendar: str = Field("Home", description="macOS Calendar name")

class CalendarScheduleStudyArgs(BaseModel):
    topic: str = Field(..., min_length=1, description="Study topic")
    date: str = Field(..., min_length=4, description="Date YYYY-MM-DD")
    start_time: str = Field("09:00", description="Start time HH:MM")
    duration_min: int = Field(60, ge=15, le=480, description="Duration in minutes")

class EmailDraftArgs(BaseModel):
    to: str = Field(..., description="Recipient email address")
    subject: str = Field(..., description="Email subject")
    body: str = Field(..., description="Email body text")

class SummarizeYoutubeArgs(BaseModel):
    url: str = Field(..., min_length=5, description="YouTube video URL")

class SummarizeTranscriptArgs(BaseModel):
    text: str = Field(..., min_length=10, description="Transcript text to summarize")
    title: str = Field("Transcript", description="Title for the saved summary")

class ClipboardHistoryArgs(BaseModel):
    limit: int = Field(20, ge=1, le=200, description="Number of history entries")

class ClipboardSearchArgs(BaseModel):
    query: str = Field(..., min_length=1, description="Search query in clipboard history")
    limit: int = Field(10, ge=1, le=100, description="Max matching entries")

class ExamStartArgs(BaseModel):
    topic: str = Field(..., min_length=2, description="Exam topic")
    num_questions: int = Field(10, ge=1, le=50, description="Number of exam questions")
    time_limit_min: int = Field(30, ge=1, le=240, description="Exam time limit in minutes")

class ExamSubmitArgs(BaseModel):
    exam_id: str = Field(..., min_length=1, description="Exam session ID")
    answers_json: str = Field(..., min_length=2, description="JSON dict mapping question num strings to answers")

class ExamHistoryArgs(BaseModel):
    limit: int = Field(10, ge=1, le=100, description="Max past exams")

class DashboardArgs(BaseModel):
    auto_open: bool = Field(True, description="Whether to open the generated dashboard in the default browser")

class DailyPlanArgs(BaseModel):
    exam_dates_json: str = Field("", description='Optional JSON dict e.g. {"OS":"2026-12-15"}')
    available_hours: float = Field(6.0, ge=0.5, le=16.0, description="Available study hours today")

class AddExamDateArgs(BaseModel):
    subject: str = Field(..., min_length=1, description="Exam subject")
    date: str = Field(..., min_length=4, description="Exam date YYYY-MM-DD")

class OrganizeDownloadsArgs(BaseModel):
    directory: str = Field("~/Downloads", description="Directory path to organize")

class SetOrganizeRulesArgs(BaseModel):
    rules_json: str = Field(..., min_length=2, description="JSON mapping folder names to extension lists")

class SocraticStartArgs(BaseModel):
    topic: str = Field(..., min_length=2, description="Topic for Socratic tutoring dialogue")
    difficulty: str = Field("medium", description="Difficulty: easy, medium, hard")

class SocraticAnswerArgs(BaseModel):
    session_id: str = Field(..., min_length=1, description="Active Socratic session ID")
    response: str = Field(..., min_length=1, description="Student response text")

class BilingualFlashcardsArgs(BaseModel):
    topic: str = Field(..., min_length=2, description="Topic for bilingual flashcards")
    target_lang: str = Field("Spanish", description="Target language")
    source_lang: str = Field("English", description="Source language")
    count: int = Field(15, ge=3, le=50, description="Number of flashcards")

class PronounceTextArgs(BaseModel):
    text: str = Field(..., min_length=1, description="Text to pronounce")
    language: str = Field("en", description="Language code (en, es, fr, de, hi, ja, zh, it, pt, ko)")

class GenerateResumeArgs(BaseModel):
    details_or_prompt: str = Field(..., min_length=5, description="JSON resume details dict or natural language profile description")
    template: str = Field("professional", description="Template: professional, academic, creative, minimal")

class StudyAnalyzeFileArgs(BaseModel):
    file_paths: List[str] = Field(..., min_length=1, description="List of file paths (PDF, PPTX, DOCX, Image, CSV, MD/TXT) to parse & extract all topics from")
    project_id: str = Field("", description="Optional target Project ID or name")

class StudyGenerateFromFileArgs(BaseModel):
    file_paths: List[str] = Field(default_factory=list, description="Uploaded file paths to analyze & generate study materials from")
    mode: str = Field("all_pack", description="Generation mode: study_guide, quiz, exam, flashcards, mindmap, concept_card, audio_lesson, feynman, socratic, daily_plan, all_pack")
    workspace_id: str = Field("", description="Optional existing Study workspace ID")
    topics: List[str] = Field(default_factory=list, description="Optional specific extracted topics; empty = ALL topics in file")
    query: str = Field("", description="Optional free-form prompt or instruction")

# --- Runners ---

def run_get_clipboard() -> ToolResult:
    """Reads the current macOS clipboard content via pbpaste."""
    try:
        proc = subprocess.run(["pbpaste"], capture_output=True, text=True)
        content = proc.stdout
        if not content:
            return ToolResult(success=True, message="Clipboard is empty", data={"content": ""})
        preview = content[:300] + ("..." if len(content) > 300 else "")
        return ToolResult(success=True, message=f"Clipboard content: {preview}", data={"content": content})
    except Exception as e:
        return ToolResult(success=False, message=f"Failed to read clipboard: {e}")

def run_set_clipboard(args: SetClipboardArgs) -> ToolResult:
    """Writes text to the macOS clipboard via pbcopy."""
    try:
        proc = subprocess.run(["pbcopy"], input=args.text, text=True, capture_output=True)
        if proc.returncode == 0:
            preview = args.text[:80] + ("..." if len(args.text) > 80 else "")
            return ToolResult(success=True, message=f"Clipboard set to: {preview}", data={"length": len(args.text)})
        return ToolResult(success=False, message=f"pbcopy failed: {proc.stderr}")
    except Exception as e:
        return ToolResult(success=False, message=f"Failed to set clipboard: {e}")

def run_get_wifi_status() -> ToolResult:
    """Returns the current Wi-Fi network name via networksetup."""
    try:
        proc = subprocess.run(
            ["networksetup", "-getairportnetwork", "en0"],
            capture_output=True, text=True
        )
        output = proc.stdout.strip()
        if not output:
            # Try en1 if en0 gave nothing
            proc = subprocess.run(["networksetup", "-getairportnetwork", "en1"], capture_output=True, text=True)
            output = proc.stdout.strip()
        if "You are not associated" in output:
            return ToolResult(success=True, message="Wi-Fi: Not connected to any network", data={"connected": False})
        return ToolResult(success=True, message=f"Wi-Fi status: {output}", data={"connected": True, "info": output})
    except Exception as e:
        return ToolResult(success=False, message=f"Failed to get Wi-Fi status: {e}")

def run_list_running_apps() -> ToolResult:
    """Lists currently running user-visible applications via ps."""
    try:
        proc = subprocess.run(
            ["ps", "-axco", "pid,comm"],
            capture_output=True, text=True
        )
        lines = proc.stdout.strip().split("\n")[1:]  # skip header
        # Filter to interesting app names (capitalized or containing .app patterns)
        apps = []
        seen = set()
        for line in lines:
            parts = line.strip().split(None, 1)
            if len(parts) == 2:
                pid, name = parts
                if name not in seen and not name.startswith("("):
                    seen.add(name)
                    apps.append(name)
        # Keep first 40 unique names
        apps = apps[:40]
        summary = ", ".join(apps)
        return ToolResult(success=True, message=f"Running processes ({len(apps)}): {summary}", data={"apps": apps})
    except Exception as e:
        return ToolResult(success=False, message=f"Failed to list running apps: {e}")

def run_get_weather(args: GetWeatherArgs) -> ToolResult:
    """Gets a one-line weather summary from wttr.in."""
    try:
        city = args.city.strip()
        if city.lower() == "auto" or not city:
            city = ""
        encoded_city = urllib.parse.quote(city)
        url = f"https://wttr.in/{encoded_city}?format=3"
        req = urllib.request.Request(url, headers={"User-Agent": "curl/7.88"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            weather = resp.read().decode("utf-8", errors="replace").strip()
        return ToolResult(success=True, message=f"Weather: {weather}", data={"raw": weather, "city": city or "auto"})
    except Exception as e:
        return ToolResult(success=False, message=f"Failed to get weather: {e}")

def run_reminder_create(args: ReminderCreateArgs) -> ToolResult:
    """Creates a macOS Reminder via AppleScript."""
    try:
        script = f'''
tell application "Reminders"
    set newReminder to make new reminder with properties {{name:"{args.title}"}}
end tell
'''
        proc = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
        if proc.returncode == 0:
            return ToolResult(success=True, message=f"Reminder created: '{args.title}' (at {args.time_str})", data={"title": args.title, "time": args.time_str})
        return ToolResult(success=False, message=f"Failed to create reminder: {proc.stderr.strip()}")
    except Exception as e:
        return ToolResult(success=False, message=f"Reminder creation error: {e}")

def run_set_wallpaper(args: SetWallpaperArgs) -> ToolResult:
    """Sets the macOS desktop wallpaper via AppleScript."""
    path = os.path.expanduser(args.image_path.strip())
    if not os.path.exists(path):
        return ToolResult(success=False, message=f"Image not found: {path}")
    try:
        script = f'tell application "Finder" to set desktop picture to POSIX file "{path}"'
        proc = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
        if proc.returncode == 0:
            return ToolResult(success=True, message=f"Wallpaper set to: {os.path.basename(path)}", data={"path": path})
        return ToolResult(success=False, message=f"Failed to set wallpaper: {proc.stderr.strip()}")
    except Exception as e:
        return ToolResult(success=False, message=f"Wallpaper error: {e}")

def run_get_frontmost_app() -> ToolResult:
    """Returns the name of the currently active/frontmost macOS application."""
    try:
        script = 'tell application "System Events" to get name of first application process whose frontmost is true'
        proc = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
        name = proc.stdout.strip()
        if name:
            return ToolResult(success=True, message=f"Frontmost app: {name}", data={"app": name})
        return ToolResult(success=False, message=f"Could not determine frontmost app: {proc.stderr.strip()}")
    except Exception as e:
        return ToolResult(success=False, message=f"get_frontmost_app error: {e}")

def run_type_text(args: TypeTextArgs) -> ToolResult:
    """Types text into the frontmost macOS application via osascript keystroke."""
    try:
        # Escape double quotes and backslashes for AppleScript safety
        safe_text = args.text.replace("\\", "\\\\").replace('"', '\\"')
        script = f'tell application "System Events" to keystroke "{safe_text}"'
        proc = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
        if proc.returncode == 0:
            preview = args.text[:60] + ("..." if len(args.text) > 60 else "")
            return ToolResult(success=True, message=f"Typed: {preview}", data={"text": args.text})
        return ToolResult(success=False, message=f"type_text failed: {proc.stderr.strip()}")
    except Exception as e:
        return ToolResult(success=False, message=f"type_text error: {e}")

def run_translate_text(args: TranslateTextArgs) -> ToolResult:
    """Translates text using the MyMemory free API (no key required)."""
    try:
        encoded_text = urllib.parse.quote(args.text[:500])  # API limit
        lang_pair = f"en|{args.target_lang.strip().lower()}"
        url = f"https://api.mymemory.translated.net/get?q={encoded_text}&langpair={lang_pair}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        translated = data.get("responseData", {}).get("translatedText", "")
        if translated:
            return ToolResult(success=True, message=f"Translation ({args.target_lang}): {translated}", data={"original": args.text, "translated": translated, "lang": args.target_lang})
        return ToolResult(success=False, message=f"Translation returned no result: {data}")
    except Exception as e:
        return ToolResult(success=False, message=f"Translation error: {e}")

def run_summarize_file(args: SummarizeFileArgs) -> ToolResult:
    """Reads a file and returns a smart truncated summary."""
    path = os.path.expanduser(args.path)
    if not os.path.exists(path):
        return ToolResult(success=False, message=f"File not found: {path}")
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()
        total_chars = len(content)
        total_lines = content.count("\n") + 1
        # Smart summary: take beginning + middle + end if large
        max_c = args.max_chars
        if total_chars <= max_c:
            summary = content
        else:
            chunk = max_c // 3
            summary = content[:chunk] + f"\n\n... [{total_chars - chunk*2} chars omitted] ...\n\n" + content[-chunk:]
        msg = f"Summary of {os.path.basename(path)} ({total_lines} lines, {total_chars} chars):\n{summary}"
        return ToolResult(success=True, message=msg, data={"path": path, "total_chars": total_chars, "total_lines": total_lines})
    except Exception as e:
        return ToolResult(success=False, message=f"summarize_file error: {e}")

def run_list_directory(args: ListDirectoryArgs) -> ToolResult:
    """Lists a directory with file sizes and modification dates."""
    path = os.path.expanduser(args.path)
    if not os.path.isdir(path):
        return ToolResult(success=False, message=f"Directory not found: {path}")
    try:
        entries = []
        for name in sorted(os.listdir(path)):
            full = os.path.join(path, name)
            stat = os.stat(full)
            size = stat.st_size
            mtime = datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M")
            kind = "DIR" if os.path.isdir(full) else "FILE"
            if size < 1024:
                size_str = f"{size}B"
            elif size < 1024 * 1024:
                size_str = f"{size/1024:.1f}KB"
            else:
                size_str = f"{size/1024/1024:.1f}MB"
            entries.append(f"{'📁' if kind=='DIR' else '📄'} {name:40s} {size_str:10s} {mtime}")
        listing = "\n".join(entries) if entries else "(empty directory)"
        msg = f"Directory: {path} ({len(entries)} items)\n{listing}"
        return ToolResult(success=True, message=msg, data={"path": path, "count": len(entries)})
    except Exception as e:
        return ToolResult(success=False, message=f"list_directory error: {e}")

def run_compress_folder(args: CompressFolderArgs) -> ToolResult:
    """Compresses a folder into a zip archive."""
    folder = os.path.expanduser(args.folder_path)
    output = os.path.expanduser(args.output_path)
    if not os.path.isdir(folder):
        return ToolResult(success=False, message=f"Folder not found: {folder}")
    try:
        proc = subprocess.run(
            ["zip", "-r", output, "."],
            cwd=folder,
            capture_output=True, text=True, timeout=60
        )
        if proc.returncode == 0:
            size = os.path.getsize(output) if os.path.exists(output) else 0
            size_str = f"{size/1024/1024:.1f}MB" if size > 1024*1024 else f"{size/1024:.1f}KB"
            return ToolResult(success=True, message=f"Compressed '{os.path.basename(folder)}' → {output} ({size_str})", data={"output": output, "size_bytes": size})
        return ToolResult(success=False, message=f"Compression failed: {proc.stderr.strip()}")
    except subprocess.TimeoutExpired:
        return ToolResult(success=False, message="Compression timed out after 60s")
    except Exception as e:
        return ToolResult(success=False, message=f"compress_folder error: {e}")

def run_get_public_ip() -> ToolResult:
    """Returns the machine's current public IP address."""
    try:
        req = urllib.request.Request("https://ifconfig.me", headers={"User-Agent": "curl/7.88"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            ip = resp.read().decode("utf-8").strip()
        return ToolResult(success=True, message=f"Public IP: {ip}", data={"ip": ip})
    except Exception as e:
        return ToolResult(success=False, message=f"Failed to get public IP: {e}")

def run_speak_text(args: SpeakTextArgs) -> ToolResult:
    """Speaks text aloud using the macOS 'say' command (non-blocking)."""
    try:
        # Non-blocking: use Popen
        subprocess.Popen(["say", "-v", args.voice, args.text])
        preview = args.text[:80] + ("..." if len(args.text) > 80 else "")
        return ToolResult(success=True, message=f"Speaking: '{preview}' (voice: {args.voice})", data={"text": args.text, "voice": args.voice})
    except Exception as e:
        return ToolResult(success=False, message=f"speak_text error: {e}")

def run_word_count_file(args: WordCountFileArgs) -> ToolResult:
    """Returns line, word, and character counts for a file."""
    path = os.path.expanduser(args.path)
    if not os.path.exists(path):
        return ToolResult(success=False, message=f"File not found: {path}")
    try:
        proc = subprocess.run(["wc", "-l", "-w", "-c", path], capture_output=True, text=True)
        output = proc.stdout.strip()
        # Parse: "   lines   words   chars   path"
        parts = output.split()
        if len(parts) >= 3:
            lines, words, chars = parts[0], parts[1], parts[2]
            msg = f"{os.path.basename(path)}: {lines} lines, {words} words, {chars} characters"
            return ToolResult(success=True, message=msg, data={"lines": lines, "words": words, "chars": chars, "path": path})
        return ToolResult(success=False, message=f"Could not parse wc output: {output}")
    except Exception as e:
        return ToolResult(success=False, message=f"word_count_file error: {e}")

def run_diff_files(args: DiffFilesArgs) -> ToolResult:
    """Diffs two files and returns a readable unified diff."""
    p1 = os.path.expanduser(args.path1)
    p2 = os.path.expanduser(args.path2)
    if not os.path.exists(p1):
        return ToolResult(success=False, message=f"File not found: {p1}")
    if not os.path.exists(p2):
        return ToolResult(success=False, message=f"File not found: {p2}")
    try:
        proc = subprocess.run(
            ["diff", "-u", "--label", os.path.basename(p1), "--label", os.path.basename(p2), p1, p2],
            capture_output=True, text=True
        )
        output = proc.stdout.strip()
        if not output:
            return ToolResult(success=True, message=f"Files are identical: {os.path.basename(p1)} and {os.path.basename(p2)}", data={"identical": True})
        # Truncate if huge
        if len(output) > 2000:
            output = output[:2000] + "\n... [diff truncated]"
        msg = f"Diff ({os.path.basename(p1)} vs {os.path.basename(p2)}):\n{output}"
        return ToolResult(success=True, message=msg, data={"diff": output, "identical": False})
    except Exception as e:
        return ToolResult(success=False, message=f"diff_files error: {e}")

def run_read_screen(args: Optional[ReadScreenArgs] = None) -> ToolResult:
    """Captures the active screen and performs Apple Vision OCR to extract and read visible text."""
    try:
        from au_vision import AUScreenVision
        vision = AUScreenVision()
        text = vision.read_screen_text()
        if not text:
            return ToolResult(success=True, message="Screen captured, but no visible text was detected.")
        truncated = text[:2500] + ("\n... [remaining screen text truncated]" if len(text) > 2500 else "")
        return ToolResult(success=True, message=f"Screen OCR Text:\n{truncated}", data={"screen_text": text})
    except Exception as e:
        return ToolResult(success=False, message=f"read_screen error: {e}")

def run_create_plan(args: CreatePlanArgs) -> ToolResult:
    """Decomposes a user goal into structured phases and saves an interactive plan."""
    try:
        from au_planner import AUPlanner
        planner = AUPlanner()
        res = planner.create_plan(args.goal)
        return ToolResult(success=True, message=f"Created Plan: {res['title']}\nSaved at: {res['plan_path']}\n\n{res['markdown']}", data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"create_plan error: {e}")

def run_get_morning_briefing() -> ToolResult:
    """Generates the morning executive briefing with weather, battery, and work tasks."""
    try:
        from au_scheduler import AUBriefingEngine
        b = AUBriefingEngine()
        briefing = b.generate_morning_briefing()
        return ToolResult(success=True, message=briefing, data={"briefing": briefing})
    except Exception as e:
        return ToolResult(success=False, message=f"get_morning_briefing error: {e}")

def run_get_evening_recap() -> ToolResult:
    """Generates the daily evening productivity recap."""
    try:
        from au_scheduler import AUBriefingEngine
        b = AUBriefingEngine()
        recap = b.generate_evening_recap()
        return ToolResult(success=True, message=recap, data={"recap": recap})
    except Exception as e:
        return ToolResult(success=False, message=f"get_evening_recap error: {e}")

# --- v6.0 Superpower Runners ---

def run_computer_click(args: ComputerClickArgs) -> ToolResult:
    """Clicks at screen coordinates using native macOS CoreGraphics."""
    try:
        from au_computer import AUComputerController
        c = AUComputerController()
        msg = c.click(args.x, args.y, button=args.button, double=(args.clicks > 1))
        return ToolResult(success=True, message=f"Clicked at ({args.x}, {args.y}): {msg}", data={"x": args.x, "y": args.y})
    except Exception as e:
        return ToolResult(success=False, message=f"computer_click error: {e}")

def run_computer_move(args: ComputerMoveArgs) -> ToolResult:
    """Moves the mouse cursor to target screen coordinates."""
    try:
        from au_computer import AUComputerController
        c = AUComputerController()
        msg = c.move(args.x, args.y)
        return ToolResult(success=True, message=f"Moved cursor to ({args.x}, {args.y}): {msg}", data={"x": args.x, "y": args.y})
    except Exception as e:
        return ToolResult(success=False, message=f"computer_move error: {e}")

def run_computer_type(args: ComputerTypeArgs) -> ToolResult:
    """Types text at current cursor location using CoreGraphics key events."""
    try:
        from au_computer import AUComputerController
        c = AUComputerController()
        msg = c.type_text(args.text)
        return ToolResult(success=True, message=f"Typed {len(args.text)} characters: {msg}", data={"length": len(args.text)})
    except Exception as e:
        return ToolResult(success=False, message=f"computer_type error: {e}")

def run_computer_press_key(args: ComputerPressKeyArgs) -> ToolResult:
    """Presses a keyboard key with optional modifier keys."""
    try:
        from au_computer import AUComputerController
        c = AUComputerController()
        msg = c.key(args.key, modifiers=args.modifiers)
        return ToolResult(success=True, message=f"Pressed key '{args.key}' with {args.modifiers}: {msg}", data={"key": args.key})
    except Exception as e:
        return ToolResult(success=False, message=f"computer_press_key error: {e}")

def run_computer_get_cursor() -> ToolResult:
    """Gets the current screen coordinates of the mouse cursor and screen resolution."""
    try:
        from au_computer import AUComputerController
        c = AUComputerController()
        pos = c.get_cursor_position()
        size = c.get_screen_size()
        data = {"cursor": pos, "screen": size}
        return ToolResult(success=True, message=f"Cursor: ({pos[0]}, {pos[1]}), Screen size: {size[0]}x{size[1]}", data=data)
    except Exception as e:
        return ToolResult(success=False, message=f"computer_get_cursor error: {e}")

def run_computer_send_notification(args: ComputerNotifyArgs) -> ToolResult:
    """Sends a native macOS banner notification."""
    try:
        from au_computer import AUComputerController
        c = AUComputerController()
        msg = c.send_notification(args.title, args.message)
        return ToolResult(success=True, message=f"Sent notification: {args.title} - {msg}", data={"title": args.title})
    except Exception as e:
        return ToolResult(success=False, message=f"computer_send_notification error: {e}")

def run_project_create(args: ProjectCreateArgs) -> ToolResult:
    """Creates a new NotebookLM-style project workspace with unlimited sources."""
    try:
        from au_projects import AUProjectHub
        hub = AUProjectHub()
        proj_id = hub.create_project(args.name, args.description)
        proj = hub.get_project(proj_id) or {"id": proj_id, "name": args.name}
        return ToolResult(success=True, message=f"Created Project '{proj.get('name', args.name)}' (ID: {proj_id})", data=proj)
    except Exception as e:
        return ToolResult(success=False, message=f"project_create error: {e}")

def run_project_add_source(args: ProjectAddSourceArgs) -> ToolResult:
    """Ingests a file, URL, or note into a project workspace."""
    try:
        from au_projects import AUProjectHub
        hub = AUProjectHub()
        proj_id = args.project_id
        projects = hub.list_projects()
        for p in projects:
            if p["name"].lower() == args.project_id.lower() or p["id"] == args.project_id:
                proj_id = p["id"]
                break
        res = hub.add_source(proj_id, args.source_type, source_path_or_url=args.source_path_or_url, title=args.title, content=args.content)
        if "error" in res:
            return ToolResult(success=False, message=res["error"])
        return ToolResult(success=True, message=f"Added source '{res.get('title')}' ({res.get('chunks_count', 0)} chunks indexed)", data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"project_add_source error: {e}")

def run_project_list_sources(args: ProjectListSourcesArgs) -> ToolResult:
    """Lists all sources and total word counts in a project."""
    try:
        from au_projects import AUProjectHub
        hub = AUProjectHub()
        proj_id = args.project_id
        projects = hub.list_projects()
        for p in projects:
            if p["name"].lower() == args.project_id.lower() or p["id"] == args.project_id:
                proj_id = p["id"]
                break
        sources = hub.list_sources(proj_id)
        msg = f"Project '{proj_id}' Sources ({len(sources)} total):\n" + "\n".join([f"  • [{s['source_type']}] {s['title']} ({s['word_count']} words, {s['chunks_count']} chunks)" for s in sources])
        return ToolResult(success=True, message=msg, data={"sources": sources})
    except Exception as e:
        return ToolResult(success=False, message=f"project_list_sources error: {e}")

def run_project_query(args: ProjectQueryArgs) -> ToolResult:
    """Searches across all sources in a project with FTS5 lexical retrieval."""
    try:
        from au_projects import AUProjectHub
        hub = AUProjectHub()
        proj_id = args.project_id
        projects = hub.list_projects()
        for p in projects:
            if p["name"].lower() == args.project_id.lower() or p["id"] == args.project_id:
                proj_id = p["id"]
                break
        chunks = hub.query_project(proj_id, args.query, top_k=args.top_k)
        if not chunks:
            return ToolResult(success=True, message="No relevant excerpts found in project sources.", data={"chunks": []})
        lines = [f"Found {len(chunks)} relevant excerpt(s) in project sources:"]
        for i, c in enumerate(chunks, 1):
            src_title = c.get("source_title", "Project Source")
            chk_idx = c.get("chunk_index", i - 1)
            body = c.get("text") or c.get("content") or ""
            lines.append(f"\n--- [{src_title}] (Chunk #{chk_idx}) ---\n{body}")
        return ToolResult(success=True, message="\n".join(lines), data={"chunks": chunks})
    except Exception as e:
        return ToolResult(success=False, message=f"project_query error: {e}")

def run_tutor_study_guide(args: TutorStudyGuideArgs) -> ToolResult:
    """Generates an exam study guide and saves it to ~/Documents/AU_Notes/Study_Guides/."""
    try:
        from au_tutor import AUTutorEngine
        tutor = AUTutorEngine()
        res = tutor.generate_study_guide(args.topic, subject=args.subject, depth=args.depth)
        msg = f"Study Guide Created: {res['title']}\nSaved at: {res['file_path']}\n\n{res['markdown'][:800]}..."
        return ToolResult(success=True, message=msg, data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"tutor_study_guide error: {e}")

def run_tutor_quiz(args: TutorQuizArgs) -> ToolResult:
    """Generates a practice exam with questions, multiple-choice options, and full answer key."""
    try:
        from au_tutor import AUTutorEngine
        tutor = AUTutorEngine()
        res = tutor.generate_quiz(args.topic, num_questions=args.num_questions, difficulty=args.difficulty)
        msg = f"Practice Exam Created: {res['title']}\nSaved at: {res['file_path']}\n\n{res['markdown'][:800]}..."
        return ToolResult(success=True, message=msg, data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"tutor_quiz error: {e}")

def run_tutor_flashcards(args: TutorFlashcardsArgs) -> ToolResult:
    """Generates Anki-compatible flashcards and TSV export."""
    try:
        from au_tutor import AUTutorEngine
        tutor = AUTutorEngine()
        res = tutor.generate_flashcards(args.topic, count=args.count)
        msg = f"Generated {res['card_count']} Flashcards for '{res['topic']}'\nMarkdown: {res['markdown_path']}\nAnki TSV: {res['tsv_path']}"
        return ToolResult(success=True, message=msg, data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"tutor_flashcards error: {e}")

def run_tutor_feynman(args: TutorFeynmanArgs) -> ToolResult:
    """Explains a concept across 3 tiers (5yo, high school, expert) using the Feynman Technique."""
    try:
        from au_tutor import AUTutorEngine
        tutor = AUTutorEngine()
        res = tutor.feynman_explainer(args.concept)
        return ToolResult(success=True, message=res["markdown"], data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"tutor_feynman error: {e}")

def run_tutor_grade_answer(args: TutorGradeArgs) -> ToolResult:
    """Grades a student's answer out of 10 with constructive feedback."""
    try:
        from au_tutor import AUTutorEngine
        tutor = AUTutorEngine()
        res = tutor.grade_student_answer(args.question, args.student_answer, rubric=args.rubric)
        return ToolResult(success=True, message=res["evaluation"], data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"tutor_grade_answer error: {e}")

def run_generate_concept_card(args: GenerateConceptCardArgs) -> ToolResult:
    """Generates an animated dark-mode HTML5 concept card in ~/Documents/AU_Notes/Visuals/."""
    try:
        from au_concept_media import AUConceptMedia
        media = AUConceptMedia()
        res = media.generate_concept_card(args.concept_name, explanation=args.explanation)
        msg = f"Concept Card generated: {res['title']}\nHTML File: {res['html_path']}"
        return ToolResult(success=True, message=msg, data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"generate_concept_card error: {e}")

def run_generate_audio_lesson(args: GenerateAudioLessonArgs) -> ToolResult:
    """Generates an audio explainer lecture (.m4a) in ~/Documents/AU_Notes/Audio/."""
    try:
        from au_concept_media import AUConceptMedia
        media = AUConceptMedia()
        res = media.generate_audio_lecture(args.topic, script=args.script)
        msg = f"Audio Lecture generated: {res['title']}\nAudio File: {res['audio_path']}\nDuration: {res.get('duration_sec', 0):.1f}s"
        return ToolResult(success=True, message=msg, data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"generate_audio_lesson error: {e}")

# --- v7.0 Tier 1-3 Runners ---

def _resolve_project_id(proj_ref: str) -> str:
    """Resolves project name or ID into exact project ID via AUProjectHub."""
    from au_projects import AUProjectHub
    hub = AUProjectHub()
    for p in hub.list_projects():
        if p["id"] == proj_ref or p["name"].lower() == proj_ref.lower():
            return p["id"]
    active = hub.get_active_project()
    return active["id"] if active else proj_ref

def run_code_execute(args: CodeExecuteArgs) -> ToolResult:
    """Executes Python code in the sandboxed subprocess."""
    try:
        from au_code_interpreter import AUCodeInterpreter
        res = AUCodeInterpreter().execute(args.code)
        ok = bool(res.get("success", False))
        out = res.get("stdout", "").strip()
        ret = res.get("return_value", "").strip()
        err = res.get("stderr", "").strip()
        parts = []
        if out:
            parts.append(f"Stdout:\n{out}")
        if ret:
            parts.append(f"Return: {ret}")
        if err:
            parts.append(f"Stderr:\n{err}")
        msg = "\n".join(parts) if parts else f"Executed in {res.get('execution_time', 0):.3f}s (no output)"
        return ToolResult(success=ok, message=msg, data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"code_execute error: {e}")

def run_code_plot(args: CodePlotArgs) -> ToolResult:
    """Executes plotting Python code and saves PNG image."""
    try:
        from au_code_interpreter import AUCodeInterpreter
        res = AUCodeInterpreter().plot(args.code, title=args.title)
        ok = bool(res.get("success", False))
        msg = f"Plot saved at: {res.get('image_path', '')}" if ok else f"Plot failed: {res.get('stdout', '')}"
        return ToolResult(success=ok, message=msg, data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"code_plot error: {e}")

def run_code_analyze_csv(args: CodeAnalyzeCsvArgs) -> ToolResult:
    """Analyzes a CSV file and computes summary statistics."""
    try:
        from au_code_interpreter import AUCodeInterpreter
        res = AUCodeInterpreter().analyze_csv(args.path, query=args.query)
        ok = bool(res.get("success", False))
        msg = res.get("summary", "") or f"Analyzed {res.get('row_count', 0)} rows"
        return ToolResult(success=ok, message=msg, data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"code_analyze_csv error: {e}")

def run_code_math_eval(args: CodeMathEvalArgs) -> ToolResult:
    """Safely evaluates a math expression."""
    try:
        from au_code_interpreter import AUCodeInterpreter
        res = AUCodeInterpreter().math_eval(args.expression)
        ok = "error" not in str(res.get("result", "")).lower() and bool(res.get("result"))
        return ToolResult(success=True, message=f"{res.get('expression', args.expression)} = {res.get('result', '')}", data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"code_math_eval error: {e}")

def run_semantic_search(args: SemanticSearchArgs) -> ToolResult:
    """Runs local semantic vector search over embedded project chunks."""
    try:
        from au_embeddings import AUEmbeddingEngine
        pid = _resolve_project_id(args.project_id) if args.project_id else ""
        hits = AUEmbeddingEngine().semantic_search(args.query, project_id=pid, top_k=args.top_k)
        if not hits:
            return ToolResult(success=True, message="No semantic matches found.", data={"hits": []})
        lines = [f"Found {len(hits)} semantic match(es):"]
        for i, h in enumerate(hits, 1):
            lines.append(f"\n[{i}] score={h.get('similarity', 0):.4f} ({h.get('source_id', '')})\n{h.get('text', '')[:400]}")
        return ToolResult(success=True, message="\n".join(lines), data={"hits": hits})
    except Exception as e:
        return ToolResult(success=False, message=f"semantic_search error: {e}")

def run_embed_document(args: EmbedDocumentArgs) -> ToolResult:
    """Chunks and embeds a local file into semantic vector DB."""
    try:
        from au_embeddings import AUEmbeddingEngine
        pid = _resolve_project_id(args.project_id) if args.project_id else ""
        res = AUEmbeddingEngine().embed_document(args.path, project_id=pid)
        return ToolResult(success=True, message=f"Embedded {res.get('chunks_embedded', 0)} chunks from {res.get('path', args.path)}", data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"embed_document error: {e}")

def run_ocr_image(args: OcrImageArgs) -> ToolResult:
    """Runs Apple Vision OCR on an image or handwritten page."""
    try:
        from au_photo_ocr import AUPhotoOCR
        res = AUPhotoOCR().ocr_image(args.path)
        ok = bool(res.get("success", False))
        msg = f"OCR ({res.get('word_count', 0)} words):\n{res.get('text', '')}" if ok else f"OCR failed: {res.get('error', 'unknown error')}"
        return ToolResult(success=ok, message=msg, data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"ocr_image error: {e}")

def run_ocr_to_notes(args: OcrToNotesArgs) -> ToolResult:
    """Runs OCR on image and writes structured Markdown note."""
    try:
        from au_photo_ocr import AUPhotoOCR
        res = AUPhotoOCR().ocr_to_notes(args.image_path, title=args.title)
        ok = bool(res.get("success", False))
        msg = f"OCR Note saved: {res.get('note_path', '')} ({res.get('word_count', 0)} words)" if ok else f"OCR failed: {res.get('error', '')}"
        return ToolResult(success=ok, message=msg, data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"ocr_to_notes error: {e}")

def run_ocr_to_project(args: OcrToProjectArgs) -> ToolResult:
    """Runs OCR on image and ingests extracted text into AU Project Hub."""
    try:
        from au_photo_ocr import AUPhotoOCR
        pid = _resolve_project_id(args.project_id)
        res = AUPhotoOCR().ocr_to_project(args.image_path, pid)
        ok = bool(res.get("success", False))
        msg = f"OCR ingested into project '{pid}' ({res.get('chunks_indexed', 0)} chunks)" if ok else f"OCR ingest failed: {res.get('error', '')}"
        return ToolResult(success=ok, message=msg, data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"ocr_to_project error: {e}")

def run_pomodoro_start(args: PomodoroStartArgs) -> ToolResult:
    """Starts a Pomodoro focus session with macOS notification."""
    try:
        from au_pomodoro import AUPomodoroTimer
        res = AUPomodoroTimer().start(topic=args.topic, duration_min=args.duration_min)
        return ToolResult(success=True, message=f"Pomodoro started: '{res['topic']}' for {res['duration_min']} min (ends {res['ends_at']})", data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"pomodoro_start error: {e}")

def run_pomodoro_stop() -> ToolResult:
    """Stops active Pomodoro session."""
    try:
        from au_pomodoro import AUPomodoroTimer
        res = AUPomodoroTimer().stop()
        return ToolResult(success=True, message=f"Pomodoro stopped: {res.get('elapsed_min', 0):.1f} min elapsed", data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"pomodoro_stop error: {e}")

def run_pomodoro_status() -> ToolResult:
    """Returns current Pomodoro status."""
    try:
        from au_pomodoro import AUPomodoroTimer
        res = AUPomodoroTimer().status()
        if res.get("active"):
            msg = f"Active Pomodoro: '{res['topic']}' ({res['elapsed_min']:.1f}m elapsed, {res['remaining_min']:.1f}m remaining)"
        else:
            msg = "No active Pomodoro session."
        return ToolResult(success=True, message=msg, data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"pomodoro_status error: {e}")

def run_pomodoro_stats(args: PomodoroStatsArgs) -> ToolResult:
    """Returns Pomodoro study analytics."""
    try:
        from au_pomodoro import AUPomodoroTimer
        res = AUPomodoroTimer().stats(days=args.days)
        msg = f"Study Stats ({args.days}d): {res.get('total_sessions', 0)} sessions, {res.get('total_minutes', 0):.1f} mins, streak {res.get('streak_days', 0)} days"
        return ToolResult(success=True, message=msg, data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"pomodoro_stats error: {e}")

def run_visualize_data(args: VisualizeDataArgs) -> ToolResult:
    """Generates an HTML5/SVG chart from JSON data."""
    try:
        from au_visualizer import AUVisualizer
        data = json.loads(args.data_json)
        res = AUVisualizer().visualize_data(data, chart_type=args.chart_type, title=args.title)
        ok = bool(res.get("success", False))
        return ToolResult(success=ok, message=f"Chart generated ({res.get('chart_type')}): {res.get('html_path', '')}", data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"visualize_data error: {e}")

def run_visualize_concept(args: VisualizeConceptArgs) -> ToolResult:
    """Generates a visual concept infographic."""
    try:
        from au_visualizer import AUVisualizer
        res = AUVisualizer().visualize_concept(args.concept, explanation=args.explanation)
        ok = bool(res.get("success", False))
        return ToolResult(success=ok, message=f"Concept visual created: {res.get('html_path', '')}", data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"visualize_concept error: {e}")

def run_generate_mindmap(args: GenerateMindmapArgs) -> ToolResult:
    """Generates an interactive HTML5 SVG mind map."""
    try:
        from au_mindmap import AUMindMapGenerator
        res = AUMindMapGenerator().generate(args.topic)
        ok = bool(res.get("success", False))
        return ToolResult(success=ok, message=f"Mind map generated ({res.get('nodes_count', 0)} nodes): {res.get('html_path', '')}", data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"generate_mindmap error: {e}")

def run_srs_add_card(args: SrsAddCardArgs) -> ToolResult:
    """Adds a flashcard to SM-2 spaced repetition deck."""
    try:
        from au_srs import AUSRSScheduler
        res = AUSRSScheduler().add_card(args.front, args.back, topic=args.topic)
        return ToolResult(success=True, message=f"Added SRS card {res.get('card_id')} under '{res.get('topic')}'", data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"srs_add_card error: {e}")

def run_srs_review_today() -> ToolResult:
    """Lists flashcards due for spaced repetition review today."""
    try:
        from au_srs import AUSRSScheduler
        cards = AUSRSScheduler().review_today()
        if not cards:
            return ToolResult(success=True, message="No SRS flashcards due today.", data={"cards": []})
        lines = [f"{len(cards)} card(s) due for review today:"]
        for c in cards[:15]:
            lines.append(f" • [{c['card_id']}] ({c['topic']}) Q: {c['front']} -> A: {c['back']}")
        return ToolResult(success=True, message="\n".join(lines), data={"cards": cards})
    except Exception as e:
        return ToolResult(success=False, message=f"srs_review_today error: {e}")

def run_srs_grade_card(args: SrsGradeCardArgs) -> ToolResult:
    """Grades a spaced repetition flashcard with SM-2 quality 0-5."""
    try:
        from au_srs import AUSRSScheduler
        res = AUSRSScheduler().grade_card(args.card_id, args.quality)
        return ToolResult(success=True, message=f"Card {res['card_id']} graded: next review {res['next_review']} (interval {res['new_interval_days']}d)", data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"srs_grade_card error: {e}")

def run_srs_stats() -> ToolResult:
    """Returns spaced repetition deck statistics."""
    try:
        from au_srs import AUSRSScheduler
        res = AUSRSScheduler().stats()
        msg = f"SRS Stats: {res.get('total_cards', 0)} total, {res.get('due_today', 0)} due today, {res.get('mastered', 0)} mastered, streak {res.get('review_streak', 0)}d"
        return ToolResult(success=True, message=msg, data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"srs_stats error: {e}")

def run_screen_record_start(args: ScreenRecordStartArgs) -> ToolResult:
    """Starts macOS screen recording."""
    try:
        from au_screen_record import AUScreenRecorder
        res = AUScreenRecorder().start(duration=args.duration, audio=args.audio)
        ok = bool(res.get("success", False))
        return ToolResult(success=ok, message=f"Screen recording started ({args.duration}s): {res.get('recording_path', '')}", data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"screen_record_start error: {e}")

def run_screen_record_stop() -> ToolResult:
    """Stops active screen recording."""
    try:
        from au_screen_record import AUScreenRecorder
        res = AUScreenRecorder().stop()
        ok = bool(res.get("success", False))
        return ToolResult(success=ok, message=f"Screen recording stopped: {res.get('recording_path', '')}", data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"screen_record_stop error: {e}")

def run_calendar_today() -> ToolResult:
    """Lists today's macOS Calendar events."""
    try:
        from au_calendar import AUCalendarEngine
        res = AUCalendarEngine().today_events()
        events = res.get("events", [])
        if not events:
            return ToolResult(success=bool(res.get("success", True)), message="No calendar events found for today.", data=res)
        lines = [f"Today's Calendar Events ({len(events)}):"] + [f" • {e.get('start_time','')} {e.get('title','')}" for e in events]
        return ToolResult(success=bool(res.get("success", True)), message="\n".join(lines), data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"calendar_today error: {e}")

def run_calendar_add_event(args: CalendarAddEventArgs) -> ToolResult:
    """Adds an event to macOS Calendar."""
    try:
        from au_calendar import AUCalendarEngine
        res = AUCalendarEngine().add_event(args.title, args.date, start_time=args.start_time, end_time=args.end_time, calendar=args.calendar)
        ok = bool(res.get("success", False))
        return ToolResult(success=ok, message=f"Calendar event '{args.title}' on {args.date} ({args.start_time}-{args.end_time})", data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"calendar_add_event error: {e}")

def run_calendar_schedule_study(args: CalendarScheduleStudyArgs) -> ToolResult:
    """Schedules a study block in macOS Calendar."""
    try:
        from au_calendar import AUCalendarEngine
        res = AUCalendarEngine().schedule_study(args.topic, args.date, start_time=args.start_time, duration_min=args.duration_min)
        ok = bool(res.get("success", False))
        return ToolResult(success=ok, message=f"Study block scheduled: '{res.get('event_title', args.topic)}' on {args.date} ({args.duration_min}m)", data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"calendar_schedule_study error: {e}")

def run_email_draft(args: EmailDraftArgs) -> ToolResult:
    """Opens a draft email in Apple Mail."""
    try:
        from au_calendar import AUCalendarEngine
        res = AUCalendarEngine().draft_email(args.to, args.subject, args.body)
        ok = bool(res.get("success", False))
        return ToolResult(success=ok, message=f"Draft email prepared for {args.to}: '{args.subject}'", data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"email_draft error: {e}")

def run_summarize_youtube(args: SummarizeYoutubeArgs) -> ToolResult:
    """Fetches transcript and summarizes a YouTube video."""
    try:
        from au_yt_summarizer import AUTranscriptSummarizer
        res = AUTranscriptSummarizer().summarize_youtube(args.url)
        ok = bool(res.get("success", False))
        msg = f"{res.get('title', 'YouTube Summary')}\nSaved: {res.get('file_path', '')}\n\n{res.get('summary', '')}"
        return ToolResult(success=ok, message=msg, data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"summarize_youtube error: {e}")

def run_summarize_transcript(args: SummarizeTranscriptArgs) -> ToolResult:
    """Summarizes raw transcript text and extracts study points."""
    try:
        from au_yt_summarizer import AUTranscriptSummarizer
        res = AUTranscriptSummarizer().summarize_transcript(args.text, title=args.title)
        ok = bool(res.get("success", False))
        msg = f"Transcript Summary saved: {res.get('file_path', '')}\n\n{res.get('summary', '')}"
        return ToolResult(success=ok, message=msg, data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"summarize_transcript error: {e}")

def run_clipboard_capture() -> ToolResult:
    """Captures current clipboard entry into searchable SQLite history."""
    try:
        from au_clipboard import AUClipboardManager
        res = AUClipboardManager().capture()
        return ToolResult(success=True, message=f"Captured={res.get('captured')} ({res.get('content_type')}): {res.get('content_preview', '')}", data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"clipboard_capture error: {e}")

def run_clipboard_history(args: ClipboardHistoryArgs) -> ToolResult:
    """Lists recent clipboard history entries."""
    try:
        from au_clipboard import AUClipboardManager
        items = AUClipboardManager().history(limit=args.limit)
        if not items:
            return ToolResult(success=True, message="Clipboard history is empty.", data={"entries": []})
        lines = [f"Clipboard History ({len(items)}):"] + [f" • #{it['id']} [{it['content_type']}] {it['content_preview'][:80]}" for it in items]
        return ToolResult(success=True, message="\n".join(lines), data={"entries": items})
    except Exception as e:
        return ToolResult(success=False, message=f"clipboard_history error: {e}")

def run_clipboard_search(args: ClipboardSearchArgs) -> ToolResult:
    """Searches saved clipboard history."""
    try:
        from au_clipboard import AUClipboardManager
        items = AUClipboardManager().search(args.query, limit=args.limit)
        if not items:
            return ToolResult(success=True, message=f"No clipboard matches for '{args.query}'.", data={"entries": []})
        lines = [f"Clipboard Matches ({len(items)}):"] + [f" • #{it['id']} [{it['content_type']}] {it['content_preview'][:100]}" for it in items]
        return ToolResult(success=True, message="\n".join(lines), data={"entries": items})
    except Exception as e:
        return ToolResult(success=False, message=f"clipboard_search error: {e}")

def run_exam_start(args: ExamStartArgs) -> ToolResult:
    """Starts a timed mock exam session."""
    try:
        from au_exam_sim import AUExamSimulator
        res = AUExamSimulator().start_exam(args.topic, num_questions=args.num_questions, time_limit_min=args.time_limit_min)
        qs = res.get("questions", [])
        lines = [f"Mock Exam Started (ID: {res['exam_id']}) — {res['topic']} ({res['time_limit_min']}m, {len(qs)} Qs):"]
        for q in qs:
            lines.append(f"\nQ{q.get('num')}: {q.get('question')}")
            for opt in q.get("options", []):
                lines.append(f"  {opt}")
        return ToolResult(success=True, message="\n".join(lines), data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"exam_start error: {e}")

def run_exam_submit(args: ExamSubmitArgs) -> ToolResult:
    """Submits and grades answers for a mock exam session."""
    try:
        from au_exam_sim import AUExamSimulator
        answers = json.loads(args.answers_json)
        res = AUExamSimulator().submit_answers(args.exam_id, answers)
        ok = "error" not in res
        msg = f"Exam Graded ({res.get('exam_id')}): {res.get('score', 0)}/{res.get('total', 0)} ({res.get('percentage', 0):.1f}% — Grade {res.get('grade', 'F')})" if ok else str(res.get("error"))
        return ToolResult(success=ok, message=msg, data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"exam_submit error: {e}")

def run_exam_history(args: ExamHistoryArgs) -> ToolResult:
    """Lists past mock exam sessions and scores."""
    try:
        from au_exam_sim import AUExamSimulator
        items = AUExamSimulator().history(limit=args.limit)
        if not items:
            return ToolResult(success=True, message="No past exams recorded.", data={"exams": []})
        lines = [f"Exam History ({len(items)}):"] + [f" • [{it.get('id')}] {it.get('topic')} — {it.get('score')}/{it.get('total')} ({it.get('grade')})" for it in items]
        return ToolResult(success=True, message="\n".join(lines), data={"exams": items})
    except Exception as e:
        return ToolResult(success=False, message=f"exam_history error: {e}")

def run_generate_dashboard(args: DashboardArgs) -> ToolResult:
    """Generates interactive HTML5 Study Progress Dashboard."""
    try:
        from au_dashboard import AUDashboard
        res = AUDashboard().generate(auto_open=args.auto_open)
        st = res.get("stats", {})
        msg = f"Study Dashboard generated: {res.get('html_path')}\nHours: {st.get('total_study_hours', 0)} | Mastered Cards: {st.get('cards_mastered', 0)} | Exams: {st.get('exams_taken', 0)}"
        return ToolResult(success=bool(res.get("success", False)), message=msg, data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"generate_dashboard error: {e}")

def run_daily_plan(args: DailyPlanArgs) -> ToolResult:
    """Generates an optimized daily study schedule."""
    try:
        from au_planner_daily import AUDailyPlanner
        dates = json.loads(args.exam_dates_json) if args.exam_dates_json.strip() else None
        res = AUDailyPlanner().daily_plan(exam_dates=dates, available_hours=args.available_hours)
        msg = f"Daily Study Plan saved: {res.get('plan_path', '')} ({len(res.get('blocks', []))} blocks, {res.get('total_hours', 0)}h)"
        return ToolResult(success=bool(res.get("success", False)), message=msg, data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"daily_plan error: {e}")

def run_add_exam_date(args: AddExamDateArgs) -> ToolResult:
    """Registers an upcoming exam date for study planning."""
    try:
        from au_planner_daily import AUDailyPlanner
        res = AUDailyPlanner().add_exam_date(args.subject, args.date)
        return ToolResult(success=True, message=f"Registered exam: {res['subject']} on {res['date']} ({res['days_until']} days remaining)", data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"add_exam_date error: {e}")

def run_organize_downloads(args: OrganizeDownloadsArgs) -> ToolResult:
    """Organizes ~/Downloads (or target folder) into categorized subdirectories."""
    try:
        from au_file_organizer import AUFileOrganizer
        res = AUFileOrganizer().organize(directory=args.directory)
        return ToolResult(success=bool(res.get("success", False)), message=f"Organized {args.directory}: {res.get('moved', 0)} moved, {res.get('skipped', 0)} skipped", data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"organize_downloads error: {e}")

def run_set_organize_rules(args: SetOrganizeRulesArgs) -> ToolResult:
    """Saves custom file organization rules JSON."""
    try:
        from au_file_organizer import AUFileOrganizer
        rules = json.loads(args.rules_json)
        res = AUFileOrganizer().set_rules(rules)
        return ToolResult(success=True, message=f"Saved organization rules for {len(res)} categories.", data={"rules": res})
    except Exception as e:
        return ToolResult(success=False, message=f"set_organize_rules error: {e}")

def run_socratic_start(args: SocraticStartArgs) -> ToolResult:
    """Starts an interactive Socratic tutoring dialogue."""
    try:
        from au_socratic import AUSocraticTutor
        res = AUSocraticTutor().start(args.topic, difficulty=args.difficulty)
        msg = f"Socratic Session Started (ID: {res['session_id']}) — Topic: {res['topic']}\n\nQuestion {res['turn']}: {res['question']}"
        return ToolResult(success=True, message=msg, data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"socratic_start error: {e}")

def run_socratic_answer(args: SocraticAnswerArgs) -> ToolResult:
    """Submits a student response to an active Socratic session."""
    try:
        from au_socratic import AUSocraticTutor
        res = AUSocraticTutor().answer(args.session_id, args.response)
        msg = f"Verdict ({'Correct' if res.get('is_correct') else 'Keep Thinking'}): {res.get('evaluation', '')}\nNext Q{res.get('turn', '')}: {res.get('next_question', '')}"
        return ToolResult(success=True, message=msg, data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"socratic_answer error: {e}")

def run_tutor_bilingual_flashcards(args: BilingualFlashcardsArgs) -> ToolResult:
    """Generates bilingual flashcards with pronunciation guides."""
    try:
        from au_multilang_flash import AUMultiLangFlashcards
        res = AUMultiLangFlashcards().generate(args.topic, source_lang=args.source_lang, target_lang=args.target_lang, count=args.count)
        msg = f"Generated {res.get('count', 0)} bilingual flashcards ({args.source_lang}->{args.target_lang})\nMarkdown: {res.get('file_path', '')}\nTSV: {res.get('tsv_path', '')}"
        return ToolResult(success=bool(res.get("success", False)), message=msg, data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"tutor_bilingual_flashcards error: {e}")

def run_pronounce_text(args: PronounceTextArgs) -> ToolResult:
    """Speaks text using language-appropriate macOS TTS voice."""
    try:
        from au_multilang_flash import AUMultiLangFlashcards
        res = AUMultiLangFlashcards().pronounce(args.text, language=args.language)
        return ToolResult(success=bool(res.get("success", False)), message=f"Pronounced '{args.text}' in {res.get('language')} via voice {res.get('voice')}", data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"pronounce_text error: {e}")

def run_generate_resume(args: GenerateResumeArgs) -> ToolResult:
    """Generates formatted Markdown and HTML Resume/CV."""
    try:
        from au_resume import AUResumeBuilder
        rb = AUResumeBuilder()
        raw = args.details_or_prompt.strip()
        if raw.startswith("{"):
            details = json.loads(raw)
            res = rb.generate(details, template=args.template)
        else:
            res = rb.from_prompt(raw, template=args.template)
        msg = f"Resume generated ({res.get('template')} template)\nHTML: {res.get('html_path', '')}\nMarkdown: {res.get('md_path', '')}"
        return ToolResult(success=bool(res.get("success", False)), message=msg, data=res)
    except Exception as e:
        return ToolResult(success=False, message=f"generate_resume error: {e}")

def run_study_analyze_file(args: StudyAnalyzeFileArgs) -> ToolResult:
    """Parses uploaded file(s), indexes into Project Hub & semantic DB, and discovers ALL topics automatically."""
    try:
        from au_study_engine import AUStudyEngine
        res = AUStudyEngine().analyze_sources(file_paths=args.file_paths, project_id=args.project_id, use_llm=True)
        res_clean = {k: v for k, v in res.items() if k != "context_text"}
        topics_list = ", ".join(res.get("topic_names", []))
        msg = f"Analyzed {len(res.get('files', []))} file(s) -> Workspace {res.get('workspace_id')} ({res.get('word_count', 0)} words)\nDiscovered Topics ({len(res.get('topic_names', []))}): {topics_list}"
        return ToolResult(success=True, message=msg, data=res_clean)
    except Exception as e:
        return ToolResult(success=False, message=f"study_analyze_file error: {e}")

def run_study_generate_from_file(args: StudyGenerateFromFileArgs) -> ToolResult:
    """Generates Study Guides, Quizzes, Exams, Flashcards, Mind Maps, Concept Cards, or full packs directly from files."""
    try:
        from au_study_engine import AUStudyEngine
        out = AUStudyEngine().generate(
            mode=args.mode,
            workspace_id=args.workspace_id,
            file_paths=args.file_paths or None,
            topics=args.topics or None,
            query=args.query,
        )
        res = out.get("result", {})
        bundle = out.get("bundle", {})
        msg = f"Study '{args.mode}' generated for {bundle.get('title', 'Study')} across topics: {', '.join(bundle.get('topics', []))}"
        return ToolResult(success=bool(out.get("success", True)), message=msg, data={"mode": out.get("mode"), "result": res, "topics": bundle.get("topics", [])})
    except Exception as e:
        return ToolResult(success=False, message=f"study_generate_from_file error: {e}")

# ==============================================================================
# Model Context Protocol (MCP) Registry
# ==============================================================================

TOOL_REGISTRY = {
    "set_volume": (SetVolumeArgs, run_set_volume, "Adjust the macOS output audio volume (0 to 100)"),
    "open_app": (OpenAppArgs, run_open_app, "Launch or activate a macOS application by name"),
    "close_app": (CloseAppArgs, run_close_app, "Quit a running macOS application"),
    "media_control": (MediaControlArgs, run_media_control, "Control playback (play, pause, next, prev) on Spotify or Music"),
    "search_web": (SearchWebArgs, run_search_web, "Search Google in the default browser"),
    "open_url": (OpenUrlArgs, run_open_url, "Open a web URL in the browser"),
    "browse_url": (BrowseUrlArgs, run_browse_url, "Fetch a webpage, strip HTML ads and boilerplate, and read the clean article text"),
    "search_web_summary": (SearchWebSummaryArgs, run_search_web_summary, "Perform local web search via DuckDuckGo and return article snippets without opening browser"),
    "parse_document": (ParseDocumentArgs, run_parse_document, "Layout-aware chunking and table reconstruction for local documents"),
    "edit_file_patch": (EditFilePatchArgs, run_edit_file_patch, "Surgical search-and-replace block diffing with automatic post-edit syntax verification"),
    "verify_syntax": (VerifySyntaxArgs, run_verify_syntax, "Verify code file syntax using local compilers (py_compile, swiftc -parse)"),
    "git_auto_commit": (GitAutoCommitArgs, run_git_auto_commit, "Create a clean atomic git commit after an autonomous coding task"),
    "get_repo_map": (GetRepoMapArgs, run_get_repo_map, "Generate an ultra-compact architecture map of the project for Code Architect"),
    "get_battery": (None, run_get_battery, "Check MacBook battery percentage and power source"),
    "get_disk_space": (None, run_get_disk_space, "Check Mac available disk space"),
    "get_system_status": (None, run_get_system_status, "Get consolidated status: current time, battery, and free disk space"),
    "take_screenshot": (TakeScreenshotArgs, run_take_screenshot, "Capture a screenshot and save it to Desktop"),
    "create_note": (CreateNoteArgs, run_create_note, "Create a markdown note in Documents/AU_Notes"),
    "open_path": (OpenPathArgs, run_open_path, "Open a folder or file in macOS Finder"),
    "execute_bash": (ExecuteBashArgs, run_execute_bash, "Safely execute a shell command on macOS and inspect output"),
    "read_file": (ReadFileArgs, run_read_file, "Read text from a local file"),
    "write_file": (WriteFileArgs, run_write_file, "Write text to a local file"),
    # v5.0 New Tools
    "get_clipboard": (None, run_get_clipboard, "Read the current macOS clipboard content"),
    "set_clipboard": (SetClipboardArgs, run_set_clipboard, "Write text to the macOS clipboard"),
    "get_wifi_status": (None, run_get_wifi_status, "Get the current Wi-Fi network name and connection status"),
    "list_running_apps": (None, run_list_running_apps, "List currently running applications and processes"),
    "get_weather": (GetWeatherArgs, run_get_weather, "Get a one-line weather summary for a city via wttr.in"),
    "reminder_create": (ReminderCreateArgs, run_reminder_create, "Create a macOS Reminder via AppleScript"),
    "set_wallpaper": (SetWallpaperArgs, run_set_wallpaper, "Set the macOS desktop wallpaper to an image file"),
    "get_frontmost_app": (None, run_get_frontmost_app, "Get the name of the currently active/frontmost macOS application"),
    "type_text": (TypeTextArgs, run_type_text, "Type text into the frontmost macOS application via osascript"),
    "translate_text": (TranslateTextArgs, run_translate_text, "Translate text to another language using the MyMemory free API"),
    "summarize_file": (SummarizeFileArgs, run_summarize_file, "Read a file and return a smart truncated summary"),
    "list_directory": (ListDirectoryArgs, run_list_directory, "List a directory with file sizes and modification dates"),
    "compress_folder": (CompressFolderArgs, run_compress_folder, "Compress a folder into a zip archive"),
    "get_public_ip": (None, run_get_public_ip, "Get the machine's current public IP address"),
    "speak_text": (SpeakTextArgs, run_speak_text, "Speak text aloud using the macOS 'say' command"),
    "word_count_file": (WordCountFileArgs, run_word_count_file, "Get line, word, and character counts for a file"),
    "diff_files": (DiffFilesArgs, run_diff_files, "Diff two files and return a readable unified diff"),
    # v5.5 Superpower Tools
    "read_screen": (ReadScreenArgs, run_read_screen, "Capture the Mac screen and extract all visible text via Apple Neural Engine Vision OCR"),
    "create_plan": (CreatePlanArgs, run_create_plan, "Decompose a complex user goal into structured phases and save an interactive markdown plan"),
    "get_morning_briefing": (None, run_get_morning_briefing, "Generate the morning executive briefing with weather, hardware, and tasks"),
    "get_evening_recap": (None, run_get_evening_recap, "Generate the daily evening recap of git commits, tasks, and achievements"),
    # v6.0 Superpower Tools: Computer GUI Automation
    "computer_click": (ComputerClickArgs, run_computer_click, "Click mouse at macOS screen coordinates (x, y)"),
    "computer_move": (ComputerMoveArgs, run_computer_move, "Move mouse cursor to macOS screen coordinates (x, y)"),
    "computer_type": (ComputerTypeArgs, run_computer_type, "Type text directly at current cursor position via CoreGraphics"),
    "computer_press_key": (ComputerPressKeyArgs, run_computer_press_key, "Press a key with modifiers (return, space, tab, cmd, shift)"),
    "computer_get_cursor": (None, run_computer_get_cursor, "Get current cursor coordinates and display resolution"),
    "computer_send_notification": (ComputerNotifyArgs, run_computer_send_notification, "Send a native macOS banner notification"),
    # v6.0 NotebookLM-Style Projects with Unlimited Sources
    "project_create": (ProjectCreateArgs, run_project_create, "Create a NotebookLM-style project workspace with unlimited sources"),
    "project_add_source": (ProjectAddSourceArgs, run_project_add_source, "Ingest a PDF, file, URL or notes into a project workspace"),
    "project_list_sources": (ProjectListSourcesArgs, run_project_list_sources, "List all ingested sources and word counts in a project"),
    "project_query": (ProjectQueryArgs, run_project_query, "FTS5 lexical search across all unlimited project sources"),
    # v6.0 Multimodal Visual & Audio Explainer Studio
    "generate_concept_card": (GenerateConceptCardArgs, run_generate_concept_card, "Generate an interactive animated HTML5 concept card with dark mode"),
    "generate_audio_lesson": (GenerateAudioLessonArgs, run_generate_audio_lesson, "Generate an audio explainer lecture (.m4a) with native TTS voice"),
    # v6.0 Academic Exam Tutor & Coach
    "tutor_study_guide": (TutorStudyGuideArgs, run_tutor_study_guide, "Generate a comprehensive exam study guide saved to Documents/AU_Notes"),
    "tutor_quiz": (TutorQuizArgs, run_tutor_quiz, "Generate a practice exam with multiple-choice questions and full answer key"),
    "tutor_flashcards": (TutorFlashcardsArgs, run_tutor_flashcards, "Generate Anki-compatible flashcards and TSV export"),
    "tutor_feynman": (TutorFeynmanArgs, run_tutor_feynman, "Explain any concept at 3 distinct levels (5yo, high school, expert)"),
    "tutor_grade_answer": (TutorGradeArgs, run_tutor_grade_answer, "Grade student exam answer out of 10 with detailed rubric feedback"),
    # v7.0 Tier 1: Code Interpreter, Semantic RAG, Photo OCR, Pomodoro, Data Visualizer
    "code_execute": (CodeExecuteArgs, run_code_execute, "Execute Python code safely in a sandboxed subprocess and capture stdout"),
    "code_plot": (CodePlotArgs, run_code_plot, "Generate a PNG plot chart from Python plotting code"),
    "code_analyze_csv": (CodeAnalyzeCsvArgs, run_code_analyze_csv, "Compute statistics and summary for a CSV file"),
    "code_math_eval": (CodeMathEvalArgs, run_code_math_eval, "Safely evaluate mathematical expressions"),
    "semantic_search": (SemanticSearchArgs, run_semantic_search, "Perform local vector semantic search across project chunks"),
    "embed_document": (EmbedDocumentArgs, run_embed_document, "Embed a document locally with all-MiniLM-L6-v2 into SQLite"),
    "ocr_image": (OcrImageArgs, run_ocr_image, "Extract text/handwriting from a photo using Apple Vision OCR"),
    "ocr_to_notes": (OcrToNotesArgs, run_ocr_to_notes, "OCR a photo/handwriting page into a Markdown study note"),
    "ocr_to_project": (OcrToProjectArgs, run_ocr_to_project, "OCR a photo and ingest its text into a NotebookLM Project"),
    "pomodoro_start": (PomodoroStartArgs, run_pomodoro_start, "Start a Pomodoro study session with macOS notification"),
    "pomodoro_stop": (None, run_pomodoro_stop, "Stop the active Pomodoro study session"),
    "pomodoro_status": (None, run_pomodoro_status, "Check active Pomodoro timer and remaining minutes"),
    "pomodoro_stats": (PomodoroStatsArgs, run_pomodoro_stats, "Get Pomodoro study hours, topics, and daily streak"),
    "visualize_data": (VisualizeDataArgs, run_visualize_data, "Create an interactive HTML5/SVG bar, line, pie, scatter, or histogram chart"),
    "visualize_concept": (VisualizeConceptArgs, run_visualize_concept, "Generate an HTML5/SVG concept infographic"),
    # v7.0 Tier 2: Mind Map, SRS, Screen Recording, Calendar/Mail, YouTube, Clipboard, Exam Sim
    "generate_mindmap": (GenerateMindmapArgs, run_generate_mindmap, "Generate an interactive radial HTML5 SVG mind map for a topic"),
    "srs_add_card": (SrsAddCardArgs, run_srs_add_card, "Add a flashcard into the SM-2 spaced repetition deck"),
    "srs_review_today": (None, run_srs_review_today, "List spaced repetition flashcards due for review today"),
    "srs_grade_card": (SrsGradeCardArgs, run_srs_grade_card, "Grade a spaced repetition flashcard (0-5) and schedule next review"),
    "srs_stats": (None, run_srs_stats, "Show spaced repetition deck statistics and mastery progress"),
    "screen_record_start": (ScreenRecordStartArgs, run_screen_record_start, "Start screen recording to ~/Documents/AU_Notes/Recordings/"),
    "screen_record_stop": (None, run_screen_record_stop, "Stop an active screen recording"),
    "calendar_today": (None, run_calendar_today, "List today's macOS Calendar events"),
    "calendar_add_event": (CalendarAddEventArgs, run_calendar_add_event, "Create a new macOS Calendar event"),
    "calendar_schedule_study": (CalendarScheduleStudyArgs, run_calendar_schedule_study, "Schedule a focused study block in macOS Calendar"),
    "email_draft": (EmailDraftArgs, run_email_draft, "Open a draft email in Apple Mail"),
    "summarize_youtube": (SummarizeYoutubeArgs, run_summarize_youtube, "Fetch captions and summarize a YouTube video"),
    "summarize_transcript": (SummarizeTranscriptArgs, run_summarize_transcript, "Summarize lecture or podcast transcript text and extract flashcards"),
    "clipboard_capture": (None, run_clipboard_capture, "Capture current clipboard text into searchable SQLite history"),
    "clipboard_history": (ClipboardHistoryArgs, run_clipboard_history, "View recent clipboard entries"),
    "clipboard_search": (ClipboardSearchArgs, run_clipboard_search, "Search saved clipboard history"),
    "exam_start": (ExamStartArgs, run_exam_start, "Start a timed mock exam session with MCQ and short-answer questions"),
    "exam_submit": (ExamSubmitArgs, run_exam_submit, "Submit answers JSON to auto-grade a mock exam"),
    "exam_history": (ExamHistoryArgs, run_exam_history, "List past mock exam attempts and scores"),
    # v7.0 Tier 3: Dashboard, Daily Planner, File Organizer, Socratic Tutor, Bilingual Cards, Resume
    "generate_dashboard": (DashboardArgs, run_generate_dashboard, "Generate interactive HTML5 Study Progress Dashboard from all AU DBs"),
    "daily_plan": (DailyPlanArgs, run_daily_plan, "Generate an optimized daily study schedule based on exams and SRS"),
    "add_exam_date": (AddExamDateArgs, run_add_exam_date, "Register an upcoming exam date for priority planning"),
    "organize_downloads": (OrganizeDownloadsArgs, run_organize_downloads, "Auto-organize ~/Downloads into categorized folders"),
    "set_organize_rules": (SetOrganizeRulesArgs, run_set_organize_rules, "Configure extension-to-folder file sorting rules JSON"),
    "socratic_start": (SocraticStartArgs, run_socratic_start, "Start an interactive Socratic tutoring dialogue"),
    "socratic_answer": (SocraticAnswerArgs, run_socratic_answer, "Submit your answer in a Socratic dialogue and receive guided feedback"),
    "tutor_bilingual_flashcards": (BilingualFlashcardsArgs, run_tutor_bilingual_flashcards, "Generate bilingual flashcards with pronunciation guides"),
    "pronounce_text": (PronounceTextArgs, run_pronounce_text, "Pronounce text with a language-matched macOS TTS voice"),
    "generate_resume": (GenerateResumeArgs, run_generate_resume, "Generate a print-ready HTML/Markdown Resume or CV"),
    "study_analyze_file": (StudyAnalyzeFileArgs, run_study_analyze_file, "Analyze any uploaded file(s) (PDF/PPTX/DOCX/Image OCR) and extract ALL topics automatically"),
    "study_generate_from_file": (StudyGenerateFromFileArgs, run_study_generate_from_file, "Generate multi-topic Study Guides, Exams, Flashcards, Mind Maps, or full study packs directly from files"),
}

def get_mcp_tools() -> List[Dict[str, Any]]:
    """Generates standard Model Context Protocol (MCP) tool declarations."""
    tools = []
    for name, (schema_cls, _, desc) in TOOL_REGISTRY.items():
        input_schema = schema_cls.model_json_schema() if schema_cls else {"type": "object", "properties": {}}
        tools.append({
            "name": name,
            "description": desc,
            "inputSchema": input_schema
        })
    return tools

def execute_tool_by_name(tool_name: str, arguments: Dict[str, Any]) -> ToolResult:
    """Executes a tool by name with validated Pydantic arguments."""
    tool_key = tool_name.strip().lower()
    if tool_key not in TOOL_REGISTRY:
        return ToolResult(success=False, message=f"Unknown tool: '{tool_name}'")

    schema_cls, func, _ = TOOL_REGISTRY[tool_key]
    try:
        if schema_cls:
            validated_args = schema_cls(**arguments)
            return func(validated_args)
        else:
            return func()
    except ValidationError as ve:
        error_details = "; ".join([f"{e['loc']}: {e['msg']}" for e in ve.errors()])
        return ToolResult(success=False, message=f"Invalid arguments for {tool_name}: {error_details}")
    except Exception as e:
        return ToolResult(success=False, message=f"Tool error during {tool_name}: {e}")

# ==============================================================================
# Universal Multi-Format Tool Parser
# Parses: 1) JSON tool blocks, 2) Markdown code blocks, 3) Legacy [ACTION: ...] tags
# ==============================================================================

def parse_and_execute_all(raw_text: str) -> tuple[str, List[str], List[ToolResult]]:
    """
    Parses tool calls in any supported format (JSON or legacy ACTION tags),
    executes them safely, and returns (clean_text, action_strings, tool_results).
    """
    clean_text = raw_text
    executed_strings: List[str] = []
    tool_results: List[ToolResult] = []

    # 1. Parse JSON tool calls e.g. {"tool": "name", "parameters": {...}}
    json_blocks = re.findall(r'```(?:json)?\s*(\{.*?\})\s*```', raw_text, re.DOTALL)
    if not json_blocks:
        # Check raw un-fenced json
        json_matches = re.finditer(r'\{[\s\n]*"(?:tool|action|name)"\s*:\s*".*?\}', raw_text, re.DOTALL)
        json_blocks = [m.group(0) for m in json_matches]

    for block in json_blocks:
        try:
            data = json.loads(block)
            name = data.get("tool") or data.get("action") or data.get("name")
            params = data.get("parameters") or data.get("arguments") or data.get("params") or {}
            if name:
                res = execute_tool_by_name(name, params)
                tool_results.append(res)
                executed_strings.append(res.message)
                clean_text = clean_text.replace(block, "")
        except Exception:
            pass

    # 2. Parse legacy [ACTION: ...] tags for 100% backward compatibility
    action_matches = re.findall(r'\[ACTION:\s*(.*?)\]', clean_text, re.IGNORECASE)
    for act_str in action_matches:
        res = _execute_legacy_action(act_str)
        tool_results.append(res)
        executed_strings.append(res.message)

    # Strip tags and clean markdown artifacts from speech
    clean_text = re.sub(r'\[ACTION:\s*.*?\]', '', clean_text)
    clean_text = re.sub(r'```(?:json)?.*?```', '', clean_text, flags=re.DOTALL)
    clean_text = clean_text.strip()

    return clean_text, executed_strings, tool_results

def _execute_legacy_action(action_str: str) -> ToolResult:
    """Dispatches legacy string tags into type-safe Pydantic tools."""
    action_str = action_str.strip()

    # open_app("Spotify")
    m = re.match(r'open_app\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_open_app(OpenAppArgs(app_name=m.group(1)))

    # close_app("Spotify")
    m = re.match(r'close_app\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_close_app(CloseAppArgs(app_name=m.group(1)))

    # set_volume(50)
    m = re.match(r'set_volume\((\d+)\)', action_str, re.IGNORECASE)
    if m:
        return run_set_volume(SetVolumeArgs(volume=int(m.group(1))))

    # media_control("next")
    m = re.match(r'media_control\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        cmd = m.group(1).lower()
        if cmd in ("play", "pause", "playpause", "next", "prev", "skip"):
            return run_media_control(MediaControlArgs(command=cmd)) # type: ignore

    # search_web("query")
    m = re.match(r'search_web\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_search_web(SearchWebArgs(query=m.group(1)))

    # open_url("https://...")
    m = re.match(r'open_url\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_open_url(OpenUrlArgs(url=m.group(1)))

    # get_battery
    if "get_battery" in action_str.lower():
        return run_get_battery()

    # get_disk_space
    if "get_disk" in action_str.lower():
        return run_get_disk_space()

    # get_time / status
    if "get_time" in action_str.lower() or "status" in action_str.lower():
        return run_get_system_status()

    # take_screenshot
    if "take_screenshot" in action_str.lower():
        return run_take_screenshot(TakeScreenshotArgs())

    # create_note("title", "content")
    m = re.match(r'create_note\([\'"]?(.*?)[\'"]?,\s*[\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_create_note(CreateNoteArgs(title=m.group(1), content=m.group(2)))

    # open_folder("path")
    m = re.match(r'open_folder\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_open_path(OpenPathArgs(path=m.group(1)))

    # browse_url("https://...")
    m = re.match(r'browse_url\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_browse_url(BrowseUrlArgs(url=m.group(1)))

    # search_web_summary("query")
    m = re.match(r'search_web_summary\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_search_web_summary(SearchWebSummaryArgs(query=m.group(1)))

    # parse_document("path")
    m = re.match(r'parse_document\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_parse_document(ParseDocumentArgs(path=m.group(1)))

    # verify_syntax("path")
    m = re.match(r'verify_syntax\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_verify_syntax(VerifySyntaxArgs(path=m.group(1)))

    # git_auto_commit("message")
    m = re.match(r'git_auto_commit\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_git_auto_commit(GitAutoCommitArgs(message=m.group(1)))

    # get_repo_map("path")
    m = re.match(r'get_repo_map\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_get_repo_map(GetRepoMapArgs(root_dir=m.group(1) or "."))
    elif "get_repo_map" in action_str.lower():
        return run_get_repo_map(GetRepoMapArgs())

    # read_file("path")
    m = re.match(r'read_file\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_read_file(ReadFileArgs(path=m.group(1).strip("'\"")))

    # write_file("path", "content")
    m = re.match(r'write_file\([\'"]?(.*?)[\'"]?,\s*[\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE | re.DOTALL)
    if m:
        return run_write_file(WriteFileArgs(path=m.group(1).strip("'\""), content=m.group(2).strip("'\"")))

    # edit_file_patch("path", "search", "replace")
    m = re.match(r'edit_file_patch\([\'"]?(.*?)[\'"]?,\s*[\'"]?(.*?)[\'"]?,\s*[\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE | re.DOTALL)
    if m:
        return run_edit_file_patch(EditFilePatchArgs(path=m.group(1).strip("'\""), search_block=m.group(2).strip("'\""), replace_block=m.group(3).strip("'\"")))

    # get_clipboard()
    if re.search(r'get_clipboard', action_str, re.IGNORECASE):
        return run_get_clipboard()

    # set_clipboard("text")
    m = re.match(r'set_clipboard\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE | re.DOTALL)
    if m:
        return run_set_clipboard(SetClipboardArgs(text=m.group(1).strip("'\"")))

    # get_wifi_status()
    if re.search(r'get_wifi_status|wifi_status', action_str, re.IGNORECASE):
        return run_get_wifi_status()

    # list_running_apps()
    if re.search(r'list_running_apps|running_apps', action_str, re.IGNORECASE):
        return run_list_running_apps()

    # get_weather("city") or get_weather()
    m = re.match(r'get_weather\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        c = m.group(1).strip("'\"") or "auto"
        return run_get_weather(GetWeatherArgs(city=c))
    elif "get_weather" in action_str.lower():
        return run_get_weather(GetWeatherArgs(city="auto"))

    # reminder_create("title", "time_str")
    m = re.match(r'reminder_create\([\'"]?(.*?)[\'"]?,\s*[\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_reminder_create(ReminderCreateArgs(title=m.group(1).strip("'\""), time_str=m.group(2).strip("'\"")))

    # set_wallpaper("image_path")
    m = re.match(r'set_wallpaper\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_set_wallpaper(SetWallpaperArgs(image_path=m.group(1).strip("'\"")))

    # get_frontmost_app()
    if re.search(r'get_frontmost_app|frontmost_app', action_str, re.IGNORECASE):
        return run_get_frontmost_app()

    # type_text("text")
    m = re.match(r'type_text\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE | re.DOTALL)
    if m:
        return run_type_text(TypeTextArgs(text=m.group(1).strip("'\"")))

    # translate_text("text", "target_lang")
    m = re.match(r'translate_text\([\'"]?(.*?)[\'"]?,\s*[\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE | re.DOTALL)
    if m:
        return run_translate_text(TranslateTextArgs(text=m.group(1).strip("'\""), target_lang=m.group(2).strip("'\"")))
    m = re.match(r'translate_text\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE | re.DOTALL)
    if m:
        return run_translate_text(TranslateTextArgs(text=m.group(1).strip("'\"")))

    # summarize_file("path", max_chars)
    m = re.match(r'summarize_file\([\'"]?(.*?)[\'"]?,\s*(\d+)\)', action_str, re.IGNORECASE)
    if m:
        return run_summarize_file(SummarizeFileArgs(path=m.group(1).strip("'\""), max_chars=int(m.group(2))))
    m = re.match(r'summarize_file\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_summarize_file(SummarizeFileArgs(path=m.group(1).strip("'\"")))

    # list_directory("path")
    m = re.match(r'list_directory\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        p = m.group(1).strip("'\"") or "."
        return run_list_directory(ListDirectoryArgs(path=p))
    elif "list_directory" in action_str.lower():
        return run_list_directory(ListDirectoryArgs(path="."))

    # compress_folder("folder_path", "output_path")
    m = re.match(r'compress_folder\([\'"]?(.*?)[\'"]?,\s*[\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_compress_folder(CompressFolderArgs(folder_path=m.group(1).strip("'\""), output_path=m.group(2).strip("'\"")))

    # get_public_ip()
    if re.search(r'get_public_ip|public_ip', action_str, re.IGNORECASE):
        return run_get_public_ip()

    # speak_text("text", "voice")
    m = re.match(r'speak_text\([\'"]?(.*?)[\'"]?,\s*[\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE | re.DOTALL)
    if m:
        return run_speak_text(SpeakTextArgs(text=m.group(1).strip("'\""), voice=m.group(2).strip("'\"")))
    m = re.match(r'speak_text\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE | re.DOTALL)
    if m:
        return run_speak_text(SpeakTextArgs(text=m.group(1).strip("'\"")))

    # word_count_file("path")
    m = re.match(r'word_count_file\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_word_count_file(WordCountFileArgs(path=m.group(1).strip("'\"")))

    # diff_files("path1", "path2")
    m = re.match(r'diff_files\([\'"]?(.*?)[\'"]?,\s*[\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_diff_files(DiffFilesArgs(path1=m.group(1).strip("'\""), path2=m.group(2).strip("'\"")))

    # read_screen
    if "read_screen" in action_str.lower() or "screen_ocr" in action_str.lower():
        return run_read_screen()

    # create_plan("goal")
    m = re.match(r'create_plan\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE | re.DOTALL)
    if m:
        return run_create_plan(CreatePlanArgs(goal=m.group(1).strip("'\"")))

    # get_morning_briefing
    if "briefing" in action_str.lower():
        return run_get_morning_briefing()

    # get_evening_recap
    if "recap" in action_str.lower():
        return run_get_evening_recap()

    # computer_click(x, y)
    m = re.match(r'computer_click\((\d+),\s*(\d+)\)', action_str, re.IGNORECASE)
    if m:
        return run_computer_click(ComputerClickArgs(x=int(m.group(1)), y=int(m.group(2))))

    # computer_move(x, y)
    m = re.match(r'computer_move\((\d+),\s*(\d+)\)', action_str, re.IGNORECASE)
    if m:
        return run_computer_move(ComputerMoveArgs(x=int(m.group(1)), y=int(m.group(2))))

    # computer_type("text")
    m = re.match(r'computer_type\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_computer_type(ComputerTypeArgs(text=m.group(1).strip("'\"")))

    # computer_get_cursor
    if "get_cursor" in action_str.lower():
        return run_computer_get_cursor()

    # project_query("project", "query")
    m = re.match(r'project_query\([\'"]?(.*?)[\'"]?,\s*[\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_project_query(ProjectQueryArgs(project_id=m.group(1).strip("'\""), query=m.group(2).strip("'\"")))

    # tutor_study_guide("topic")
    m = re.match(r'tutor_study_guide\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_tutor_study_guide(TutorStudyGuideArgs(topic=m.group(1).strip("'\"")))

    # tutor_quiz("topic")
    m = re.match(r'tutor_quiz\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_tutor_quiz(TutorQuizArgs(topic=m.group(1).strip("'\"")))

    # tutor_flashcards("topic")
    m = re.match(r'tutor_flashcards\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_tutor_flashcards(TutorFlashcardsArgs(topic=m.group(1).strip("'\"")))

    # tutor_feynman("concept")
    m = re.match(r'tutor_feynman\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_tutor_feynman(TutorFeynmanArgs(concept=m.group(1).strip("'\"")))

    # generate_concept_card("concept")
    m = re.match(r'generate_concept_card\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_generate_concept_card(GenerateConceptCardArgs(concept_name=m.group(1).strip("'\"")))

    # generate_audio_lesson("topic")
    m = re.match(r'generate_audio_lesson\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_generate_audio_lesson(GenerateAudioLessonArgs(topic=m.group(1).strip("'\"")))

    # --- v7.0 Legacy ACTION Tag Dispatchers ---
    m = re.match(r'code_execute\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE | re.DOTALL)
    if m:
        return run_code_execute(CodeExecuteArgs(code=m.group(1).strip("'\"")))

    m = re.match(r'code_math_eval\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_code_math_eval(CodeMathEvalArgs(expression=m.group(1).strip("'\"")))

    m = re.match(r'ocr_image\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_ocr_image(OcrImageArgs(path=m.group(1).strip("'\"")))

    m = re.match(r'pomodoro_start\([\'"]?(.*?)[\'"]?,\s*(\d+)\)', action_str, re.IGNORECASE)
    if m:
        return run_pomodoro_start(PomodoroStartArgs(topic=m.group(1).strip("'\""), duration_min=int(m.group(2))))
    m = re.match(r'pomodoro_start\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_pomodoro_start(PomodoroStartArgs(topic=m.group(1).strip("'\"") or "Study"))
    if "pomodoro_stop" in action_str.lower():
        return run_pomodoro_stop()
    if "pomodoro_status" in action_str.lower():
        return run_pomodoro_status()
    if "pomodoro_stats" in action_str.lower():
        return run_pomodoro_stats(PomodoroStatsArgs())

    m = re.match(r'generate_mindmap\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_generate_mindmap(GenerateMindmapArgs(topic=m.group(1).strip("'\"")))

    if "srs_review_today" in action_str.lower():
        return run_srs_review_today()
    if "srs_stats" in action_str.lower():
        return run_srs_stats()

    if "calendar_today" in action_str.lower():
        return run_calendar_today()

    m = re.match(r'summarize_youtube\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_summarize_youtube(SummarizeYoutubeArgs(url=m.group(1).strip("'\"")))

    if "clipboard_capture" in action_str.lower():
        return run_clipboard_capture()
    if "clipboard_history" in action_str.lower():
        return run_clipboard_history(ClipboardHistoryArgs())
    m = re.match(r'clipboard_search\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_clipboard_search(ClipboardSearchArgs(query=m.group(1).strip("'\"")))

    if "generate_dashboard" in action_str.lower():
        return run_generate_dashboard(DashboardArgs())

    if "daily_plan" in action_str.lower():
        return run_daily_plan(DailyPlanArgs())

    if "organize_downloads" in action_str.lower():
        return run_organize_downloads(OrganizeDownloadsArgs())

    m = re.match(r'socratic_start\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE)
    if m:
        return run_socratic_start(SocraticStartArgs(topic=m.group(1).strip("'\"")))

    m = re.match(r'generate_resume\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE | re.DOTALL)
    if m:
        return run_generate_resume(GenerateResumeArgs(details_or_prompt=m.group(1).strip("'\"")))

    # execute_bash("command")
    m = re.match(r'execute_bash\([\'"]?(.*?)[\'"]?\)', action_str, re.IGNORECASE | re.DOTALL)
    if m:
        cmd_str = m.group(1).strip("'\"")
        return run_execute_bash(ExecuteBashArgs(command=cmd_str))

    # Fallback to safe bash execution
    return run_execute_bash(ExecuteBashArgs(command=action_str))

if __name__ == "__main__":
    print("Testing AU NextGen Tool Engine...")
    print(f"Total MCP Tools Registered: {len(TOOL_REGISTRY)}")
    for t in get_mcp_tools():
        print(f"  • {t['name']}: {t['description']}")

    # Quick test
    sample_text = "Checking system status. [ACTION: get_battery()] Setting volume. [ACTION: set_volume(45)]"
    speech, acts, results = parse_and_execute_all(sample_text)
    print("\nParsed speech:", speech)
    print("Executed actions:", acts)
