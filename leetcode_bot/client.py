"""LeetCode API client — fetch problems, submit solutions, check results."""

import random
import time
from collections.abc import Iterator
import requests


LEETCODE_BASE = "https://leetcode.com"
GRAPHQL_URL = f"{LEETCODE_BASE}/graphql"


class LeetCodeClient:
    """Talks to LeetCode over its GraphQL + REST endpoints using a logged-in session.

    Auth is done via two cookies from a real browser session:
      - LEETCODE_SESSION
      - csrftoken
    (See README for how to grab them from your test account.)
    """

    def __init__(self, session_cookie: str, csrf_token: str):
        self.csrf_token = csrf_token
        self.session = requests.Session()
        self.session.cookies.set("LEETCODE_SESSION", session_cookie, domain="leetcode.com")
        self.session.cookies.set("csrftoken", csrf_token, domain="leetcode.com")
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) leetcode-bot",
            "x-csrftoken": csrf_token,
            "Referer": LEETCODE_BASE,
            "Content-Type": "application/json",
        })

    # ---------- fetching problems ----------

    def is_signed_in(self) -> bool:
        """True if the session cookies are still valid (logged in).

        The LEETCODE_SESSION cookie expires every couple of weeks; once it does,
        problems still fetch (public data) but run/submit return 403. This lets
        callers fail with a clear message instead of a cryptic Forbidden error.
        """
        data = self._graphql("query { userStatus { isSignedIn username } }")
        return bool(data.get("userStatus", {}).get("isSignedIn"))

    def get_daily_challenge(self) -> dict:
        """Return today's daily challenge question metadata."""
        query = """
        query questionOfToday {
          activeDailyCodingChallengeQuestion {
            date
            link
            question {
              titleSlug
              title
              difficulty
              frontendQuestionId: questionFrontendId
            }
          }
        }
        """
        data = self._graphql(query)
        node = data["activeDailyCodingChallengeQuestion"]
        q = node["question"]
        q["link"] = LEETCODE_BASE + node["link"]
        return q

    def get_question_detail(self, title_slug: str) -> dict:
        """Return full question detail: content, code snippets, sample tests."""
        query = """
        query questionData($titleSlug: String!) {
          question(titleSlug: $titleSlug) {
            questionId
            questionFrontendId
            title
            titleSlug
            difficulty
            content
            exampleTestcases
            sampleTestCase
            codeSnippets {
              lang
              langSlug
              code
            }
            topicTags { name slug }
          }
        }
        """
        data = self._graphql(query, {"titleSlug": title_slug})
        return data["question"]

    def random_unstarted_problems(self, difficulty: str | None = None,
                                  category: str = "") -> Iterator[dict]:
        """Visit catalog pages in random order and yield free candidates."""
        page_size = 100
        first_page = self._problem_page(page_size, 0, difficulty, "NOT_STARTED", category)
        offsets = list(range(0, first_page["total"], page_size))
        random.shuffle(offsets)
        for offset in offsets:
            page = first_page if offset == 0 else self._problem_page(
                page_size, offset, difficulty, "NOT_STARTED", category
            )
            candidates = [q for q in page["questions"] if not q.get("paidOnly")]
            random.shuffle(candidates)
            yield from candidates

    def _problem_page(self, limit: int, skip: int, difficulty: str | None,
                      status: str, category: str) -> dict:
        filters: dict = {}
        if difficulty:
            filters["difficulty"] = difficulty
        if status:
            filters["status"] = status
        query = """
        query problemsetQuestionList($categorySlug: String, $limit: Int, $skip: Int, $filters: QuestionListFilterInput) {
          problemsetQuestionList: questionList(
            categorySlug: $categorySlug
            limit: $limit
            skip: $skip
            filters: $filters
          ) {
            total: totalNum
            questions: data {
              titleSlug
              title
              difficulty
              frontendQuestionId: questionFrontendId
              status
              paidOnly: isPaidOnly
            }
          }
        }
        """
        variables = {"categorySlug": category, "limit": limit, "skip": skip,
                     "filters": filters}
        return self._graphql(query, variables)["problemsetQuestionList"]

    # ---------- submitting ----------

    def submit(self, title_slug: str, question_id: str, lang: str, code: str) -> dict:
        """Submit a solution and poll until judged. Returns the judged result dict."""
        url = f"{LEETCODE_BASE}/problems/{title_slug}/submit/"
        payload = {"lang": lang, "question_id": str(question_id), "typed_code": code}
        headers = {"Referer": f"{LEETCODE_BASE}/problems/{title_slug}/"}
        resp = self.session.post(url, json=payload, headers=headers, timeout=30)
        resp.raise_for_status()
        submission_id = resp.json()["submission_id"]
        return self._poll_submission(submission_id)

    def run_tests(self, title_slug: str, question_id: str, lang: str, code: str,
                  test_input: str) -> dict:
        """Run code against sample tests (no submit). Returns judged result."""
        url = f"{LEETCODE_BASE}/problems/{title_slug}/interpret_solution/"
        payload = {
            "lang": lang,
            "question_id": str(question_id),
            "typed_code": code,
            "data_input": test_input,
        }
        headers = {"Referer": f"{LEETCODE_BASE}/problems/{title_slug}/"}
        resp = self.session.post(url, json=payload, headers=headers, timeout=30)
        resp.raise_for_status()
        interpret_id = resp.json()["interpret_id"]
        return self._poll_submission(interpret_id)

    def _poll_submission(self, submission_id: str, max_wait: int = 30) -> dict:
        """Poll the check endpoint until the judge finishes or times out."""
        url = f"{LEETCODE_BASE}/submissions/detail/{submission_id}/check/"
        deadline = time.time() + max_wait
        while time.time() < deadline:
            resp = self.session.get(url, timeout=30)
            resp.raise_for_status()
            result = resp.json()
            if result.get("state") == "SUCCESS":
                return result
            time.sleep(1.5)
        raise TimeoutError(f"Judge did not finish within {max_wait}s for {submission_id}")

    # ---------- internals ----------

    def _graphql(self, query: str, variables: dict | None = None) -> dict:
        resp = self.session.post(
            GRAPHQL_URL,
            json={"query": query, "variables": variables or {}},
            timeout=30,
        )
        resp.raise_for_status()
        body = resp.json()
        if "errors" in body:
            raise RuntimeError(f"GraphQL error: {body['errors']}")
        return body["data"]
