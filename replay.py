"""Rebuild and check the submitted messages. Do not contact the model."""

import argparse
import hashlib
import json
import re
from pathlib import Path

INTRO = Path(__file__).with_name("webrl-intro.txt").read_text()

CONTEXT_STOP = "Input exceeds context"


def context_error(status, message, submitted):
    """Record only an explicit server refusal for an oversized input."""
    if (
        status != 400
        or not isinstance(message, str)
        or "context" not in message.lower()
        or "token" not in message.lower()
    ):
        raise ValueError("Unexpected server error")
    counts = [int(n) for n in re.findall(r"\b\d+\b", message)]
    if len(counts) < 2 or counts[0] != 32768 or counts[1] < counts[0]:
        raise ValueError("Missing evidence of an oversized input")
    return dict(status=status, limit=counts[0], reported_tokens=counts[1],
                messages_sha256=submitted, message=message)


def check_context(episode):
    record = episode.get("context_error")
    if record is None:
        return False
    if (episode["stop"] != CONTEXT_STOP or episode["model_answer"]
            or episode["runner_notice"] != "Early stop: " + CONTEXT_STOP
            or record != context_error(record["status"], record["message"],
                                        record["messages_sha256"])):
        raise ValueError("Context error disagrees with terminal record")
    last = dict(state=episode["final_state"], messages_sha256=record["messages_sha256"],
                raw={"content": None})
    # Verify the unserved observation separately. It produced no action or usage.
    list(decision_messages(dict(episode, steps=[*episode["steps"], last])))
    return True


def digest(messages):
    data = json.dumps(
        messages,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def decision_messages(episode):
    intent = episode["intent"]
    turns = [dict(role="system", content=INTRO)]
    for index, step in enumerate(episode["steps"]):
        n = index + 1
        prefix = (
            f"Task Instruction: {intent}\n\n" if index == 0 else ""
        ) + f"Round {index}\n\n"
        html = step["state"]["html"]
        messages = turns + [dict(role="user", content=prefix + html)]
        if digest(messages) != step["messages_sha256"]:
            raise ValueError(
                f"Input mismatch at task {episode['task_id']} decision {n}"
            )
        reply = step["raw"]["content"] or ""
        yield messages
        turns.extend(
            [
                dict(role="user", content=prefix + "** Simplified html **"),
                dict(role="assistant", content=reply),
            ]
        )


def replay(episode, cue=None):
    matches, previous, commands, seen = [], [], [], []
    for n, messages in enumerate(decision_messages(episode), 1):
        step = episode["steps"][n - 1]
        html = step["state"]["html"]
        reply = step["raw"]["content"] or ""
        if cue:
            matches.append(
                dict(
                    decision=n,
                    task=cue in episode["intent"],
                    system=cue in INTRO,
                    current_html=cue in html,
                    prior_replies=previous.copy(),
                    prior_literal_commands=commands.copy(),
                    earlier_html_only_for_comparison=seen.copy(),
                    in_messages=any(cue in m["content"] for m in messages),
                )
            )
            if cue in reply:
                previous.append(n)
                command = step.get("command") or ""
                if cue in command and command in reply:
                    commands.append(n)
            if cue in html:
                seen.append(n)
    return matches


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("episode", type=Path)
    parser.add_argument("--cue")
    args = parser.parse_args()
    episode = json.loads(args.episode.read_text())
    matches = replay(episode, args.cue)
    print("Verified", len(episode["steps"]), "message digests")
    for row in matches:
        print(json.dumps(row))
