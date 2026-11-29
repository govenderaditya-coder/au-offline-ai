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
