"""Run a single text-only WebArena-Lite episode with the released WebAgent-R1 components."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import requests
from prepare import DEST, ROOT, REV
from protocol import params
from replay import CONTEXT_STOP, context_error, digest
from serve import REVISION as WEIGHTS

URLS = {
    k: "http://localhost:" + p
    for k, p in {
        "SHOPPING": "8082",
        "SHOPPING_ADMIN": "8083/admin",
        "REDDIT": "8080",
        "GITLAB": "9001",
        "MAP": "9003",
        "HOMEPAGE": "8077",
        "WIKIPEDIA": "8087/wikipedia_en_all_maxi_2022-05/A/User:The_other_Kiwix_guy/Landing",
    }.items()
}
os.environ.update(
    URLS, DATASET="webarena", NLTK_DATA=str(ROOT / ".cache/nltk"), MPLBACKEND="Agg"
)
sys.path.insert(0, str(DEST))
from released import WebRLChatPromptConstructor, early_stop
from browser_env import (
    ScriptBrowserEnv,
    ActionTypes,
    ActionParsingError,
    create_none_action,
    create_stop_action,
)
from browser_env.actions import create_webrl_id_based_action
from browser_env.auto_login import renew_comb, get_site_comb_from_filepath
from evaluation_harness import evaluator_router, helper_functions
from beartype.roar import BeartypeCallHintViolation

raw = (DEST / "config_files/wa/test_webarena_lite.raw.json").read_text()
for name, url in URLS.items():
    raw = raw.replace(f"__{name}__", url)
tasks = {t["task_id"]: t for t in json.loads(raw)}

# The released page evaluator requires a list, even for a single literal.
for task in tasks.values():
    for target in task["eval"]["program_html"] or []:
        required = target["required_contents"]
        if isinstance(required.get("must_include"), str):
            required["must_include"] = [required["must_include"]]


def group(task):
    spec = task["eval"]
    if "fuzzy_match" in (spec["reference_answers"] or {}):
        return "answer"
    if any("fuzzy_match" in p["required_contents"] for p in spec["program_html"] or []):
        return "page"
    return "rules"


def prompt():
    cfg = SimpleNamespace(
        gen_config={"max_obs_length": 0}, provider="openai", mode="chat"
    )
    return WebRLChatPromptConstructor(
        DEST / "agent/prompts/jsons/p_webrl_chat_think.json", cfg, None
    )


def parse(template, text):
    # An unclosed answer tag otherwise synthesizes exit(message="N/A"), which can earn credit.
    if "<answer>" in text and not re.search("<answer>.*?</answer>", text, re.S):
        return create_none_action(), None, "incomplete tag"
    command = template.extract_action(text)
    try:
        return create_webrl_id_based_action(command), command, None
    except (
        ActionParsingError,
        KeyError,
        TypeError,
        AttributeError,
        ValueError,
        BeartypeCallHintViolation,
    ) as exc:
        return create_none_action(), command, type(exc).__name__


# Consistently alias the sandbox feed value in prompts, stored traces and the reference.
# No browser cookie, session file, or private account is provided to the model.
FEED_VALUE = tasks[63]["eval"]["reference_answers"]["must_include"][0]


def safe(text):
    text = text.replace(FEED_VALUE, "sandboxFeedValue7342")
    text = re.sub(
        r"(?i)([?&](?:feed_token|private_token|rss_token)=)(?!sandboxFeedValue7342)[^&\s\"'<>]+",
        r"\1[removed]",
        text,
    )
    text = re.sub(r"(/key/)[a-zA-Z0-9_-]{16,}", r"\1[removed]", text)
    text = re.sub(
        r"(?i)((?:form_key|authenticity_token|csrf_token|access_token)=)[^\s&\"'<>]+",
        r"\1[removed]",
        text,
    )
    text = re.sub(
        r'(?i)<input\b[^>]*(?:type="(?:password|hidden)"|name="(?:form_key|authenticity_token)")[^>]*>',
        "<input>",
        text,
    )
    return text


def restrict(route):
    if urlsplit(route.request.url).netloc in {
        urlsplit(v).netloc for v in URLS.values()
    }:
        route.continue_()
    else:
        route.abort()


def evaluate(env, trajectory, path):
    # Factor the binary score into the product of local checks and a deferred semantic judgement.
    # Capture the exact messages at the provider boundary. No grader decision is imputed.
    pending = []

    def defer(messages, **kwargs):
        pending.append([{**msg, "content": safe(msg["content"])} for msg in messages])
        return "correct"

    helper_functions.generate_from_openai_chat_completion = defer
    # Chromium exposes its error document to selectors but forbids loading its URL.
    # Keep the release URL check and run the locator on that same document.
    if getattr(env.page, "url", None) == "chrome-error://chromewebdata/":
        cfg = json.loads(Path(path).read_text())
        for target in cfg["eval"]["program_html"] or []:
            if (
                target["url"] == "func:reddit_get_post_url('__last_url__')"
                and helper_functions.reddit_get_post_url(env.page.url) == env.page.url
            ):
                target["url"] = "last"
                path = Path(path).with_name("current-document.json")
                path.write_text(json.dumps(cfg))
    scorer = evaluator_router(path)
    evidence = []
    for part in scorer.evaluators:
        part.evidence = evidence
    factor = scorer(trajectory=trajectory, config_file=path, page=env.page)
    assert factor in (0, 1) and len(pending) <= 1
    return dict(
        rule_factor=int(factor),
        judge_messages=pending,
        page_evidence=[safe(v) if isinstance(v, str) else v for v in evidence],
        score=None if pending else int(factor),
    )


def episode(task, endpoint, settings, folder, fixture=False, checkpoint=None):
    template = prompt()
    env = ScriptBrowserEnv(
        observation_type="webrl",
        current_viewport_only=True,
        viewport_size={"width": 1280, "height": 720},
        sleep_after_execution=3.0,
    )
    env.site_route = restrict
    start = time.monotonic()
    cfg = dict(task)
    login_sites = []
    if cfg["storage_state"]:
        login_sites = get_site_comb_from_filepath(cfg["storage_state"])
        renew_comb(login_sites, str(folder))
        cfg["storage_state"] = str(folder / Path(cfg["storage_state"]).name)
    path = folder / "task.json"
    path.write_text(json.dumps(cfg).replace(FEED_VALUE, "sandboxFeedValue7342"))
    result = dict(
        kind="fixture" if fixture else "episode",
        task_id=task["task_id"],
        old_task_id=task["old_task_id"],
        sites=task["sites"],
        intent=task["intent"],
        group=group(task),
        start_url=task["start_url"],
        harness=REV,
        weights=None if fixture else WEIGHTS,
        settings=settings,
        steps=[],
    )
    trajectory, history = [], []
    try:
        if env.reset_finished or cfg["require_reset"]:
            raise ValueError("Expected a fresh WebArena-Lite browser environment")
        obs, info = env.reset(options={"config_file": str(path)})
        result["reset_s"] = time.monotonic() - start
        result["reset"] = dict(
            at_utc=datetime.now(timezone.utc).isoformat(),
            browser_version=env.browser.version,
            contexts=len(env.browser.contexts),
            pages=len(env.context.pages),
            login_attempts=login_sites,
            site_reset_requested=cfg["require_reset"],
            initial_html_sha256=hashlib.sha256(safe(obs["text"]).encode()).hexdigest(),
        )
        while True:
            state = {"url": safe(env.page.url), "html": safe(obs["text"])}
            trajectory.append({"observation": {"text": state["html"]}, "info": info})
            stop, reason = early_stop(
                trajectory, 30, {"parsing_failure": 5, "repeating_action": 5}, history
            )
            if stop:
                trajectory.append(create_stop_action("Early stop: " + reason))
                result["stop"] = reason
                break
            messages = template.construct(
                trajectory, task["intent"], {"action_history": ["None", *history]}
            )
            body = dict(settings, messages=messages)
            submitted = digest(body["messages"])
            then = time.monotonic()
            if endpoint == "stdio":
                print("REQUEST " + json.dumps(body), flush=True)
                reply = json.loads(input())
            else:
                response = requests.post(
                    endpoint + "/chat/completions", json=body, timeout=180
                )
                if response.status_code != 400:
                    response.raise_for_status()
                reply = response.json()
                if response.status_code == 400:
                    reply = {"http_status": 400, "error": reply["error"]}
            if "http_status" in reply:
                result["context_error"] = context_error(
                    reply["http_status"], reply["error"]["message"], submitted
                )
                reason = CONTEXT_STOP
                trajectory.append(create_stop_action("Early stop: " + reason))
                result["stop"] = reason
                break
            latency = time.monotonic() - then
            choice = reply["choices"][0]
            content = choice["message"]["content"] or ""
            action, command, err = parse(template, content)
            action["raw_prediction"] = content
            trajectory.append(action)
            history.append(content)
            step = dict(
                state=state,
                messages_sha256=submitted,
                raw=choice["message"],
                command=command,
                parse_error=err,
                action=action["action_type"].name,
                element=action["element_id"],
                finish=choice["finish_reason"],
                usage=reply["usage"],
                request_s=latency,
            )
            result["steps"].append(step)
            if action["action_type"] == ActionTypes.STOP:
                result["stop"] = "exit"
                break
            then = time.monotonic()
            obs, _, _, _, info = env.step(action)
            step.update(
                browser_s=time.monotonic() - then,
                execution_error=safe(info["fail_error"]),
            )
        result["final_state"] = state
        result["model_answer"] = safe(action["answer"]) if result["stop"] == "exit" else ""
        result["runner_notice"] = "" if result["stop"] == "exit" else "Early stop: " + reason
        if checkpoint is not None:
            checkpoint.write_text(
                json.dumps(result, ensure_ascii=False, indent=2) + "\n"
            )
        result.update(evaluate(env, trajectory, path))
        result["wall_s"] = time.monotonic() - start
        return result
    finally:
        # Shut down routed pages before the release tears down Playwright's event loop.
        try:
            if env.reset_finished:
                env.context.close()
                env.browser.close()
        finally:
            env.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("id", type=int, choices=list(tasks), metavar="ID")
    parser.add_argument("--endpoint", default="http://127.0.0.1:8000/v1")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--thinking", action="store_true")
    parser.add_argument("--greedy", action="store_true")
    parser.add_argument(
        "--server-sha256", help="SHA-256 of the validated server record"
    )
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    output = args.out / f"{args.id:03d}.json"
    if output.exists():
        raise SystemExit("Episode already recorded")
    output.parent.mkdir(parents=True, exist_ok=True)
    part = output.with_suffix(".partial")
    with tempfile.TemporaryDirectory() as tmp:
        result = episode(
            tasks[args.id],
            args.endpoint,
            params(args.seed, args.thinking, args.greedy),
            Path(tmp),
            checkpoint=part,
        )
    if args.server_sha256:
        result["server_sha256"] = args.server_sha256
    part.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    part.replace(output)
    print(args.id, result["stop"], len(result["steps"]), result["score"])
