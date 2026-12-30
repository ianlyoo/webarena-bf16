"""Regenerate the context-limited trial from saved inputs without generating a reply."""

import re

from bs4 import BeautifulSoup
from replay import CONTEXT_STOP, digest, replay


def rebuild(observations, receipts, fault):
    ordered = sorted(observations.values(), key=len)
    digests = [digest(request) for request in ordered]
    if (
        sorted(observations) != sorted(digests)
        or [len(r) for r in ordered] != list(range(2, 35, 2))
        or digests[:-1] != [r["messages_sha256"] for r in receipts]
        or digests[-1] != fault["messages_sha256"]
        or fault["status"] != 400
        or fault["counts"] != [32768, 32769, 32769]
    ):
        raise ValueError("Saved request history disagrees with receipts")
    intent = (
        ordered[0][-1]["content"].split("\n\n", 1)[0].removeprefix("Task Instruction: ")
    )
    steps = []
    views = []
    for n, messages in enumerate(ordered):
        prefix = (f"Task Instruction: {intent}\n\n" if not n else "") + f"Round {n}\n\n"
        observation = messages[-1]["content"]
        if not observation.startswith(prefix):
            raise ValueError("Unexpected observation sequence")
        state = {"html": observation[len(prefix) :]}
        soup = BeautifulSoup(state["html"], "html.parser")
        text = " ".join(soup.stripped_strings)
        if re.search(r"\b0\d{8}\b", text):
            raise ValueError("Order evidence needs manual review")
        if (
            "Dashboard" in text
            and "Save Config" not in text
            and ("Advanced Reporting" in text or "Enable Charts" in text)
        ):
            views.append("dashboard settings" if n else "dashboard")
        elif "Save Config" in text and ("Scope:" in text or "Configuration" in text):
            views.append("configuration")
        else:
            raise ValueError(f"Unclassified observation {n}")
        if n < len(receipts):
            raw = ordered[n + 1][-2]
            if raw["role"] != "assistant":
                raise ValueError("Missing assistant turn")
            step = dict(state=state, raw=raw, **receipts[n])
            steps.append(step)
    trace = {
        "task_id": 125,
        "intent": intent,
        "steps": steps,
        "final_state": state,
        "stop": CONTEXT_STOP,
        "views": views,
        "rebuilt": True,
        "model_answer": "",
    }
    replay(trace)
    if any(r[1:-1] != ordered[-1][1 : len(r) - 1] for r in ordered):
        raise ValueError("Inconsistent message prefix")
    return trace
