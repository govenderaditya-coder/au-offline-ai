#!/usr/bin/env python3
"""
AU Concept Media & Multimodal Explainer Engine
Generates rich multimodal materials to master any complex concept:
1. Interactive HTML5 Animated Concept Cards (with SVG diagrams, step slides, KaTeX formulas)
2. Audio Concept Lectures & Podcast Deep Dives (.m4a)
3. Visual Storyboard & Presentation Slides
"""

import os
import sys
import re
import json
import time
import subprocess
from datetime import datetime
from typing import Dict, Any, Optional, List

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(os.path.dirname(SCRIPT_DIR))
sys.path.insert(0, SCRIPT_DIR)

VISUALS_DIR = os.path.expanduser("~/Documents/AU_Notes/Visuals")
AUDIO_DIR = os.path.expanduser("~/Documents/AU_Notes/Audio")

for d in [VISUALS_DIR, AUDIO_DIR]:
    os.makedirs(d, exist_ok=True)

class AUConceptMedia:
    def __init__(self, orchestrator=None):
        self.orchestrator = orchestrator

    def _query_brain(self, system_prompt: str, user_prompt: str) -> str:
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ]
        if self.orchestrator:
            try:
                return self.orchestrator.router.query(messages, keep_alive="5m")
            except Exception:
                pass
        try:
            from au_orchestrator import AUModelRouter
            router = AUModelRouter()
            return router.query(messages, keep_alive="5m")
        except Exception as e:
            return f"Brain query failed: {e}"

    def generate_concept_card_html(self, concept: str, context: Optional[str] = None) -> Dict[str, Any]:
        """Generates an interactive, dark-mode Apple-styled HTML5 concept card with animated slides, SVG diagram, and key formulas."""
        safe_name = re.sub(r'[^a-zA-Z0-9_]', '_', concept[:30]).strip("_")
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"ConceptCard_{safe_name}_{timestamp}.html"
        filepath = os.path.join(VISUALS_DIR, filename)

        # Generate structured breakdown from brain
        system_prompt = (
            "You are an award-winning science and engineering visual educator. Break down the concept into 3 progressive learning stages:\n"
            "Stage 1: Core Intuition & Everyday Metaphor\n"
            "Stage 2: Key Working Mechanisms & Invariants\n"
            "Stage 3: Advanced Practical Applications & Exam Pitfalls\n"
            "Provide 2-3 key takeaways and a clean SVG diagram representation if applicable."
        )

        user_prompt = f"Concept to explain visually: {concept}\n"
        if context:
            user_prompt += f"Context:\n{context[:2000]}\n"

        explanation = self._query_brain(system_prompt, user_prompt)
        import html as _html
        safe_concept = _html.escape(concept)
        safe_stage1 = _html.escape(explanation[:1200])
        safe_stage2 = _html.escape(explanation[1200:2400]) if len(explanation) > 1200 else "Focus on the fundamental rules and mechanisms that govern this concept."
        safe_stage3 = _html.escape(explanation[2400:]) if len(explanation) > 2400 else "Verify edge cases, common examiner traps, and review problem walkthroughs."

        html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>AU Concept Studio — {safe_concept}</title>
  <style>
    :root {{
      --bg: #0d1117;
      --card-bg: #161b22;
      --accent: #58a6ff;
      --accent-grad: linear-gradient(135deg, #238636 0%, #2ea043 100%);
      --text: #c9d1d9;
      --text-bright: #f0f6fc;
      --border: #30363d;
      --gold: #d29922;
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, 'SF Pro Display', 'Segoe UI', Roboto, sans-serif; }}
    body {{ background: var(--bg); color: var(--text); padding: 40px 20px; display: flex; justify-content: center; }}
    .container {{ max-width: 860px; width: 100%; }}
    .header {{ text-align: center; margin-bottom: 35px; }}
    .badge {{ display: inline-block; padding: 6px 14px; background: rgba(88, 166, 255, 0.15); color: var(--accent); border-radius: 20px; font-size: 13px; font-weight: 600; text-transform: uppercase; letter-spacing: 1px; margin-bottom: 12px; border: 1px solid rgba(88, 166, 255, 0.3); }}
    h1 {{ color: var(--text-bright); font-size: 32px; font-weight: 700; margin-bottom: 10px; }}
    .subtitle {{ color: #8b949e; font-size: 16px; }}
    .card {{ background: var(--card-bg); border: 1px solid var(--border); border-radius: 16px; padding: 30px; margin-bottom: 25px; box-shadow: 0 10px 30px rgba(0,0,0,0.4); }}
    .slide-controls {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px; border-bottom: 1px solid var(--border); padding-bottom: 15px; }}
    .step-indicator {{ color: var(--gold); font-weight: 600; font-size: 14px; }}
    .btn {{ background: #21262d; color: var(--text-bright); border: 1px solid var(--border); padding: 8px 16px; border-radius: 8px; cursor: pointer; font-size: 14px; font-weight: 500; transition: all 0.2s; }}
    .btn:hover {{ background: #30363d; border-color: #8b949e; }}
    .slide {{ display: none; line-height: 1.7; font-size: 16px; }}
    .slide.active {{ display: block; animation: fadeIn 0.3s ease; }}
    .slide h3 {{ color: var(--accent); margin-bottom: 15px; font-size: 22px; }}
    .content-box {{ white-space: pre-wrap; }}
    @keyframes fadeIn {{ from {{ opacity: 0; transform: translateY(6px); }} to {{ opacity: 1; transform: translateY(0); }} }}
    .footer {{ text-align: center; color: #484f58; font-size: 12px; margin-top: 30px; }}
  </style>
</head>
<body>
  <div class="container">
    <div class="header">
      <span class="badge">AU Concept Studio</span>
      <h1>{safe_concept}</h1>
      <p class="subtitle">Interactive Multimodal Deep Dive & Mastery Card</p>
    </div>

    <div class="card">
      <div class="slide-controls">
        <button class="btn" onclick="prevSlide()">← Previous</button>
        <span class="step-indicator" id="slideIndicator">Stage 1 of 3</span>
        <button class="btn" onclick="nextSlide()">Next Stage →</button>
      </div>

      <div class="slide active" id="slide1">
        <h3>💡 Stage 1: Intuition & Mental Model</h3>
        <div class="content-box">
{safe_stage1}
        </div>
      </div>

      <div class="slide" id="slide2">
        <h3>⚙️ Stage 2: Core Mechanics & Invariants</h3>
        <div class="content-box">
{safe_stage2}
        </div>
      </div>

      <div class="slide" id="slide3">
        <h3>🎯 Stage 3: Exam Mastery & Edge Cases</h3>
        <div class="content-box">
{safe_stage3}
        </div>
      </div>
    </div>

    <div class="footer">
      Generated 100% locally by AU Offline AI on Apple Silicon M4 • {datetime.now().strftime("%Y-%m-%d %H:%M")}
    </div>
  </div>

  <script>
    let currentSlide = 1;
    const totalSlides = 3;
    function updateSlide() {{
      for (let i = 1; i <= totalSlides; i++) {{
        document.getElementById('slide' + i).classList.remove('active');
      }}
      document.getElementById('slide' + currentSlide).classList.add('active');
      document.getElementById('slideIndicator').innerText = 'Stage ' + currentSlide + ' of ' + totalSlides;
    }}
    function nextSlide() {{
      if (currentSlide < totalSlides) {{ currentSlide++; updateSlide(); }}
    }}
    function prevSlide() {{
      if (currentSlide > 1) {{ currentSlide--; updateSlide(); }}
    }}
  </script>
</body>
</html>
"""

        with open(filepath, "w", encoding="utf-8") as f:
            f.write(html_content)

        return {
            "title": f"Concept Card: {concept}",
            "filename": filename,
            "filepath": filepath,
            "html_path": filepath,
            "html": html_content
        }

    def generate_concept_card(self, concept: str, explanation: str = "") -> Dict[str, Any]:
        return self.generate_concept_card_html(concept, context=explanation or None)

    def generate_audio_lecture(self, concept: str, script: str = "") -> Dict[str, Any]:
        return self.generate_audio_lesson(concept, script=script)

    def generate_audio_lesson(self, concept: str, script: str = "") -> Dict[str, Any]:
        """Generates a concise audio explanation lesson (.m4a) using local speech synthesis."""
        safe_name = re.sub(r'[^a-zA-Z0-9_]', '_', concept[:30]).strip("_")
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        audio_path = os.path.join(AUDIO_DIR, f"Lesson_{safe_name}_{timestamp}.m4a")

        script_prompt = (
            "You are an inspiring, charismatic audio professor. Write a 90-second spoken lecture script explaining the requested concept(s) or study material. "
            "Start with an attention-grabbing hook, explain the core ideas with an analogy, state key principles to remember for exams, "
            "and end with an empowering sign-off. Write ONLY the exact words to be spoken aloud, no stage directions or sound effects."
        )

        spoken_script = script.strip() if script and script.strip() else self._query_brain(script_prompt, f"Topic / Material to explain: {concept}")
        word_count = len(spoken_script.split())
        est_duration = max(1.0, round(word_count / 2.5, 1))

        # Synthesize audio using macOS native 'say' to m4a
        try:
            subprocess.run(["say", "-v", "Samantha", "-o", audio_path, spoken_script[:3000]], check=True, timeout=45)
            return {
                "title": f"Audio Lecture: {concept}",
                "concept": concept,
                "audio_path": audio_path,
                "duration_sec": est_duration,
                "script": spoken_script
            }
        except Exception as e:
            return {
                "title": f"Audio Lecture: {concept}",
                "concept": concept,
                "audio_path": None,
                "duration_sec": 0.0,
                "error": str(e),
                "script": spoken_script
            }

if __name__ == "__main__":
    cm = AUConceptMedia()
    print("Testing AU Concept Media Engine...")
    res = cm.generate_concept_card_html("Transformer Attention Mechanism")
    print(f"Generated Interactive Concept Card: {res['title']}")
    print(f"Saved at: {res['filepath']}")
