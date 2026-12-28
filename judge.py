"""Grade recorded prompts independently, saving each request and returned verdict."""

import argparse
import hashlib
import json
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

PRIMARY = "claude-opus-5-6"
SECONDARY = "gemini-3.1-flash-lite"
API_VERSION = "2023-06-01"
CALLS = {"primary": 3, "secondary": 1}
CLAUDE_SETTINGS = {
    "max_tokens": 4096,
    "thinking": {"type": "adaptive"},
    "output_config": {"effort": "low"},
}
GEMINI_SETTINGS = {"temperature": 0.0, "topP": 1.0, "maxOutputTokens": 768}
LABELS = {"correct", "incorrect", "partially correct"}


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
        try:
            response = requests.post(
                url, headers=headers, json=payload, timeout=90, allow_redirects=False
            )
        except requests.Timeout as exc:
            raise TimeoutError from exc
        except requests.ConnectionError as exc:
            raise ConnectionError from exc
        response.raise_for_status()
        return response.json()

    return send


def prompt_digest(messages):
    canonical = json.dumps(
        messages, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def request_body(messages, provider):
    if [m["role"] for m in messages] != ["system", "user"]:
        raise ValueError("Expected the original grading messages")
    system, question = [m["content"] for m in messages]
    if not isinstance(system, str) or not isinstance(question, str):
        raise TypeError("Non-text grading prompt")
    if provider == "primary":
        return {
            "model": PRIMARY,
            "system": system,
            "messages": [{"role": "user", "content": question}],
            **CLAUDE_SETTINGS,
        }
    if provider == "secondary":
        return {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": question}]}],
            "generationConfig": GEMINI_SETTINGS,
        }
    raise ValueError("Unknown provider")


def failure(call, provider):
    if call.get("transport_error"):
        if call["transport_error"] not in ("timeout", "connection_error") or any(
            call.get(k)
            for k in ("http_status", "model", "stop_reason", "response", "usage")
        ):
            raise ValueError("Inconsistent transport failure")
        return call["transport_error"]
    if call.get("http_status"):
        return "http_error"
    if provider == "primary" and call["model"] != PRIMARY:
        return "model_mismatch"
    if call["stop_reason"] != ("end_turn" if provider == "primary" else "STOP"):
        return str(call["stop_reason"] or "no_completion")
    if call["response"].strip().lower() not in LABELS:
        return "unparsable"
    return None


def grade(messages, provider, send):
    body = request_body(messages, provider)
    call = {
        "started_utc": datetime.now(UTC).isoformat(),
        "request": body,
        "request_model": PRIMARY if provider == "primary" else SECONDARY,
        "api_version": API_VERSION if provider == "primary" else "v1beta",
        "prompt_sha256": prompt_digest(messages),
    }
    try:
        data = send(body)
    except (TimeoutError, ConnectionError) as exc:
        call.update(
            transport_error="timeout"
            if isinstance(exc, TimeoutError)
            else "connection_error",
            model=None,
            stop_reason=None,
            usage=None,
            response="",
        )
    except Exception as exc:
        status = getattr(exc, "status", None) or getattr(
            getattr(exc, "response", None), "status_code", None
        )
        if not isinstance(status, int):
            raise
        call.update(
            http_status=status, model=None, stop_reason=None, usage=None, response=""
        )
    else:
        if provider == "primary":
            call.update(
                model=data.get("model"),
                stop_reason=data.get("stop_reason"),
                usage=data.get("usage"),
                response="".join(
                    x["text"] for x in data.get("content", []) if x["type"] == "text"
                ),
            )
        else:
            candidate = next(iter(data.get("candidates", [])), {})
            call.update(
                model=data.get("modelVersion"),
                stop_reason=candidate.get("finishReason"),
                usage=data.get("usageMetadata"),
                response="".join(
                    p.get("text", "")
                    for p in candidate.get("content", {}).get("parts", [])
                    if not p.get("thought")
                ),
            )
    call["failure"] = failure(call, provider)
    return call


def votes(log):
    return [x["response"].strip().lower() for x in log if x["failure"] is None]


def record(episode, provider, decision):
    log = episode.setdefault("judges", {}).setdefault(provider, [])
    if len(votes(log)) >= CALLS[provider]:
        raise ValueError("Verdict already stored")
    log.append(decision)
    valid = votes(log)
    if provider == "primary" and len(valid) == CALLS[provider]:
        episode["score"] = episode["rule_factor"] * int(valid.count("correct") >= 2)


def grade_folder(folder, provider, send):
    for path in sorted(folder.glob("[0-9][0-9][0-9].json")):
        episode = json.loads(path.read_text())
        if not episode["judge_messages"]:
            continue
        (messages,) = episode["judge_messages"]
        existing = episode.get("judges", {}).get(provider, [])
        if len(votes(existing)) > CALLS[provider] or any(
            v["prompt_sha256"] != prompt_digest(messages)
            or v["request"] != request_body(messages, provider)
            or v["failure"] != failure(v, provider)
            for v in existing
        ):
            raise ValueError("Inconsistent saved calls")
        failures = 0
        while len(votes(episode.get("judges", {}).get(provider, []))) < CALLS[provider]:
            call = grade(messages, provider, send)
            record(episode, provider, call)
            part = path.with_suffix(".partial")
            part.write_text(json.dumps(episode, ensure_ascii=False, indent=2) + "\n")
            part.replace(path)
            print(
                path.name,
                call["model"],
                call["failure"] or call["response"].strip(),
                flush=True,
            )
            if call["failure"]:
                failures += 1
                if failures >= 3 or call.get("http_status") in (
                    400,
                    401,
                    403,
                    404,
                    429,
                ):
                    raise RuntimeError(
                        f"Unresolved call on {path.name}. Inspect the saved log and resume."
                    )
            time.sleep(15 if provider == "secondary" else 2)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--judge", choices=list(CALLS), required=True)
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
