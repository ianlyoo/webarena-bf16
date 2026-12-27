"""Rebuild and check the submitted messages. Do not contact the model."""

import argparse
import hashlib
import json
from pathlib import Path

INTRO = Path(__file__).with_name("webrl-intro.txt").read_text()


def digest(messages):
    data = json.dumps(
        messages,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def replay(episode, cue=None):
    intent = episode["intent"]
    turns = [dict(role="system", content=INTRO)]
    matches, previous, commands, seen = [], [], [], []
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
        if cue:
            matches.append(
                dict(
                    decision=n,
                    task=cue in intent,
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
        turns.extend(
            [
                dict(role="user", content=prefix + "** Simplified html **"),
                dict(role="assistant", content=reply),
            ]
        )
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
