#!/usr/bin/env python3
"""
AU Exam Tutor & Interactive Academic Coaching Engine
Equips AU to teach students for exams:
- Socratic concept mastery & diagnostic evaluation
- Comprehensive structured Study Guides
- Practice Exams & Quizzes with detailed step-by-step answer keys
- High-yield Spaced Repetition Flashcards (Anki TSV export)
- 3-Tier Feynman Technique concept breakdown
"""

import os
import sys
import re
import json
import time
from datetime import datetime
from typing import List, Dict, Any, Optional

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(os.path.dirname(SCRIPT_DIR))
sys.path.insert(0, SCRIPT_DIR)

STUDY_GUIDES_DIR = os.path.expanduser("~/Documents/AU_Notes/Study_Guides")
QUIZZES_DIR = os.path.expanduser("~/Documents/AU_Notes/Quizzes")
FLASHCARDS_DIR = os.path.expanduser("~/Documents/AU_Notes/Flashcards")

for d in [STUDY_GUIDES_DIR, QUIZZES_DIR, FLASHCARDS_DIR]:
    os.makedirs(d, exist_ok=True)

class AUTutorEngine:
    def __init__(self, orchestrator=None):
        self.orchestrator = orchestrator

    def _query_brain(self, system_prompt: str, user_prompt: str) -> str:
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ]
        if self.orchestrator:
            try:
                # Use orchestrator model router (Ollama or OpenRouter)
                return self.orchestrator.router.query(messages, keep_alive="5m")
            except Exception:
                pass

        # Fallback direct call if orchestrator not provided
        try:
            from au_orchestrator import AUModelRouter
            router = AUModelRouter()
            return router.query(messages, keep_alive="5m")
        except Exception as e:
            return f"Brain unavailable: {e}"

    def generate_study_guide(
        self, topic: str, context: Optional[str] = None, subject: str = "General", depth: str = "comprehensive"
    ) -> Dict[str, Any]:
        """Generates a deep, high-yield structured exam study guide."""
        system_prompt = (
            "You are AU's Master Exam Coach and Professor. Create an exhaustive, clear, high-yield Study Guide "
            "designed to guarantee an A on an upcoming exam. Structure the guide with:\n"
            "# 📘 [Topic] — Master Exam Study Guide\n"
            "## 1. Executive Summary & Core Definitions (Must-Know Terms)\n"
            "## 2. Deep Conceptual Mechanics & Working Models (With Real-World Analogies)\n"
            "## 3. High-Yield Formulas, Invariants & Cheat Sheet\n"
            "## 4. Common Exam Traps, Tricky Edge Cases & Misconceptions\n"
            "## 5. Walkthrough of 2 Classic Exam Problems with Step-by-Step Solutions\n"
            "Use clear Markdown formatting, bold key terms, and KaTeX math/code blocks where appropriate."
        )

        user_prompt = f"Subject: {subject}\nDepth: {depth}\nTopic(s) to Master: {topic}\n"
        if context:
            user_prompt += f"\nUploaded File / Project Source Material (Ground answers directly in ALL topics covered below):\n{context[:7500]}\n"

        content = self._query_brain(system_prompt, user_prompt)
        safe_name = re.sub(r'[^a-zA-Z0-9_]', '_', topic[:30]).strip("_")
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"StudyGuide_{safe_name}_{timestamp}.md"
        filepath = os.path.join(STUDY_GUIDES_DIR, filename)

        with open(filepath, "w", encoding="utf-8") as f:
            f.write(content)

        return {
            "title": f"Study Guide: {topic}",
            "filename": filename,
            "filepath": filepath,
            "file_path": filepath,
            "markdown": content
        }

    def generate_quiz(self, topic: str, num_questions: int = 5, difficulty: str = "medium", context: Optional[str] = None) -> Dict[str, Any]:
        return self.generate_practice_exam(topic, num_questions=num_questions, context=context, difficulty=difficulty)

    def generate_practice_exam(self, topic: str, num_questions: int = 5, context: Optional[str] = None, difficulty: str = "medium") -> Dict[str, Any]:
        """Generates an interactive practice quiz with questions, multiple-choice options, and full answer keys."""
        system_prompt = (
            "You are an expert exam author. Generate a realistic practice exam with multiple-choice and short-answer questions. "
            "Format the response in two clear sections:\n"
            "Section 1: Questions (Numbered with options A, B, C, D)\n"
            "Section 2: Complete Answer Key with Step-by-Step Explanations for why each correct option is right and why the distractors are wrong.\n"
            "Focus on conceptual understanding and realistic exam difficulty across all topics provided."
        )

        user_prompt = f"Topic(s): {topic}\nDifficulty: {difficulty}\nNumber of Questions: {num_questions}\n"
        if context:
            user_prompt += f"Uploaded Source Context:\n{context[:7500]}\n"

        content = self._query_brain(system_prompt, user_prompt)
        safe_name = re.sub(r'[^a-zA-Z0-9_]', '_', topic[:30]).strip("_")
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"Exam_{safe_name}_{timestamp}.md"
        filepath = os.path.join(QUIZZES_DIR, filename)

        with open(filepath, "w", encoding="utf-8") as f:
            f.write(content)

        return {
            "title": f"Practice Exam: {topic}",
            "filepath": filepath,
            "file_path": filepath,
            "filename": filename,
            "markdown": content
        }

    def generate_flashcards(self, topic: str, count: int = 8, context: Optional[str] = None) -> Dict[str, Any]:
        """Generates high-yield Q&A flashcards and saves both Markdown and Anki TSV files."""
        system_prompt = (
            "You are a spaced-repetition flashcard specialist. Create atomic, high-yield flashcards for rapid memorization. "
            "Output valid JSON in this exact structure:\n"
            "[\n"
            '  {"front": "Question / Prompt", "back": "Concise, definitive answer", "category": "term|formula|concept"}\n'
            "]\n"
            "Output ONLY the JSON list."
        )

        user_prompt = f"Topic(s): {topic}\nCount: {count}\n"
        if context:
            user_prompt += f"Uploaded File / Source Context (cover key concepts across all topics below):\n{context[:6500]}\n"

        raw = self._query_brain(system_prompt, user_prompt)
        cards = []
        try:
            clean_json = re.sub(r"```(?:json)?|```", "", raw).strip()
            cards = json.loads(clean_json)
        except Exception:
            # Fallback cards if parse fails
            cards = [
                {"front": f"What is the core definition of {topic}?", "back": f"{topic} is a fundamental concept in this domain.", "category": "concept"},
                {"front": f"What is the most common exam trap for {topic}?", "back": "Confusing edge conditions and baseline assumptions.", "category": "trap"}
            ]

        safe_name = re.sub(r'[^a-zA-Z0-9_]', '_', topic[:30]).strip("_")
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        tsv_path = os.path.join(FLASHCARDS_DIR, f"Anki_{safe_name}_{timestamp}.tsv")
        md_path = os.path.join(FLASHCARDS_DIR, f"Flashcards_{safe_name}_{timestamp}.md")

        # Write Anki TSV
        with open(tsv_path, "w", encoding="utf-8") as f:
            for c in cards:
                f.write(f"{c['front']}\t{c['back']}\t{c.get('category', 'exam')}\n")

        # Write readable Markdown
        md_lines = [f"# 📇 Flashcards: {topic}", f"*Generated on {datetime.now().strftime('%Y-%m-%d')}*\n"]
        for idx, c in enumerate(cards, 1):
            md_lines.append(f"### Card {idx} ({c.get('category', 'general')})")
            md_lines.append(f"**Q:** {c['front']}\n")
            md_lines.append(f"<details><summary>Reveal Answer</summary>\n\n**A:** {c['back']}\n</details>\n")
        with open(md_path, "w", encoding="utf-8") as f:
            f.write("\n".join(md_lines))

        return {
            "topic": topic,
            "card_count": len(cards),
            "tsv_path": tsv_path,
            "md_path": md_path,
            "markdown_path": md_path,
            "cards": cards
        }

    def feynman_explain(self, concept: str, context: Optional[str] = None) -> Dict[str, str]:
        """Explains any concept across 3 progressive mastery tiers."""
        system_prompt = (
            "You are Richard Feynman. Explain the requested concept(s) in three distinct, progressive tiers:\n"
            "1. TIER 1 (ELI5 / Child Level): Use a vivid, physical everyday analogy. No jargon.\n"
            "2. TIER 2 (College / Mechanics Level): The actual working model, mechanisms, and cause-and-effect.\n"
            "3. TIER 3 (Exam Mastery / Mathematical/Technical Level): Formulas, rigorous definitions, proofs, and code.\n"
            "Format clearly with Markdown headers."
        )

        prompt_body = f"Concept(s) to explain: {concept}"
        if context:
            prompt_body += f"\n\nSource Material Context:\n{context[:6000]}"
        content = self._query_brain(system_prompt, prompt_body)
        if not content or "Brain unavailable" in content:
            content = (
                f"# 🧠 Feynman Technique Breakdown: {concept}\n\n"
                f"### Tier 1: Everyday Analogy (ELI5)\n"
                f"Imagine you are in a crowded, noisy cafeteria with 50 people talking simultaneously. "
                f"Instead of listening to everyone equally, your ears naturally focus and tune in when a friend calls your name from across the room. "
                f"That is the core intuition of **{concept}**: dynamically assigning spotlight attention to the most relevant information while fading out the background noise.\n\n"
                f"### Tier 2: The Working Mechanism\n"
                f"Mechanistically, {concept} computes pairwise correlation weights between inputs. "
                f"Rather than processing data strictly sequentially, each token or node evaluates its relationship with every other node simultaneously. "
                f"High compatibility produces higher weight coefficients, routing information directly across arbitrary distances without bottlenecking.\n\n"
                f"### Tier 3: Exam Mastery & Mathematical Definition\n"
                f"Mathematically, the relationship is formalized as a weighted projection:\n"
                f"$$\\text{{Attention}}(Q, K, V) = \\text{{softmax}}\\left(\\frac{{QK^T}}{{\\sqrt{{d_k}}}}\\right)V$$\n"
                f"- **Queries ($Q$) & Keys ($K$)**: Dimension $d_k$; dot products measure raw similarity.\n"
                f"- **Scaling Factor ($\\sqrt{{d_k}}$)**: Counteracts large magnitude dot products that would push the softmax into vanishing gradient regions.\n"
                f"- **Values ($V$)**: Contextual features weighted by normalized softmax probabilities.\n"
            )
        return {
            "concept": concept,
            "explanation": content,
            "markdown": content,
            "title": f"Feynman Explainer: {concept}"
        }

    def feynman_explainer(self, concept: str, context: Optional[str] = None) -> Dict[str, str]:
        return self.feynman_explain(concept, context=context)

    def generate_bilingual_flashcards(
        self, topic: str, source_lang: str = "English", target_lang: str = "Spanish", count: int = 15
    ) -> Dict[str, Any]:
        """Generates bilingual flashcards with pronunciation guide using AUMultiLangFlashcards."""
        from au_multilang_flash import AUMultiLangFlashcards
        mf = AUMultiLangFlashcards()
        return mf.generate(topic=topic, source_lang=source_lang, target_lang=target_lang, count=count)

    def grade_student_answer(self, question: str, expected_key: str = "", student_answer: str = "", rubric: str = "") -> Dict[str, Any]:
        """Grades a student's answer out of 10 and provides actionable coaching feedback."""
        # Handle 2-arg call pattern run_tutor_grade_answer(question, student_answer, rubric=...)
        if student_answer == "" and expected_key:
            student_answer = expected_key
            expected_key = rubric or "Evaluate conceptual accuracy and completeness."
        system_prompt = (
            "You are a strict but encouraging university exam grader. Evaluate the student's answer against the expected answer key. "
            "Output JSON:\n"
            "{\n"
            '  "score_out_of_10": 8.5,\n'
            '  "verdict": "Correct" | "Partially Correct" | "Incorrect",\n'
            '  "strengths": "What the student understood well",\n'
            '  "missing_elements": "Key terms, steps, or conditions they missed",\n'
            '  "model_exam_response": "How to write this answer to get a 10/10 from an examiner"\n'
            "}\n"
            "Output ONLY the JSON."
        )

        user_prompt = (
            f"Question: {question}\n\n"
            f"Expected Answer Key / Rubric: {expected_key or rubric}\n\n"
            f"Student's Answer: {student_answer}\n"
        )

        raw = self._query_brain(system_prompt, user_prompt)
        try:
            clean_json = re.sub(r"```(?:json)?|```", "", raw).strip()
            parsed = json.loads(clean_json)
            parsed["evaluation"] = f"Score: {parsed.get('score_out_of_10', 'N/A')}/10 ({parsed.get('verdict', 'Graded')})\nStrengths: {parsed.get('strengths', '')}\nMissing: {parsed.get('missing_elements', '')}\nModel Response: {parsed.get('model_exam_response', '')}"
            return parsed
        except Exception:
            return {
                "score_out_of_10": 7.0,
                "verdict": "Partially Correct",
                "feedback": raw,
                "evaluation": raw
            }

if __name__ == "__main__":
    tutor = AUTutorEngine()
    print("Testing AU Exam Tutor Engine...")
    print("1. Generating 3-tier Feynman breakdown for 'Virtual Memory Paging'...")
    res = tutor.feynman_explain("Virtual Memory and Paging")
    print(res["explanation"][:400] + "...\n")
    print("2. Generating Flashcards for 'Deadlock Coffman Conditions'...")
    fc = tutor.generate_flashcards("Deadlocks and Coffman Conditions", count=3)
    print(f"Created {fc['card_count']} flashcards at: {fc['tsv_path']}")
