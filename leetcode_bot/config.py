"""Configuration — loads secrets from environment / .env file."""

import os
from pathlib import Path


def _load_dotenv():
    """Minimal .env loader so we don't need an extra dependency."""
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


_load_dotenv()

# LeetCode session cookies (from your test account's browser session).
LEETCODE_SESSION = os.environ.get("LEETCODE_SESSION", "")
LEETCODE_CSRF = os.environ.get("LEETCODE_CSRF", "")

# LLM provider: gemini (free tier) | claude | openai
PROVIDER = os.environ.get("BOT_PROVIDER", "gemini").lower()
# Optional explicit model id; empty means the solver picks a sensible default.
MODEL = os.environ.get("BOT_MODEL", "") or None

# Per-provider API keys.
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")

# Bot behaviour.
LANG_SLUG = os.environ.get("BOT_LANG", "java")
SOLVED_DIR = Path(__file__).resolve().parent.parent / "solved"

_PROVIDER_KEYS = {
    "gemini": ("GEMINI_API_KEY", GEMINI_API_KEY),
    "claude": ("ANTHROPIC_API_KEY", ANTHROPIC_API_KEY),
    "openai": ("OPENAI_API_KEY", OPENAI_API_KEY),
}


def validate():
    """Return a list of missing-config error strings (empty if all good)."""
    errors = []
    if not LEETCODE_SESSION:
        errors.append("LEETCODE_SESSION is not set (needed to submit).")
    if not LEETCODE_CSRF:
        errors.append("LEETCODE_CSRF is not set (needed to submit).")

    if PROVIDER not in _PROVIDER_KEYS:
        errors.append(f"BOT_PROVIDER '{PROVIDER}' invalid (use gemini/claude/openai).")
    else:
        key_name, key_val = _PROVIDER_KEYS[PROVIDER]
        if not key_val:
            errors.append(f"{key_name} is not set (needed to solve with {PROVIDER}).")
    return errors
