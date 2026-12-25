"""LeetCode practice bot.

Fetches a problem (daily challenge or a chosen difficulty), asks Claude to solve
and explain it, runs the sample tests, and — if they pass — submits to your
LeetCode test account. Everything gets saved under ../solved/ so you can review
and actually learn from it.

Usage:
    python bot.py daily                 # solve today's daily challenge
    python bot.py random --difficulty EASY
    python bot.py slug two-sum          # solve a specific problem by slug
    python bot.py daily --dry-run       # solve + run samples, but don't submit
"""

import argparse
import sys
import time
from datetime import datetime

import config
from client import LeetCodeClient
from solver import Solver


def pick_starter_code(question: dict, lang_slug: str) -> str:
    for snippet in question["codeSnippets"]:
        if snippet["langSlug"] == lang_slug:
            return snippet["code"]
    available = ", ".join(s["langSlug"] for s in question["codeSnippets"])
    raise ValueError(f"Language '{lang_slug}' not offered. Available: {available}")


def save_solution(question: dict, code: str, explanation: str, result: dict | None):
    config.SOLVED_DIR.mkdir(parents=True, exist_ok=True)
    slug = question["titleSlug"]
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = config.SOLVED_DIR / f"{slug}_{stamp}.md"

    status = "not submitted"
    if result:
        status = result.get("status_msg", "unknown")

    ext = {"python3": "python", "cpp": "cpp", "java": "java",
           "javascript": "javascript"}.get(config.LANG_SLUG, "")

    path.write_text(
        f"# {question['title']} ({question['difficulty']})\n\n"
        f"Slug: `{slug}` | Result: **{status}**\n\n"
        f"## Approach\n\n{explanation}\n\n"
        f"## Solution\n\n```{ext}\n{code}\n```\n",
        encoding="utf-8",
    )
    return path


def choose_question(client: LeetCodeClient, args) -> str:
    if args.command == "daily":
        daily = client.get_daily_challenge()
        print(f"Daily challenge: {daily['title']} ({daily['difficulty']})")
        return daily["titleSlug"]
    if args.command == "slug":
        return args.slug
    if args.command == "random":
        slugs = pick_random_slugs(client, 1, args.difficulty)
        if not slugs:
            sys.exit("No unstarted free problems support the configured language.")
        return slugs[0]
    sys.exit(f"Unknown command: {args.command}")


def pick_random_slugs(client: LeetCodeClient, count: int,
                      difficulty: str | None = None,
                      exclude: set[str] | None = None) -> list[str]:
    """Pick distinct, free, unstarted problems with a usable starter snippet."""
    seen = set(exclude or ())
    picked = []
    lang = config.LANG_SLUG
    category = "algorithms" if lang in {"java", "cpp", "python", "python3",
                                        "javascript", "typescript", "c", "golang", "rust"} else ""
    for candidate in client.random_unstarted_problems(difficulty, category):
        slug = candidate["titleSlug"]
        if slug in seen:
            continue
        seen.add(slug)
        question = client.get_question_detail(slug)
        snippets = (question or {}).get("codeSnippets") or []
        if not any(snippet["langSlug"] == lang for snippet in snippets):
            continue
        print(f"  - {candidate['title']} ({candidate['difficulty']})")
        picked.append(slug)
        if len(picked) == count:
            break
    if len(picked) < count:
        print(f"Found {len(picked)} of {count} requested random problems for {lang}.")
    return picked


def solve_one(client: LeetCodeClient, solver: Solver, slug: str,
              dry_run: bool) -> dict | None:
    """Fetch, solve, sample-test, optionally submit, and save one problem.

    Returns the judged submit result dict (or None if not submitted). Prints
    progress as it goes. Never raises for an ordinary failed solve — it saves
    the attempt and returns None so a batch run can continue to the next one.
    """
    question = client.get_question_detail(slug)
    print(f"Fetched '{question['title']}'. Asking {config.PROVIDER} to solve...")

    starter = pick_starter_code(question, config.LANG_SLUG)
    code, explanation = solver.solve(question, starter)
    print("\n--- Approach ---\n" + explanation + "\n")

    have_cookies = bool(config.LEETCODE_SESSION and config.LEETCODE_CSRF)
    if not have_cookies:
        print("No LeetCode cookies set — saving solution without running/submitting.")
        path = save_solution(question, code, explanation, None)
        print(f"Saved to {path}")
        return None

    print("Running sample tests...")
    sample = question.get("exampleTestcases") or question.get("sampleTestCase", "")
    test_result = client.run_tests(
        slug, question["questionId"], config.LANG_SLUG, code, sample
    )
    correct = test_result.get("correct_answer") or test_result.get("run_success")
    if not correct:
        print("Sample tests did not pass:")
        print("  status:", test_result.get("status_msg"))
        if test_result.get("full_compile_error"):
            print("  compile error:", test_result["full_compile_error"])
        elif test_result.get("code_answer"):
            print("  got:", test_result.get("code_answer"))
            print("  expected:", test_result.get("expected_code_answer"))
        path = save_solution(question, code, explanation, None)
        print(f"Saved attempt to {path}")
        return None
    print("Sample tests passed.")

    result = None
    if dry_run:
        print("Dry run — skipping submit.")
    else:
        print("Submitting...")
        result = client.submit(slug, question["questionId"], config.LANG_SLUG, code)
        print(f"Result: {result.get('status_msg')}")
        if result.get("status_msg") == "Accepted":
            print(f"  Runtime: {result.get('status_runtime')}, "
                  f"Memory: {result.get('status_memory')}")
            total = result.get("total_testcases")
            print(f"  Passed {result.get('total_correct')}/{total} test cases")
        else:
            print(f"  Passed {result.get('total_correct')}/"
                  f"{result.get('total_testcases')} before failing")
            if result.get("last_testcase"):
                print("  Failed on:", result["last_testcase"])

    path = save_solution(question, code, explanation, result)
    print(f"Saved to {path}")
    return result


def main():
    parser = argparse.ArgumentParser(description="LeetCode practice bot")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("daily", help="solve today's daily challenge")
    p_random = sub.add_parser("random", help="solve a random unsolved problem")
    p_random.add_argument("--difficulty", choices=["EASY", "MEDIUM", "HARD"],
                          default="EASY")
    p_slug = sub.add_parser("slug", help="solve a specific problem by its slug")
    p_slug.add_argument("slug", help="e.g. two-sum")
    p_batch = sub.add_parser("batch",
                             help="solve several random unsolved problems in one run")
    p_batch.add_argument("--count", type=int, default=2,
                         help="how many problems to solve (default 2)")
    p_batch.add_argument("--difficulty", choices=["EASY", "MEDIUM", "HARD"],
                         default=None,
                         help="restrict difficulty; omit for any difficulty")
    p_batch.add_argument("--include-daily", action="store_true",
                         help="make the first problem today's daily challenge "
                              "(builds your LeetCode streak/badge)")
    p_batch.add_argument("--gap", type=int, default=90,
                         help="seconds to wait between problems (default 90)")
    for p in (parser, sub.choices["daily"], sub.choices["random"],
              sub.choices["slug"], sub.choices["batch"]):
        p.add_argument("--dry-run", action="store_true",
                       help="solve and run samples, but do not submit")
    args = parser.parse_args()

    # Solving always needs the LLM key. Submitting also needs cookies, so a
    # dry run only cares about the key / provider (not LEETCODE_* cookies).
    errors = config.validate()
    if args.dry_run:
        errors = [e for e in errors if "LEETCODE_" not in e]
    if errors:
        print("Config problems:\n  - " + "\n  - ".join(errors))
        print("\nSee README.md for how to set these up.")
        sys.exit(1)

    client = LeetCodeClient(config.LEETCODE_SESSION, config.LEETCODE_CSRF)
    solver = Solver(provider=config.PROVIDER, model=config.MODEL,
                    lang_slug=config.LANG_SLUG)

    if args.command == "batch":
        daily_ok = run_batch(client, solver, args)
        return 0 if daily_ok else 1

    slug = choose_question(client, args)
    solve_one(client, solver, slug, args.dry_run)
    return 0


def run_batch(client: LeetCodeClient, solver: Solver, args) -> bool:
    """Solve several problems in one run, with a human-paced gap between each so
    a scheduled daily run doesn't look like a burst of bot traffic.

    With --include-daily, the first problem is today's daily challenge (so your
    LeetCode streak/badge keeps building) and the rest are random unsolved ones.
    """
    count = max(1, args.count)
    slugs: list[str] = []
    daily_slug = None

    if args.include_daily:
        daily = client.get_daily_challenge()
        print(f"Daily challenge (for streak): {daily['title']} ({daily['difficulty']})")
        daily_slug = daily["titleSlug"]
        slugs.append(daily_slug)

    remaining = count - len(slugs)
    if remaining > 0:
        print(f"Picking {remaining} random unsolved "
              f"{args.difficulty or 'any-difficulty'} problem(s):")
        slugs.extend(pick_random_slugs(
            client, remaining, args.difficulty,
            exclude={daily_slug} if daily_slug else None,
        ))

    if not slugs:
        sys.exit("No problems to solve (no unsolved free problems for that filter).")

    accepted = 0
    daily_accepted = daily_slug is None
    for i, slug in enumerate(slugs, 1):
        print(f"\n===== Problem {i}/{len(slugs)}: {slug} =====")
        try:
            result = solve_one(client, solver, slug, args.dry_run)
        except Exception as exc:  # keep the batch going if one problem breaks
            print(f"  Skipped '{slug}' due to error: {exc}")
            continue
        if result and result.get("status_msg") == "Accepted":
            accepted += 1
            if slug == daily_slug:
                daily_accepted = True
        # Space out submissions to stay well under any rate limit.
        if i < len(slugs) and args.gap > 0:
            print(f"Waiting {args.gap}s before the next problem...")
            time.sleep(args.gap)

    print(f"\nBatch done. Accepted {accepted}/{len(slugs)}"
          f"{' (dry run — nothing submitted)' if args.dry_run else ''}.")
    if daily_slug and not daily_accepted:
        print("Daily challenge was not accepted; it will be retried later.")
    return daily_accepted


if __name__ == "__main__":
    sys.exit(main())
