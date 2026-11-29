#!/usr/bin/env python3
"""
AU Unix Pipeline CLI Tool & Orchestrator Dispatcher
Allows AU to be used directly from the Terminal with Unix stdin/stdout piping,
routed through the central AUOrchestrator core task queue.

Examples:
  cat file.py | au "explain what this code does"
  git diff | au "generate a conventional git commit message"
  au "what is my battery level"
  au --code "fix syntax in au_voice_id.py"
  au --research "summarize my offline ai architecture"
  au --status
  au --queue
  au --purge
"""

import os
import sys
import json
import argparse
import subprocess

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)

from au_orchestrator import AUOrchestrator, AUTask, TaskStatus, MemoryCost, TaskPriority
import au_tools

def main():
    parser = argparse.ArgumentParser(
        description="AU Terminal CLI — Private AI & macOS Automation Agent (Orchestrated)",
        epilog="Examples:\n  cat file.py | au 'explain this'\n  git diff | au 'generate commit message'\n  au --code 'fix file.py'\n  au --status"
    )
    parser.add_argument("prompt", nargs="*", help="Instruction or query for AU")
    parser.add_argument("--code", action="store_true", help="Dispatch task to Code Architect layer")
    parser.add_argument("--research", action="store_true", help="Dispatch task to Document Search / Research layer")
    parser.add_argument("--commit", action="store_true", help="Automatically commit modified files to git upon completion")
    parser.add_argument("--voice", action="store_true", help="Speak the response out loud using au-speak")
    parser.add_argument("--status", action="store_true", help="Show M4 Unified RAM telemetry & task queue status")
    parser.add_argument("--queue", action="store_true", help="List recent tasks in the orchestrator queue")
    parser.add_argument("--purge", action="store_true", help="Unload idle models from VRAM and free Unified Memory")
    parser.add_argument("--screen", action="store_true", help="Capture screen and analyze with Apple Vision OCR")
    parser.add_argument("--plan", action="store_true", help="Generate an autonomous execution plan for a goal")
    parser.add_argument("--learn", action="store_true", help="Teach AU a persistent rule or list learned rules")
    parser.add_argument("--briefing", action="store_true", help="Generate the morning executive briefing")
    parser.add_argument("--recap", action="store_true", help="Generate the daily evening productivity recap")
    parser.add_argument("--model", type=str, default=None, help="Override local model name or specify cloud model (e.g. anthropic/claude-3.7-sonnet)")

    # v6.0 Superpower Options
    parser.add_argument("--projects", action="store_true", help="List all NotebookLM-style projects")
    parser.add_argument("--project", type=str, default=None, help="Project name or ID to ground queries in")
    parser.add_argument("--add-source", type=str, default=None, help="Ingest a file or URL into the specified project")
    parser.add_argument("--list-sources", action="store_true", help="List all sources inside the specified project")
    parser.add_argument("--study-guide", action="store_true", help="Generate an exam study guide for the topic")
    parser.add_argument("--quiz", action="store_true", help="Generate a practice exam / quiz for the topic")
    parser.add_argument("--flashcards", action="store_true", help="Generate Anki-compatible flashcards for the topic")
    parser.add_argument("--feynman", action="store_true", help="Explain a concept across 3 Feynman tiers (5yo, high school, expert)")
    parser.add_argument("--concept", action="store_true", help="Generate an interactive animated HTML5 concept card")
    parser.add_argument("--audio-lesson", action="store_true", help="Generate an audio explainer lecture (.m4a)")
    parser.add_argument("--set-key", type=str, default=None, help="Save OpenRouter API key for cloud frontier models")
    parser.add_argument("--models", action="store_true", help="List available local and cloud models")
    parser.add_argument("--cursor", action="store_true", help="Show current cursor position and screen resolution")
    parser.add_argument("--click", nargs=2, type=int, metavar=("X", "Y"), help="Click at screen coordinates X Y")
    parser.add_argument("--type", dest="type_text", type=str, default=None, help="Type text directly via CoreGraphics")

    # v7.0 Tier 1-3 Options
    parser.add_argument("--run-code", type=str, default=None, help="Execute Python code in sandboxed interpreter")
    parser.add_argument("--plot", type=str, default=None, help="Generate a PNG plot chart from Python code")
    parser.add_argument("--analyze", type=str, default=None, metavar="CSV_PATH", help="Analyze CSV dataset and compute statistics")
    parser.add_argument("--math", type=str, default=None, help="Safely evaluate mathematical expression")
    parser.add_argument("--semantic-search", type=str, default=None, help="Local vector semantic search query")
    parser.add_argument("--embed", type=str, default=None, metavar="FILE", help="Embed file locally into semantic DB")
    parser.add_argument("--ocr", type=str, default=None, metavar="IMAGE", help="Run Apple Vision OCR on image or handwritten notes")
    parser.add_argument("--ocr-to-project", type=str, default=None, metavar="IMAGE", help="OCR image and ingest into --project")
    parser.add_argument("--pomodoro", nargs="?", const="__USE_PROMPT__", default=None, help="Start Pomodoro study timer for topic")
    parser.add_argument("--duration", type=int, default=25, help="Pomodoro or study duration in minutes (default 25)")
    parser.add_argument("--pomodoro-stop", action="store_true", help="Stop active Pomodoro timer")
    parser.add_argument("--pomodoro-stats", action="store_true", help="Show Pomodoro study statistics")
    parser.add_argument("--visualize", type=str, default=None, metavar="CHART_TYPE", help="Create HTML5/SVG chart (bar, line, pie, scatter, histogram)")
    parser.add_argument("--data", type=str, default=None, help="JSON data payload for --visualize")
    parser.add_argument("--mindmap", nargs="?", const="__USE_PROMPT__", default=None, help="Generate interactive HTML5 mind map for topic")
    parser.add_argument("--review-today", action="store_true", help="List SRS flashcards due for review today")
    parser.add_argument("--srs-stats", action="store_true", help="Show SM-2 Spaced Repetition statistics")
    parser.add_argument("--srs-add", nargs=2, metavar=("FRONT", "BACK"), default=None, help="Add flashcard to SRS deck")
    parser.add_argument("--srs-grade", nargs=2, metavar=("CARD_ID", "QUALITY"), default=None, help="Grade SRS card (quality 0-5)")
    parser.add_argument("--record", type=int, default=None, metavar="SECONDS", help="Record macOS screen for N seconds")
    parser.add_argument("--calendar", action="store_true", help="Show today's macOS Calendar events")
    parser.add_argument("--schedule-study", nargs=2, metavar=("TOPIC", "DATETIME"), default=None, help="Schedule study block in Calendar ('YYYY-MM-DD HH:MM')")
    parser.add_argument("--summarize-yt", type=str, default=None, metavar="URL", help="Summarize YouTube video or lecture")
    parser.add_argument("--clipboard-history", action="store_true", help="Show saved clipboard history")
    parser.add_argument("--clipboard-search", type=str, default=None, help="Search clipboard history")
    parser.add_argument("--clipboard-capture", action="store_true", help="Capture current clipboard into history")
    parser.add_argument("--exam", nargs="?", const="__USE_PROMPT__", default=None, help="Start timed mock exam simulator for topic")
    parser.add_argument("--questions", type=int, default=10, help="Number of mock exam questions")
    parser.add_argument("--time", type=int, default=30, help="Exam time limit in minutes")
    parser.add_argument("--dashboard", action="store_true", help="Generate interactive HTML5 Study Progress Dashboard")
    parser.add_argument("--no-open", action="store_true", help="Do not open generated HTML automatically in browser")
    parser.add_argument("--daily-plan", action="store_true", help="Generate optimal daily study schedule")
    parser.add_argument("--organize-downloads", action="store_true", help="Auto-organize ~/Downloads into categorized folders")
    parser.add_argument("--socratic", nargs="?", const="__USE_PROMPT__", default=None, help="Start interactive Socratic tutor dialogue for topic")
    parser.add_argument("--bilingual-flashcards", nargs="?", const="__USE_PROMPT__", default=None, help="Generate bilingual flashcards for topic")
    parser.add_argument("--lang", type=str, default="Spanish", help="Target language for bilingual flashcards")
    parser.add_argument("--resume", nargs="?", const="__USE_PROMPT__", default=None, help="Generate Markdown + HTML Resume/CV")
    parser.add_argument("--study-file", nargs="+", default=None, metavar="FILE", help="Upload/analyze file(s), auto-extract all topics & generate materials")
    parser.add_argument("--study-mode", type=str, default="all_pack", help="Study mode for --study-file (topics, study_guide, quiz, exam, flashcards, mindmap, concept_card, audio_lesson, feynman, all_pack)")

    args = parser.parse_args()
    orchestrator = AUOrchestrator()

    # Management commands
    if args.status:
        status = orchestrator.get_status_overview()
        mem = status["memory"]
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print(f"🧠 AU Central Orchestrator (Apple Silicon M4)")
        print(f"📊 Memory Status: [{mem['state']}] Used: {mem['used_gb']} GB / Available: {mem['available_gb']} GB (Total: {mem['total_gb']} GB)")
        print(f"⚡ VRAM Resident Models: {status['running_models'] or 'None (Lazy Unloaded)'}")
        print(f"📋 Task Queue: {status['active_tasks_count']} running, {status['queued_tasks_count']} queued, {status['paused_tasks_count']} paused")
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        return

    if args.queue:
        tasks = orchestrator.queue.list_tasks(limit=15)
        print(f"📋 Recent Orchestrator Tasks ({len(tasks)}):")
        for t in tasks:
            print(f" • [{t.status.upper():9}] [{t.layer:15}] ({t.memory_cost:6}) {t.id} -> {t.prompt[:50]}")
        return

    if args.purge:
        orchestrator.router.unload_idle_models()
        orchestrator.governor.purge_memory()
        print("🧹 Memory purged: idle models unloaded from Unified RAM.")
        return

    if args.briefing:
        from au_scheduler import AUBriefingEngine
        b = AUBriefingEngine(orchestrator=orchestrator)
        briefing_text = b.generate_morning_briefing()
        print(briefing_text)
        if args.voice:
            au_tools.run_speak_text(au_tools.SpeakTextArgs(text=briefing_text))
        return

    if args.recap:
        from au_scheduler import AUBriefingEngine
        b = AUBriefingEngine(orchestrator=orchestrator)
        recap_text = b.generate_evening_recap()
        print(recap_text)
        if args.voice:
            au_tools.run_speak_text(au_tools.SpeakTextArgs(text=recap_text))
        return

    if args.learn:
        from au_learning import AULearningEngine
        learning = AULearningEngine()
        user_query = " ".join(args.prompt).strip()
        if user_query:
            learning.add_rule(user_query, category="user_preference", source="cli")
            print(f"🧠 Learned new rule: \"{user_query}\"")
        else:
            print("📋 Active Learned Rules:")
            for r in learning.list_rules():
                print(f" • [{r['category']}] {r['rule']}")
        return

    if args.plan:
        from au_planner import AUPlanner
        planner = AUPlanner(orchestrator=orchestrator)
        goal = " ".join(args.prompt).strip() or "Project execution and maintenance plan"
        print(f"🎯 Creating autonomous plan for: '{goal}'...", file=sys.stderr)
        res = planner.create_plan(goal)
        print(f"✨ Plan created: {res['title']}")
        print(f"📁 Saved to: {res['plan_path']}\n")
        print(res["markdown"])
        return

    # OpenRouter API Key configuration
    if args.set_key:
        from au_multimodel import AUMultiModelEngine
        mm = AUMultiModelEngine()
        mm.set_api_key(args.set_key)
        print(f"🔑 OpenRouter API key saved successfully in ~/.offline-ai/api_config.json")
        return

    # List available local & cloud models
    if args.models:
        from au_multimodel import AUMultiModelEngine
        mm = AUMultiModelEngine()
        overview = mm.get_models_overview()
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        print("🤖 AU Multi-Model Architecture Overview")
        print(f"🔑 OpenRouter API Key Configured: {'Yes' if overview['has_openrouter_key'] else 'No (Local-only mode)'}")
        print("\n☁️ Frontier Cloud Models Available:")
        for m in overview["cloud_models"]:
            print(f" • {m['name']:40} [{m['id']}]")
        print("\n🖥️ Local Apple Silicon Models:")
        for m in overview["local_models"]:
            print(f" • {m['name']:40} [{m['id']}]")
        print("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        return

    # Computer GUI Automation CLI flags
    if args.cursor:
        res = au_tools.run_computer_get_cursor()
        print(f"🖱️ {res.message}")
        return

    if args.click:
        res = au_tools.run_computer_click(au_tools.ComputerClickArgs(x=args.click[0], y=args.click[1]))
        print(f"🖱️ {res.message}")
        return

    if args.type_text:
        res = au_tools.run_computer_type(au_tools.ComputerTypeArgs(text=args.type_text))
        print(f"⌨️ {res.message}")
        return

    # NotebookLM-Style Projects CLI flags
    if args.projects:
        from au_projects import AUProjectHub
        hub = AUProjectHub()
        projs = hub.list_projects()
        print(f"📁 AU Projects Hub ({len(projs)} active projects):")
        for p in projs:
            print(f" • [{p['id']}] {p['name']} ({p.get('sources_count', 0)} sources, {p.get('total_words', 0)} words) - {p['description']}")
        return

    if args.list_sources:
        if not args.project:
            print("❌ Please specify --project <id_or_name> to list sources.", file=sys.stderr)
            return
        res = au_tools.run_project_list_sources(au_tools.ProjectListSourcesArgs(project_id=args.project))
        print(res.message)
        return

    if args.add_source:
        if not args.project:
            print("❌ Please specify --project <id_or_name> to add source to.", file=sys.stderr)
            return
        src_path = args.add_source
        src_type = "url" if src_path.startswith("http") else "file"
        res = au_tools.run_project_add_source(au_tools.ProjectAddSourceArgs(
            project_id=args.project,
            source_type=src_type,
            source_path_or_url=src_path
        ))
        print(res.message)
        return

    # Exam Tutor & Explainer CLI flags
    user_topic = " ".join(args.prompt).strip()

    if args.study_guide:
        if not user_topic:
            print("❌ Please provide a topic for the study guide: au --study-guide 'Quantum Mechanics'", file=sys.stderr)
            return
        print(f"📚 Generating comprehensive exam study guide for '{user_topic}'...", file=sys.stderr)
        res = au_tools.run_tutor_study_guide(au_tools.TutorStudyGuideArgs(topic=user_topic))
        print(res.message)
        return

    if args.quiz:
        if not user_topic:
            print("❌ Please provide a topic for the quiz: au --quiz 'Linear Algebra'", file=sys.stderr)
            return
        print(f"📝 Generating practice exam with full answer key for '{user_topic}'...", file=sys.stderr)
        res = au_tools.run_tutor_quiz(au_tools.TutorQuizArgs(topic=user_topic))
        print(res.message)
        return

    if args.flashcards:
        if not user_topic:
            print("❌ Please provide a topic for flashcards: au --flashcards 'Operating Systems'", file=sys.stderr)
            return
        print(f"🗂️ Generating Anki flashcards for '{user_topic}'...", file=sys.stderr)
        res = au_tools.run_tutor_flashcards(au_tools.TutorFlashcardsArgs(topic=user_topic))
        print(res.message)
        return

    if args.feynman:
        if not user_topic:
            print("❌ Please provide a concept: au --feynman 'Backpropagation'", file=sys.stderr)
            return
        res = au_tools.run_tutor_feynman(au_tools.TutorFeynmanArgs(concept=user_topic))
        print(res.message)
        return

    if args.concept:
        if not user_topic:
            print("❌ Please provide a concept: au --concept 'Transformer Self-Attention'", file=sys.stderr)
            return
        print(f"🎨 Generating animated HTML5 concept card for '{user_topic}'...", file=sys.stderr)
        res = au_tools.run_generate_concept_card(au_tools.GenerateConceptCardArgs(concept_name=user_topic))
        print(res.message)
        return

    if args.audio_lesson:
        if not user_topic:
            print("❌ Please provide a topic: au --audio-lesson 'Special Relativity'", file=sys.stderr)
            return
        print(f"🎙️ Generating audio explainer lecture for '{user_topic}'...", file=sys.stderr)
        res = au_tools.run_generate_audio_lesson(au_tools.GenerateAudioLessonArgs(topic=user_topic))
        print(res.message)
        return

    # ==========================================================================
    # v7.0 Tier 1-3 Dispatchers
    # ==========================================================================

    if args.run_code:
        res = au_tools.run_code_execute(au_tools.CodeExecuteArgs(code=args.run_code))
        print(res.message)
        return

    if args.plot:
        res = au_tools.run_code_plot(au_tools.CodePlotArgs(code=args.plot, title=user_topic))
        print(res.message)
        return

    if args.analyze:
        res = au_tools.run_code_analyze_csv(au_tools.CodeAnalyzeCsvArgs(path=args.analyze, query=user_topic))
        print(res.message)
        return

    if args.math:
        res = au_tools.run_code_math_eval(au_tools.CodeMathEvalArgs(expression=args.math))
        print(res.message)
        return

    if args.semantic_search:
        res = au_tools.run_semantic_search(au_tools.SemanticSearchArgs(query=args.semantic_search, project_id=args.project or ""))
        print(res.message)
        return

    if args.embed:
        res = au_tools.run_embed_document(au_tools.EmbedDocumentArgs(path=args.embed, project_id=args.project or ""))
        print(res.message)
        return

    if args.ocr:
        res = au_tools.run_ocr_image(au_tools.OcrImageArgs(path=args.ocr))
        print(res.message)
        return

    if args.ocr_to_project:
        proj = args.project or "General"
        res = au_tools.run_ocr_to_project(au_tools.OcrToProjectArgs(image_path=args.ocr_to_project, project_id=proj))
        print(res.message)
        return

    if args.pomodoro is not None:
        topic = (user_topic if args.pomodoro == "__USE_PROMPT__" else args.pomodoro) or "Study"
        res = au_tools.run_pomodoro_start(au_tools.PomodoroStartArgs(topic=topic, duration_min=args.duration))
        print(f"🍅 {res.message}")
        return

    if args.pomodoro_stop:
        res = au_tools.run_pomodoro_stop()
        print(f"🍅 {res.message}")
        return

    if args.pomodoro_stats:
        res = au_tools.run_pomodoro_stats(au_tools.PomodoroStatsArgs())
        print(f"📊 {res.message}")
        return

    if args.visualize:
        data_str = args.data or '{"labels":["Q1","Q2","Q3"],"values":[72,85,91]}'
        title = user_topic or f"AU {args.visualize.title()} Chart"
        res = au_tools.run_visualize_data(au_tools.VisualizeDataArgs(data_json=data_str, chart_type=args.visualize, title=title))
        print(res.message)
        return

    if args.mindmap is not None:
        topic = (user_topic if args.mindmap == "__USE_PROMPT__" else args.mindmap)
        if not topic:
            print("❌ Please provide a topic: au --mindmap 'Operating Systems'", file=sys.stderr)
            return
        res = au_tools.run_generate_mindmap(au_tools.GenerateMindmapArgs(topic=topic))
        print(res.message)
        return

    if args.srs_add:
        res = au_tools.run_srs_add_card(au_tools.SrsAddCardArgs(front=args.srs_add[0], back=args.srs_add[1], topic=user_topic or "General"))
        print(res.message)
        return

    if args.srs_grade:
        res = au_tools.run_srs_grade_card(au_tools.SrsGradeCardArgs(card_id=args.srs_grade[0], quality=int(args.srs_grade[1])))
        print(res.message)
        return

    if args.review_today:
        res = au_tools.run_srs_review_today()
        print(res.message)
        return

    if args.srs_stats:
        res = au_tools.run_srs_stats()
        print(res.message)
        return

    if args.record is not None:
        res = au_tools.run_screen_record_start(au_tools.ScreenRecordStartArgs(duration=args.record))
        print(res.message)
        return

    if args.calendar:
        res = au_tools.run_calendar_today()
        print(res.message)
        return

    if args.schedule_study:
        topic, dt_str = args.schedule_study
        parts = dt_str.strip().split()
        date_part = parts[0]
        time_part = parts[1] if len(parts) > 1 else "09:00"
        res = au_tools.run_calendar_schedule_study(au_tools.CalendarScheduleStudyArgs(
            topic=topic, date=date_part, start_time=time_part, duration_min=args.duration if args.duration != 25 else 60
        ))
        print(res.message)
        return

    if args.summarize_yt:
        res = au_tools.run_summarize_youtube(au_tools.SummarizeYoutubeArgs(url=args.summarize_yt))
        print(res.message)
        return

    if args.clipboard_capture:
        res = au_tools.run_clipboard_capture()
        print(res.message)
        return

    if args.clipboard_history:
        res = au_tools.run_clipboard_history(au_tools.ClipboardHistoryArgs())
        print(res.message)
        return

    if args.clipboard_search:
        res = au_tools.run_clipboard_search(au_tools.ClipboardSearchArgs(query=args.clipboard_search))
        print(res.message)
        return

    if args.exam is not None:
        topic = (user_topic if args.exam == "__USE_PROMPT__" else args.exam)
        if not topic:
            print("❌ Please provide a topic: au --exam 'Data Structures' --questions 10 --time 30", file=sys.stderr)
            return
        res = au_tools.run_exam_start(au_tools.ExamStartArgs(topic=topic, num_questions=args.questions, time_limit_min=args.time))
        print(res.message)
        if sys.stdin.isatty() and res.data and res.data.get("questions"):
            answers = {}
            print("\n📝 Interactive Mock Exam — enter answers (e.g. A/B/C/D or short text), Ctrl+C to abort:")
            for q in res.data["questions"]:
                try:
                    ans = input(f"Answer Q{q['num']}: ").strip()
                    answers[str(q["num"])] = ans
                except (EOFError, KeyboardInterrupt):
                    break
            if answers:
                grade_res = au_tools.run_exam_submit(au_tools.ExamSubmitArgs(exam_id=res.data["exam_id"], answers_json=json.dumps(answers)))
                print("\n" + grade_res.message)
        return

    if args.dashboard:
        res = au_tools.run_generate_dashboard(au_tools.DashboardArgs(auto_open=not args.no_open))
        print(res.message)
        return

    if args.daily_plan:
        res = au_tools.run_daily_plan(au_tools.DailyPlanArgs())
        print(res.message)
        return

    if args.organize_downloads:
        res = au_tools.run_organize_downloads(au_tools.OrganizeDownloadsArgs())
        print(res.message)
        return

    if args.socratic is not None:
        topic = (user_topic if args.socratic == "__USE_PROMPT__" else args.socratic)
        if not topic:
            print("❌ Please provide a topic: au --socratic 'Thermodynamics'", file=sys.stderr)
            return
        res = au_tools.run_socratic_start(au_tools.SocraticStartArgs(topic=topic))
        print(res.message)
        if sys.stdin.isatty() and res.data and res.data.get("session_id"):
            sid = res.data["session_id"]
            while True:
                try:
                    reply = input("\nYour answer (or 'quit' to finish): ").strip()
                except (EOFError, KeyboardInterrupt):
                    break
                if not reply or reply.lower() in ("quit", "exit", "q"):
                    from au_socratic import AUSocraticTutor
                    summary = AUSocraticTutor().end_session(sid)
                    print(f"\n🏁 Session Summary: {summary.get('correct', 0)}/{summary.get('total_turns', 0)} ({summary.get('score_pct', 0):.1f}%)")
                    break
                ans_res = au_tools.run_socratic_answer(au_tools.SocraticAnswerArgs(session_id=sid, response=reply))
                print("\n" + ans_res.message)
        return

    if args.bilingual_flashcards is not None:
        topic = (user_topic if args.bilingual_flashcards == "__USE_PROMPT__" else args.bilingual_flashcards)
        if not topic:
            print("❌ Please provide a topic: au --bilingual-flashcards 'Greetings' --lang 'Spanish'", file=sys.stderr)
            return
        res = au_tools.run_tutor_bilingual_flashcards(au_tools.BilingualFlashcardsArgs(topic=topic, target_lang=args.lang))
        print(res.message)
        return

    if args.resume is not None:
        profile = (user_topic if args.resume == "__USE_PROMPT__" else args.resume)
        if not profile:
            print("❌ Please provide details or prompt: au --resume 'Software Engineer with 2 years experience'", file=sys.stderr)
            return
        res = au_tools.run_generate_resume(au_tools.GenerateResumeArgs(details_or_prompt=profile))
        print(res.message)
        return

    if args.study_file:
        if args.study_mode == "topics":
            res = au_tools.run_study_analyze_file(au_tools.StudyAnalyzeFileArgs(file_paths=args.study_file, project_id=args.project or ""))
        else:
            res = au_tools.run_study_generate_from_file(au_tools.StudyGenerateFromFileArgs(
                file_paths=args.study_file, mode=args.study_mode, query=user_topic
            ))
        print(res.message)
        return

    # Read piped stdin if present
    stdin_content = ""
    if not sys.stdin.isatty():
        try:
            stdin_content = sys.stdin.read().strip()
        except Exception:
            pass

    user_query = " ".join(args.prompt).strip()

    if not user_query and not stdin_content and not args.screen:
        parser.print_help()
        sys.exit(0)

    # Screen vision query
    if args.screen:
        from au_vision import AUScreenVision
        vision = AUScreenVision()
        query = user_query or "Explain what is on the screen and highlight any errors or key details"
        print("📷 Capturing screen and running Apple Vision OCR...", file=sys.stderr)
        screen_txt = vision.read_screen_text()
        full_prompt = f"The user captured their screen. Here is the text visible on their screen via Apple Vision OCR:\n```text\n{screen_txt[:3000]}\n```\n\nQuestion: {query}"
    else:
        # Combine stdin and prompt
        full_prompt = user_query
        if stdin_content:
            if full_prompt:
                full_prompt = f"{full_prompt}\n\n[INPUT DATA]:\n{stdin_content}"
            else:
                full_prompt = f"Analyze and respond to this input:\n\n{stdin_content}"

    # Determine domain layer & memory cost
    if args.research:
        layer = "document_search"
        memory_cost = MemoryCost.MEDIUM
    elif args.code:
        layer = "coding"
        memory_cost = MemoryCost.MEDIUM
    else:
        # Default chat / system layer
        layer = "chat"
        memory_cost = MemoryCost.LOW

    # Create & submit task through Orchestrator Queue
    task = AUTask(
        layer=layer,
        prompt=full_prompt,
        payload={
            "stdin": stdin_content,
            "commit": args.commit,
            "model": args.model,
            "project_id": args.project
        },
        priority=TaskPriority.URGENT,
        memory_cost=memory_cost
    )
    orchestrator.queue.submit(task)

    # Dispatch through Core Hub
    completed_task = orchestrator.dispatch(task)

    if completed_task.status == TaskStatus.PAUSED:
        print(f"⏸️ [TASK PAUSED]: {completed_task.error}")
        return

    if completed_task.status == TaskStatus.FAILED:
        print(f"❌ [TASK ERROR]: {completed_task.error}", file=sys.stderr)
        return

    result_data = completed_task.result or {}
    final_output = result_data.get("text", "")

    # Print any actions executed by coding / system handlers
    if "actions" in result_data:
        for act in result_data["actions"]:
            print(f"⚡ [AU ACTION]: {act}", file=sys.stderr)

    if final_output:
        print(final_output)

    # Auto-commit if requested and not handled inside layer
    if args.commit and layer != "coding":
        commit_res = au_tools.run_git_auto_commit(au_tools.GitAutoCommitArgs(message=user_query or "task completed"))
        print(f"\n📦 {commit_res.message}")

    # Voice output if requested
    if args.voice and final_output:
        speak_tool = os.path.join(SCRIPT_DIR, "..", "..", "tools", "au-speak")
        if os.path.exists(speak_tool):
            subprocess.run([speak_tool, final_output])

if __name__ == "__main__":
    main()
