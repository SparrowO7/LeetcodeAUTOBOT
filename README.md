# LeetCode Practice Bot

A bot that fetches LeetCode problems, asks Claude to solve **and explain** them,
runs the sample tests, and submits to your **test account**. Every solution is
saved under `solved/` with the approach written out, so it doubles as a study log.

> Use this on your own test account only. Auto-submitting on your real/rated
> account or spamming submissions can get you rate-limited or banned. Keep it slow.

## Setup

1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

2. Copy the env template and fill it in:
   ```bash
   cp .env.example .env
   ```

3. Get your LeetCode cookies (test account):
   - Log into your **test account** at https://leetcode.com in Chrome.
   - Open DevTools (F12) → **Application** tab → **Cookies** → `https://leetcode.com`.
   - Copy `LEETCODE_SESSION` and `csrftoken` into `.env`
     (`csrftoken` goes into `LEETCODE_CSRF`).

4. Add your Claude API key to `.env` as `ANTHROPIC_API_KEY`.
   Get one at https://console.anthropic.com/settings/keys.

## Usage

```bash
cd leetcode_bot

# Solve today's daily challenge and submit
python bot.py daily

# Solve without submitting (great for testing setup)
python bot.py daily --dry-run

# Solve a random unsolved Easy problem
python bot.py random --difficulty EASY

# Solve a specific problem by its slug (from the URL)
python bot.py slug two-sum
```

Start with `--dry-run` — it needs only the Claude key (no cookies) and confirms
the solve + sample-test pipeline works before you touch submissions.

## How it works

1. `client.py` — talks to LeetCode's GraphQL (fetch problems) and REST
   (run tests, submit) endpoints using your session cookies.
2. `solver.py` — sends the problem + required signature to Claude, gets back a
   solution plus a short "why it works" explanation.
3. `bot.py` — orchestrates: fetch → solve → run samples → submit → save.

## Config

Set in `.env`:

| Var                 | Purpose                                    |
|---------------------|--------------------------------------------|
| `LEETCODE_SESSION`  | Session cookie (submitting)                |
| `LEETCODE_CSRF`     | csrftoken cookie (submitting)              |
| `ANTHROPIC_API_KEY` | Claude API key (solving)                   |
| `BOT_MODEL`         | Model id, default `claude-sonnet-5`        |
| `BOT_LANG`          | Language slug, default `python3`           |

Supported `BOT_LANG` values: `python3`, `cpp`, `java`, `javascript`,
`typescript`, `c`, `golang`, `rust`.
