"""Remove transient values from already graded pages without changing a match."""

import re


FIELDS = {
    "form_key": r"""(\bFORM_KEY\s*=\s*["'])([^"']+)(["'])""",
    "request": r"""(["']requestJWT["']\s*:\s*["'])([^"']+)(["'])""",
    "csrf_header": r"""(["']X-CSRF-Token["']\s*:\s*["'])([^"']+)(["'])""",
    "csrf_meta": r"""(<meta\b(?=[^>]*\bname=["']csrf-token["'])[^>]*?\bcontent=["'])([^"']+)(["'])""",
    "logout": r"""(\bhref=["'])([^"']*/sign_out)(["'])""",
}


def redact(text, required, has_judge):
    from evaluation_harness.evaluators import StringEvaluator

    safe = text
    counts = {}
    for label, pattern in FIELDS.items():
        safe, n = re.subn(
            pattern, lambda m: m[1] + "[removed]" + m[3], safe, flags=re.I
        )
        if n:
            counts[label] = n
    if safe == text:
        return text, None
    if set(required) != {"must_include"} or has_judge:
        raise ValueError("Page needs separate review before release")

    def matches(page):
        return [
            any(
                StringEvaluator.must_include(ref=term, pred=page)
                for term in alternatives.split(" |OR| ")
            )
            for alternatives in required["must_include"]
        ]

    before, after = matches(text), matches(safe)
    if before != after:
        raise ValueError("Redaction changes a required match")
    return safe, dict(fields=counts, inclusions_before=before, inclusions_after=after)


def check_pages(episode):
    from study import tasks

    targets = tasks[episode["task_id"]]["eval"]["program_html"] or []
    for target, value in zip(targets, episode["page_evidence"]):
        if isinstance(value, str):
            _, receipt = redact(
                value, target["required_contents"], episode["judge_messages"]
            )
            if receipt:
                raise ValueError("Unredacted page evidence")
