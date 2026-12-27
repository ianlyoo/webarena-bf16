"""Grade captured WebAgent-R1 prompts after collecting trajectories."""

import argparse
import json
from pathlib import Path
import sys
import time
import requests

MODEL = "gemini-3.1-flash-lite"
URL = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"


def grade(messages, key):
    system, question = messages
    assert system["role"] == "system" and question["role"] == "user"
    payload = {
        "systemInstruction": {"parts": [{"text": system["content"]}]},
        "contents": [{"role": "user", "parts": [{"text": question["content"]}]}],
        "generationConfig": {"temperature": 0.0, "topP": 1.0, "maxOutputTokens": 768},
    }
    response = requests.post(
        URL, headers={"x-goog-api-key": key}, json=payload, timeout=90
    )
    response.raise_for_status()
    data = response.json()
    candidate = data["candidates"][0]
    text = "".join(
        p["text"] for p in candidate["content"]["parts"] if not p.get("thought")
    )
    if candidate["finishReason"] != "STOP" or text.strip().lower() not in (
        "correct",
        "incorrect",
        "partially correct",
    ):
        raise ValueError(f"Unresolved judgement: {text!r}")
    return dict(
        model=MODEL,
        version=data["modelVersion"],
        settings=payload["generationConfig"],
        response=text,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    key = sys.stdin.readline().strip()
    if not key:
        raise ValueError("Supply the grading credential on stdin")
    for path in sorted(args.folder.glob("[0-9][0-9][0-9].json")):
        episode = json.loads(path.read_text())
        if episode["score"] is not None:
            continue
        (messages,) = episode["judge_messages"]
        decision = grade(messages, key)
        episode["judge"] = decision
        episode["score"] = episode["rule_factor"] * int(
            decision["response"].strip().lower() == "correct"
        )
        part = path.with_suffix(".partial")
        part.write_text(json.dumps(episode, ensure_ascii=False, indent=2) + "\n")
        part.replace(path)
        print(path.name, decision["version"], decision["response"], flush=True)
        time.sleep(15)


if __name__ == "__main__":
    main()
