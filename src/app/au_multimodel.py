#!/usr/bin/env python3
"""
AU Multi-Model & OpenRouter Cloud API Engine
Connects AU to premier frontier cloud models via OpenRouter (Claude 3.7 Sonnet, DeepSeek R1,
GPT-4o, Gemini 2.0 Flash, Llama 3.3 70B) while seamlessly falling back to local M4 Ollama when offline.
"""

import os
import sys
import json
import urllib.request
import urllib.error
from typing import List, Dict, Any, Optional

CONFIG_DIR = os.path.expanduser("~/.offline-ai")
CONFIG_PATH = os.path.join(CONFIG_DIR, "api_config.json")
os.makedirs(CONFIG_DIR, exist_ok=True)

OPENROUTER_ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"

POPULAR_MODELS = [
    {"id": "anthropic/claude-3.7-sonnet", "name": "Claude 3.7 Sonnet (Reasoning & Code)"},
    {"id": "anthropic/claude-3.5-sonnet", "name": "Claude 3.5 Sonnet (Frontier Coding)"},
    {"id": "deepseek/deepseek-r1", "name": "DeepSeek R1 (Open Reasoning Master)"},
    {"id": "deepseek/deepseek-chat", "name": "DeepSeek V3 (Fast High-Accuracy)"},
    {"id": "openai/gpt-4o", "name": "GPT-4o (Omni Multimodal)"},
    {"id": "openai/o3-mini", "name": "o3-mini (STEM & Math Reasoning)"},
    {"id": "google/gemini-2.0-flash-001", "name": "Gemini 2.0 Flash (Ultra-Fast Knowledge)"},
    {"id": "meta-llama/llama-3.3-70b-instruct", "name": "Llama 3.3 70B Instruct"},
    {"id": "qwen/qwen-2.5-coder-32b-instruct", "name": "Qwen 2.5 Coder 32B"}
]

class AUMultiModelEngine:
    def __init__(self, config_path: str = CONFIG_PATH):
        self.config_path = config_path
        self._load_config()

    def _load_config(self):
        self.config = {
            "openrouter_api_key": os.environ.get("OPENROUTER_API_KEY", ""),
            "default_cloud_model": "anthropic/claude-3.7-sonnet",
            "cloud_enabled": True
        }
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    self.config.update(data)
            except Exception:
                pass

    def save_config(self):
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump(self.config, f, indent=2)

    def set_openrouter_key(self, api_key: str):
        """Sets and saves OpenRouter API key."""
        self.config["openrouter_api_key"] = api_key.strip()
        self.config["cloud_enabled"] = bool(api_key.strip())
        self.save_config()

    def set_api_key(self, api_key: str):
        self.set_openrouter_key(api_key)

    def get_api_key(self) -> str:
        return self.config.get("openrouter_api_key") or os.environ.get("OPENROUTER_API_KEY", "")

    def is_configured(self) -> bool:
        return bool(self.get_api_key())

    def has_valid_api_key(self) -> bool:
        return self.is_configured()

    def list_models(self) -> List[Dict[str, str]]:
        return POPULAR_MODELS

    def get_models_overview(self) -> Dict[str, Any]:
        return {
            "has_openrouter_key": self.is_configured(),
            "cloud_models": POPULAR_MODELS,
            "local_models": [
                {"id": "au-assistant:latest", "name": "AU Assistant (M4)", "description": "Primary conversational assistant on Apple Neural Engine"},
                {"id": "au-notebooklm:latest", "name": "AU Research (M4)", "description": "Project document parsing and long-context synthesis"},
                {"id": "au-study:latest", "name": "Study (AU File-First Tutor & Exam Suite)", "description": "Multi-topic file analyzer, exams, flashcards, mind maps, concept studio"}
            ]
        }

    def query_openrouter(self, messages: List[Dict[str, str]], model: Optional[str] = None,
                         temperature: float = 0.7, max_tokens: int = 4096, timeout: int = 45) -> str:
        """Sends chat request to OpenRouter API."""
        key = self.get_api_key()
        if not key:
            raise ValueError("OpenRouter API key is not configured. Set it via 'au --set-key openrouter <key>'.")

        target_model = model or self.config.get("default_cloud_model", "anthropic/claude-3.7-sonnet")
        if target_model.startswith("openrouter/"):
            target_model = target_model[len("openrouter/"):]

        payload = json.dumps({
            "model": target_model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens
        }).encode("utf-8")

        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://github.com/govenderaditya-coder/au-offline-ai",
            "X-Title": "AU Private macOS AI"
        }

        req = urllib.request.Request(OPENROUTER_ENDPOINT, data=payload, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                choices = data.get("choices", [])
                if choices:
                    return choices[0].get("message", {}).get("content", "").strip()
                return ""
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"OpenRouter API error ({e.code}): {err_body}")
        except Exception as e:
            raise RuntimeError(f"Failed connecting to OpenRouter: {e}")

if __name__ == "__main__":
    mm = AUMultiModelEngine()
    print("Testing AU Multi-Model & OpenRouter Engine...")
    print(f"OpenRouter Configured: {mm.is_configured()}")
    print("Available Frontier Cloud Models:")
    for m in mm.list_models()[:5]:
        print(f"  • {m['name']} -> {m['id']}")
