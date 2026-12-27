"""Join a model decision to the observable state transition, without a score."""

import argparse
import json
from pathlib import Path


def transition(episode, number):
    steps = episode["steps"]
    if not 1 <= number <= len(steps):
        raise ValueError("Decision numbers start at 1 and end with the last model turn")
    step = steps[number - 1]
    if number < len(steps):
        after = steps[number]["state"]
    elif step["action"] == "STOP":
        after = None
    else:
        after = episode["final_state"]
    return {
        "id": episode["task_id"],
        "intent": episode["intent"],
        "decision": number,
        "before": step["state"],
        "reply": step["raw"],
        "command": step["command"],
        "action": step["action"],
        "element": step["element"],
        "parse_error": step["parse_error"],
        "execution_error": step.get("execution_error"),
        "after": after,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("episode", type=Path)
    parser.add_argument("decision", type=int)
    args = parser.parse_args()
    episode = json.loads(args.episode.read_text())
    print(json.dumps(transition(episode, args.decision), indent=2, ensure_ascii=False))
