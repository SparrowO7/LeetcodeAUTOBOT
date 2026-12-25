"""Solution generator — asks an LLM to solve a problem and explain the approach.

Supports multiple providers so you can use a free one:
  - gemini  (Google, has a generous free tier)      -> GEMINI_API_KEY
  - claude  (Anthropic, paid)                        -> ANTHROPIC_API_KEY
  - openai  (OpenAI, paid)                            -> OPENAI_API_KEY

Pick with BOT_PROVIDER in .env (default: gemini).
"""

import os
import re
import time


# Map LeetCode langSlug -> a friendly name for the prompt.
LANG_NAMES = {
    "python3": "Python 3",
    "python": "Python",
    "cpp": "C++",
    "java": "Java",
    "javascript": "JavaScript",
    "typescript": "TypeScript",
    "c": "C",
    "golang": "Go",
    "rust": "Rust",
}

# Sensible default model per provider (override with BOT_MODEL).
DEFAULT_MODELS = {
    "gemini": "gemini-3.6-flash",
    "claude": "claude-sonnet-5",
    "openai": "gpt-4o-mini",
}


class Solver:
    def __init__(self, provider: str = "gemini", model: str | None = None,
                 lang_slug: str = "python3"):
        self.provider = provider.lower()
        self.model = model or DEFAULT_MODELS.get(self.provider, "")
        self.lang_slug = lang_slug
        self._setup_client()

    def _setup_client(self):
        if self.provider == "gemini":
            key = os.environ.get("GEMINI_API_KEY")
            if not key:
                raise RuntimeError("GEMINI_API_KEY not set in environment.")
            from google import genai
            self._gemini = genai.Client(
                api_key=key,
                http_options=genai.types.HttpOptions(
                    timeout=45000,
                    retry_options=genai.types.HttpRetryOptions(attempts=1),
                ),
            )
        elif self.provider == "claude":
            key = os.environ.get("ANTHROPIC_API_KEY")
            if not key:
                raise RuntimeError("ANTHROPIC_API_KEY not set in environment.")
            from anthropic import Anthropic
            self._anthropic = Anthropic(api_key=key)
        elif self.provider == "openai":
            key = os.environ.get("OPENAI_API_KEY")
            if not key:
                raise RuntimeError("OPENAI_API_KEY not set in environment.")
            from openai import OpenAI
            self._openai = OpenAI(api_key=key)
        else:
            raise RuntimeError(
                f"Unknown provider '{self.provider}'. Use gemini, claude, or openai."
            )

    def solve(self, question: dict, starter_code: str) -> tuple[str, str]:
        """Return (code, explanation) for the given question.

        `question` is the detail dict from LeetCodeClient.get_question_detail.
        `starter_code` is the code snippet for the chosen language (defines the
        exact signature LeetCode expects).
        """
        prompt = self._build_prompt(question, starter_code)
        text = self._call_model(prompt)
        code = _extract_code(text)
        explanation = _strip_code(text)
        return code, explanation

    def _build_prompt(self, question: dict, starter_code: str) -> str:
        lang_name = LANG_NAMES.get(self.lang_slug, self.lang_slug)
        content = _strip_html(question["content"])
        return f"""You are solving a LeetCode problem. Write a correct, efficient solution.

# Problem: {question['title']} ({question['difficulty']})

{content}

# Required signature ({lang_name})
You MUST use exactly this class/function signature — do not rename anything:

```
{starter_code}
```

# Output format
First, a short explanation of the approach and its time/space complexity, so a
learner understands WHY it works. Keep it to a few sentences.

Then the complete solution in a single fenced code block tagged with the language.
The code must compile and run as-is on LeetCode — no example usage, no prints,
no markdown outside the one code block."""

    def _call_model(self, prompt: str) -> str:
        if self.provider == "gemini":
            return self._call_gemini(prompt)
        if self.provider == "claude":
            resp = self._anthropic.messages.create(
                model=self.model,
                max_tokens=4096,
                messages=[{"role": "user", "content": prompt}],
            )
            return "".join(b.text for b in resp.content if b.type == "text")
        if self.provider == "openai":
            resp = self._openai.chat.completions.create(
                model=self.model,
                messages=[{"role": "user", "content": prompt}],
            )
            return resp.choices[0].message.content
        raise RuntimeError(f"Unknown provider '{self.provider}'.")


    def _call_gemini(self, prompt: str) -> str:
        from google.genai.errors import APIError

        models = list(dict.fromkeys((
            self.model, "gemini-3.5-flash", "gemini-3.5-flash-lite"
        )))
        for index, model in enumerate(models):
            try:
                response = self._gemini.models.generate_content(
                    model=model, contents=prompt
                )
            except APIError as exc:
                if exc.code not in {404, 503, 504} or index == len(models) - 1:
                    raise
                print(f"Gemini {model} returned {exc.code}; "
                      f"trying {models[index + 1]} in 3 seconds.", flush=True)
                time.sleep(3)
                continue
            self.model = model
            return response.text


def _extract_code(text: str) -> str:
    """Pull the first fenced code block out of the model's reply."""
    match = re.search(r"```[a-zA-Z0-9+]*\n(.*?)```", text, re.DOTALL)
    if not match:
        raise ValueError("No code block found in model response.")
    return match.group(1).strip()


def _strip_code(text: str) -> str:
    """Remove fenced code blocks, leaving the prose explanation."""
    return re.sub(r"```.*?```", "", text, flags=re.DOTALL).strip()


def _strip_html(html: str) -> str:
    """Crude HTML -> text for the problem statement."""
    text = re.sub(r"<sup>", "^", html)
    text = re.sub(r"<[^>]+>", "", text)
    replacements = {
        "&nbsp;": " ", "&lt;": "<", "&gt;": ">", "&amp;": "&",
        "&quot;": '"', "&#39;": "'",
    }
    for entity, char in replacements.items():
        text = text.replace(entity, char)
    return re.sub(r"\n\s*\n\s*\n+", "\n\n", text).strip()
