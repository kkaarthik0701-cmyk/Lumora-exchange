"""AI Doubt Assistant service: Gemini / OpenAI server-side proxy + smart fallback."""

import logging
import re

from flask import current_app
import requests

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You are Lumora AI Assistant, a friendly, concise peer-learning tutor inside Lumora Exchange. "
    "Explain concepts clearly for beginners with short examples and actionable next steps."
)

TOPIC_PATTERNS = [
    ("Python programming", r"\b(python|flask|django|pandas|numpy)\b"),
    ("JavaScript & Web", r"\b(javascript|js|node|react|dom|fetch)\b"),
    ("HTML & CSS", r"\b(html|css|flexbox|grid|responsive)\b"),
    ("AI & Machine Learning", r"\b(artificial intelligence|machine learning|\bai\b|\bml\b|neural)\b"),
    ("UI/UX Design", r"\b(ui/ux|figma|wireframe|prototype|design)\b"),
    ("Study planning", r"\b(study plan|learning plan|roadmap|schedule)\b"),
]


def classify_topic(question: str, has_attachments: bool = False) -> str:
    lowered = (question or "").lower()
    for label, pattern in TOPIC_PATTERNS:
        if re.search(pattern, lowered):
            return label
    if has_attachments:
        return "Shared learning materials"
    return "General learning"


def _demo_reply(question: str, attachment_names: list[str]) -> str:
    text = (question or "").strip()
    lower = text.lower()

    if "python" in lower:
        core = (
            "Python is a beginner-friendly programming language known for its clean, readable syntax.\n\n"
            "Simple example:\n"
            'name = "Alex"\n'
            'print(f"Hello, {name}!")\n\n'
            "Great next steps: learn variables, lists, loops, functions, and build a tiny CLI project."
        )
    elif "javascript" in lower:
        core = (
            "JavaScript makes web pages interactive—handling clicks, forms, and live updates from APIs.\n\n"
            "Simple study plan:\n"
            "1. Variables, types, and functions\n"
            "2. Arrays, objects, and DOM events\n"
            "3. Fetch API & async/await\n"
            "4. Build a small interactive project"
        )
    elif re.search(r"\b(html|css)\b", lower):
        core = (
            "HTML gives a webpage its structure (headings, buttons, forms), while CSS controls its look "
            "(colors, spacing, layout, responsiveness).\n\n"
            "Think of HTML as the LEGO bricks and CSS as the paint and arrangement."
        )
    elif re.search(r"\b(artificial intelligence|what is ai|machine learning)\b", lower):
        core = (
            "Artificial Intelligence (AI) refers to software that learns patterns from data to make "
            "predictions, answer questions, or generate content—like tutors, translators, and image classifiers."
        )
    elif "study plan" in lower or "learning plan" in lower:
        core = (
            "Here is a balanced 4-week study plan:\n"
            "• Week 1: Core fundamentals & daily 30-min practice\n"
            "• Week 2: Guided mini-exercises\n"
            "• Week 3: Pair up with a Lumora peer partner to review concepts\n"
            "• Week 4: Build & share one finished project in your profile"
        )
    elif re.search(r"\b(hello|hi|hey)\b", lower):
        core = "Hi! Ask me anything about coding, design, study plans, or skills you're exchanging on Lumora."
    else:
        core = (
            "I'm currently running in Lumora's built-in assistant mode. "
            "Once your administrator configures a Gemini or OpenAI API key in `.env`, "
            "I'll answer detailed open-ended questions directly!"
        )

    if attachment_names:
        listed = ", ".join(attachment_names[:5])
        return f"I received your attachment(s): {listed}.\n\n{core}"
    return core


def generate_reply(question: str, history: list[dict], attachment_names: list[str] | None = None) -> str:
    attachment_names = attachment_names or []
    provider = current_app.config.get("AI_PROVIDER", "demo").lower()

    if provider == "gemini":
        api_key = current_app.config.get("GEMINI_API_KEY", "")
        model = current_app.config.get("GEMINI_MODEL", "gemini-2.0-flash")
        if api_key:
            contents = []
            for msg in history[-10:]:
                role = "model" if msg["role"] == "assistant" else "user"
                contents.append({"role": role, "parts": [{"text": msg["content"]}]})
            prompt_text = question
            if attachment_names:
                prompt_text += f"\n[Attached files: {', '.join(attachment_names)}]"
            contents.append({"role": "user", "parts": [{"text": prompt_text}]})
            try:
                resp = requests.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    params={"key": api_key},
                    json={
                        "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
                        "contents": contents,
                    },
                    timeout=25,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    candidates = data.get("candidates") or []
                    if candidates:
                        parts = candidates[0].get("content", {}).get("parts") or []
                        reply = "".join(p.get("text", "") for p in parts).strip()
                        if reply:
                            return reply
                logger.warning("Gemini API returned %s: %s", resp.status_code, resp.text[:300])
            except requests.RequestException as exc:
                logger.warning("Gemini API error: %s", exc)

    elif provider == "openai":
        api_key = current_app.config.get("OPENAI_API_KEY", "")
        model = current_app.config.get("OPENAI_MODEL", "gpt-4o-mini")
        if api_key:
            messages = [{"role": "system", "content": SYSTEM_PROMPT}]
            for msg in history[-10:]:
                messages.append({"role": msg["role"], "content": msg["content"]})
            prompt_text = question
            if attachment_names:
                prompt_text += f"\n[Attached files: {', '.join(attachment_names)}]"
            messages.append({"role": "user", "content": prompt_text})
            try:
                resp = requests.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    json={"model": model, "messages": messages, "temperature": 0.6},
                    timeout=25,
                )
                if resp.status_code == 200:
                    choices = resp.json().get("choices") or []
                    if choices:
                        reply = (choices[0].get("message", {}).get("content") or "").strip()
                        if reply:
                            return reply
                logger.warning("OpenAI API returned %s: %s", resp.status_code, resp.text[:300])
            except requests.RequestException as exc:
                logger.warning("OpenAI API error: %s", exc)

    return _demo_reply(question, attachment_names)
