"""Apply two independent providers to the exact saved semantic grading prompts."""

import argparse
import json
import os
import sys
import time
from pathlib import Path

PRIMARY = "claude-opus-4-6"
SECONDARY = "gemini-3.1-flash-lite"
API_VERSION = "2023-06-01"
CLAUDE_SETTINGS = {
    "temperature": 0,
    "max_tokens": 768,
    "thinking": {"type": "disabled"},
}
GEMINI_SETTINGS = {"temperature": 0.0, "topP": 1.0, "maxOutputTokens": 768}
LABELS = {"correct", "incorrect", "partially correct"}


def validate(messages):
    if [m["role"] for m in messages] != ["system", "user"]:
        raise ValueError("Expected the original grading messages")
    if not all(isinstance(m["content"], str) for m in messages):
        raise ValueError("Non-text grading prompt")


def api_transport(provider, key):
    import requests

    if provider == "primary":
        url = "https://api.anthropic.com/v1/messages"
        headers = {"x-api-key": key, "anthropic-version": API_VERSION}
    elif provider == "secondary":
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{SECONDARY}:generateContent"
        headers = {"x-goog-api-key": key}
    else:
        raise ValueError("Unknown provider")

    def send(payload):
        response = requests.post(
            url, headers=headers, json=payload, timeout=90, allow_redirects=False
        )
        response.raise_for_status()
        return response.json()

    return send


def grade(messages, provider, send):
    validate(messages)
    system, question = [m["content"] for m in messages]
    if provider == "primary":
        payload = {
            "model": PRIMARY,
            "system": system,
            "messages": [{"role": "user", "content": question}],
            **CLAUDE_SETTINGS,
        }
        data = send(payload)
        if data["model"] != PRIMARY or data["stop_reason"] != "end_turn":
            raise ValueError("Unexpected primary model or unfinished decision")
        text = "".join(x["text"] for x in data["content"] if x["type"] == "text")
        decision = {
            "model": PRIMARY,
            "version": data["model"],
            "api_version": API_VERSION,
            "settings": CLAUDE_SETTINGS,
            "response": text,
            "input_tokens": data["usage"]["input_tokens"],
            "output_tokens": data["usage"]["output_tokens"],
        }
    elif provider == "secondary":
        payload = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": question}]}],
            "generationConfig": GEMINI_SETTINGS,
        }
        data = send(payload)
        candidate = data["candidates"][0]
        if candidate["finishReason"] != "STOP":
            raise ValueError("Unfinished secondary decision")
        text = "".join(
            p["text"] for p in candidate["content"]["parts"] if not p.get("thought")
        )
        usage = data["usageMetadata"]
        decision = {
            "model": SECONDARY,
            "version": data["modelVersion"],
            "settings": GEMINI_SETTINGS,
            "response": text,
            "input_tokens": usage["promptTokenCount"],
            "output_tokens": usage["totalTokenCount"] - usage["promptTokenCount"],
        }
    else:
        raise ValueError("Unknown provider")
    if text.strip().lower() not in LABELS:
        raise ValueError(f"Unresolved judgement: {text!r}")
    return decision


def record(episode, provider, decision):
    if provider in episode.get("judges", {}):
        raise ValueError("Verdict already stored")
    episode.setdefault("judges", {})[provider] = decision
    if provider == "primary":
        episode["score"] = episode["rule_factor"] * int(
            decision["response"].strip().lower() == "correct"
        )


def grade_folder(folder, provider, send):
    for path in sorted(folder.glob("[0-9][0-9][0-9].json")):
        episode = json.loads(path.read_text())
        if not episode["judge_messages"] or provider in episode.get("judges", {}):
            continue
        (messages,) = episode["judge_messages"]
        decision = grade(messages, provider, send)
        record(episode, provider, decision)
        part = path.with_suffix(".partial")
        part.write_text(json.dumps(episode, ensure_ascii=False, indent=2) + "\n")
        part.replace(path)
        print(path.name, decision["version"], decision["response"].strip(), flush=True)
        time.sleep(15 if provider == "secondary" else 2)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--judge", choices=["primary", "secondary"], required=True)
    args = parser.parse_args()
    name = "ANTHROPIC_API_KEY" if args.judge == "primary" else "GEMINI_API_KEY"
    key = os.environ.get(name) or (
        "" if sys.stdin.isatty() else sys.stdin.readline().strip()
    )
    if not key:
        raise ValueError("Supply the API key via the environment or stdin")
    grade_folder(args.folder, args.judge, api_transport(args.judge, key))


if __name__ == "__main__":
    main()
