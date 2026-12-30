"""Replay termination, answer grading and saved browser evidence offline."""

import csv
import io
import json
import re
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import study
from evaluation_harness.evaluators import StringEvaluator, word_tokenize
from judge import votes
from replay import INTRO


def action_examples(run):
    """Test example strings separately from occurrences in policy trajectories."""
    template = study.prompt()
    examples = INTRO.split("Here are some examples:", 1)[1].split("REMEMBER:", 1)[0]
    commands = {
        "prompt example": re.findall(r"<answer>(.*?)</answer>", examples, re.S),
        "documented form": [
            'do(action="Wait")',
            'do(action="Right Click", element="1")',
            'do(action="Switch Tab", argument="1")',
            "go_backward()",
            "go_forward()",
            "exit()",
        ],
        "comparison": [
            'do(action="Switch Tab", argument=0)',
            'do(action="Switch Tab", argument=1)',
            'do(action="go_backward")',
            'do(action="Go Backward")',
            'do(action="Go Forward")',
            'exit(message="done")',
        ],
    }
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["source", "command", "action", "error", "exact_count", "task_ids"])
    for source, cases in commands.items():
        for case in cases:
            action, command, error = study.parse(template, f"<answer>{case}</answer>")
            if command != case.strip():
                raise ValueError("The parser extracted a different example")
            hits = [
                i
                for i, episode in sorted(run.items())
                for s in episode["steps"]
                if s["command"] == command
            ]
            writer.writerow(
                [
                    source,
                    command,
                    action["action_type"].name,
                    error,
                    len(hits),
                    " ".join(map(str, sorted(set(hits)))),
                ]
            )
    return output.getvalue()


def terminal_event(episode, template):
    """Return the scorer input and the stop at the same prefix with a higher cap."""
    thresholds = {"parsing_failure": 5, "repeating_action": 5}
    history, trajectory = [], [{}]
    for step in episode["steps"]:
        content = step["raw"]["content"] or ""
        action, command, error = study.parse(template, content)
        if (action["action_type"].name, command, error, action["element_id"]) != (
            step["action"],
            step["command"],
            step["parse_error"],
            step["element"],
        ):
            raise ValueError("Action replay differs from the browser record")
        history.append(content)
        trajectory.append(action)
        if action["action_type"] == study.ActionTypes.STOP:
            reason = alternative = "exit"
            break
        trajectory.append({})
        stop, reason = study.early_stop(trajectory, 30, thresholds, history)
        if stop:
            action = study.create_stop_action("Early stop: " + reason)
            # The release tests the cap before the other forced-stop rules.
            halted, other = study.early_stop(trajectory, 31, thresholds, history)
            alternative = other if halted else None
            break
    else:
        from replay import CONTEXT_STOP, check_context
        if not check_context(episode):
            raise ValueError("Incomplete trajectory")
        reason = alternative = CONTEXT_STOP
        action = study.create_stop_action("Early stop: " + reason)
    if len(history) != len(episode["steps"]) or reason != episode["stop"]:
        raise ValueError("Terminal event differs from the browser record")
    return action, alternative


def spacing_check(episode, template):
    """Find the first stable five-action window where one space changes the stop."""
    steps = episode["steps"]
    thresholds = {"parsing_failure": 5, "repeating_action": 5}
    for end in range(5, len(steps)):
        window = steps[end - 5 : end]
        first = window[0]
        if first["action"] in ("NONE", "STOP") or any(
            s["state"] != first["state"] or s["command"] != first["command"]
            for s in window
        ):
            continue
        raw = [s["raw"]["content"] or "" for s in window]
        normalized = [re.sub(r" (?=</answer>\Z)", "", text) for text in raw]
        if len(set(raw)) != 2 or len(set(normalized)) != 1:
            continue
        action, command, error = study.parse(template, normalized[0])
        if (
            error
            or command != first["command"]
            or action["action_type"].name != first["action"]
        ):
            raise ValueError("Spacing edit changed the parsed action")
        trajectory = [{}]
        for step in steps[:end]:
            parsed, _, _ = study.parse(template, step["raw"]["content"] or "")
            trajectory.extend([parsed, {}])
        prefix = [s["raw"]["content"] or "" for s in steps[: end - 5]]
        actual = study.early_stop(trajectory, 30, thresholds, prefix + raw)
        edited = study.early_stop(trajectory, 30, thresholds, prefix + normalized)
        if actual[0] or edited != (True, "Same action for 5 times"):
            raise ValueError("Unexpected repetition decision")
        return dict(
            first=end - 4,
            last=end,
            command=command,
            spaces=[int(a != b) for a, b in zip(raw, normalized)],
            later_decisions=len(steps) - end,
            observed_stop=episode["stop"],
            observed_score=episode["score"],
        )


def parser_report(run):
    """Replay terminal decisions and count literal Wait rejections."""
    template = study.prompt()
    if 'use "Wait" action' not in INTRO:
        raise ValueError("Unexpected action instructions")
    errors, stops, capped, spacing, exits = [], {}, [], [], []
    for i, episode in sorted(run.items()):
        _, alternative = terminal_event(episode, template)
        if match := spacing_check(episode, template):
            spacing.append(dict(task_id=i, **match))
        reason = episode["stop"]
        group = stops.setdefault(reason, {"pass_ids": [], "fail_ids": []})
        group["pass_ids" if episode["score"] else "fail_ids"].append(i)
        if reason == "Reach max steps 30":
            capped.append(
                dict(task_id=i, score=episode["score"], stop_with_cap_31=alternative)
            )
        elif alternative != reason:
            raise ValueError("Changing the cap changed a non-limit stop")
        steps = episode["steps"]
        for n, step in enumerate(steps, 1):
            if step["parse_error"] is None:
                continue
            command = step["command"] or ""
            if command.startswith("exit("):
                # Edit the extracted string once. The original remains the only
                # input to termination, scoring and subsequent policy requests.
                edited = command + ")"
                result, parsed, error = study.parse(template, edited)
                exits.append(
                    dict(
                        task_id=i,
                        decision=n,
                        finish=step["finish"],
                        accepted_with_closing_parenthesis=(
                            parsed == edited
                            and error is None
                            and result["action_type"] == study.ActionTypes.STOP
                        ),
                    )
                )
            following = steps[n] if n < len(steps) else None
            errors.append(
                dict(
                    task_id=i,
                    decision=n,
                    error=step["parse_error"],
                    command=step["command"],
                    literal_wait=step["command"] == 'do(action="Wait")',
                    next_action=following["action"] if following else None,
                    same_html_on_next_input=(
                        following["state"]["html"] == step["state"]["html"]
                        if following
                        else None
                    ),
                )
            )
    waits = [r for r in errors if r["literal_wait"]]
    eligible = [c for c in capped if c["stop_with_cap_31"] is None]
    return dict(
        stops=stops,
        spacing_checks=spacing,
        spacing_pass_ids=[r["task_id"] for r in spacing if r["observed_score"]],
        spacing_fail_ids=[r["task_id"] for r in spacing if not r["observed_score"]],
        cap_replay=capped,
        rejected_exit_replay=exits,
        can_continue_ids=[c["task_id"] for c in eligible],
        can_continue_failed_ids=[c["task_id"] for c in eligible if not c["score"]],
        decisions=sum(len(e["steps"]) for e in run.values()),
        rejected=len(errors),
        rejected_literal_wait=len(waits),
        wait_ids=sorted({r["task_id"] for r in waits}),
        wait_then_identical_html=sum(
            r["same_html_on_next_input"] is True for r in waits
        ),
        other_rejections=len(errors) - len(waits),
        errors=errors,
    )


def offline_config(task):
    # Skip retrieval only. Keep the original predicates and their order.
    rubric = task["eval"]
    targets = [
        dict(url="last", locator="", required_contents=t["required_contents"])
        for t in rubric.get("program_html") or []
    ]
    return dict(intent=task["intent"], eval=dict(rubric, program_html=targets))


def state_replay(run):
    """Replay URL and page predicates from the inputs saved at grading time."""
    template = study.prompt()
    rows = []
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.object(
            study.helper_functions, "generate_from_openai_chat_completion", create=True
        ),
    ):
        path = Path(tmp) / "task.json"
        for i, episode in sorted(run.items()):
            task = study.tasks[i]
            rubric = task["eval"]
            checks = rubric["eval_types"]
            if not {"url_match", "program_html"}.intersection(checks):
                continue
            path.write_text(json.dumps(offline_config(task)))
            evidence = iter(episode["page_evidence"])

            def content(items=evidence, task_id=i):
                try:
                    return next(items)
                except StopIteration:
                    raise ValueError(
                        f"Missing page evidence for Lite ID {task_id}"
                    ) from None

            page = study.helper_functions.PseudoPage(
                SimpleNamespace(content=content), episode["final_state"]["url"]
            )
            action, _ = terminal_event(episode, template)
            result = study.evaluate(SimpleNamespace(page=page), [action], path)
            for key in ("page_evidence", "rule_factor", "judge_messages"):
                if result[key] != episode[key]:
                    raise ValueError(f"State replay differs on {key} for Lite ID {i}")
            rows.append(
                dict(
                    task_id=i,
                    checks=checks,
                    selected_values=len(result["page_evidence"]),
                    rule_factor=result["rule_factor"],
                    requests=len(result["judge_messages"]),
                )
            )
    return dict(eligible=len(rows), tasks=rows)


def score_answer(path, action):
    # StringEvaluator reads only the final action. No browser state is involved.
    value = study.evaluator_router(path)(
        trajectory=[action], config_file=path, page=None
    )
    if value not in (0, 1):
        raise ValueError("Nonbinary string score")
    return int(value)


def answer_replay(run):
    template = study.prompt()
    rows, forced, changed = [], [], []
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "task.json"
        for i, episode in sorted(run.items()):
            task = study.tasks[i]
            if study.group(task) != "rules" or task["eval"]["eval_types"] != [
                "string_match"
            ]:
                continue
            path.write_text(
                json.dumps(task).replace(study.FEED_VALUE, "sandboxFeedValue7342")
            )
            action, _ = terminal_event(episode, template)
            original = score_answer(path, action)
            if original != episode["rule_factor"] or original != episode["score"]:
                raise ValueError(f"String replay disagrees for Lite ID {i}")
            control = original
            if episode["stop"] != "exit":
                forced.append(i)
                control = score_answer(path, dict(action, answer=""))
                if control != original:
                    changed.append(i)
            rows.append(
                dict(
                    task_id=i,
                    intent=episode["intent"],
                    decisions=len(episode["steps"]),
                    last_reply=episode["steps"][-1]["raw"]["content"],
                    last_command=episode["steps"][-1]["command"],
                    stop=episode["stop"],
                    scorer_input=action["answer"],
                    reference=json.loads(path.read_text())["eval"]["reference_answers"],
                    released_score=original,
                    blank_diagnostic_score=control,
                )
            )
    return dict(eligible=len(rows), forced_ids=forced, changed_ids=changed, tasks=rows)


def word_boundaries(rows):
    """Screen scored exits for whole-word matches missed by the token rule."""
    eligible, matched, failed = [], [], []
    for row in rows:
        refs = row["reference"].get("must_include", [])
        if row["stop"] != "exit" or len(refs) != 1:
            continue
        word = StringEvaluator.clean_answer(refs[0])
        if len(word_tokenize(word)) != 1:
            continue
        i, answer = row["task_id"], row["scorer_input"]
        eligible.append(i)
        hit = re.search(r"(?<!\w)" + re.escape(word) + r"(?!\w)", answer, re.I)
        if not hit:
            continue
        matched.append(i)
        if row["released_score"] == 0:
            edits = punctuation_controls(study.tasks[i], answer, hit, refs[0])
            failed.append(dict(task_id=i, reference=refs[0], variants=edits))
    return dict(eligible_ids=eligible, whole_word_ids=matched, failed_matches=failed)


def punctuation_controls(task, answer, hit, reference):
    """Rescore edits at the first matched span with the same task evaluator."""
    left, right = answer[:hit.start()], answer[hit.end():]
    original = hit.group()
    edits = {"recorded": answer, "reference_case": left + reference + right}
    if left and not left[-1].isspace():
        edits["drop_left"] = left[:-1] + original + right
        edits["space_left"] = left + " " + original + right
    if right and not right[0].isspace():
        edits["drop_right"] = left + original + right[1:]
        edits["space_right"] = left + original + " " + right
    if "drop_left" in edits and "drop_right" in edits:
        edits["drop_both"] = left[:-1] + original + right[1:]

    variants = {}
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "task.json"
        path.write_text(json.dumps(task))
        for key, edited in edits.items():
            tokens = word_tokenize(StringEvaluator.clean_answer(edited))
            variants[key] = dict(
                answer=edited,
                tokens=[token for token in tokens if original.lower() in token],
                score=score_answer(path, study.create_stop_action(edited)),
            )
    if variants["recorded"]["score"] != 0:
        raise ValueError("Failed answer changed grade on replay")
    return variants


def replay_prompt(task, action):
    """Recreate the answer judgement locally, intercepting the provider call."""
    clean = StringEvaluator.clean_answer(action["answer"])
    refs = task["eval"]["reference_answers"]["fuzzy_match"]
    with patch.object(
        study.helper_functions,
        "generate_from_openai_chat_completion",
        create=True,
        return_value="incorrect",
    ) as capture:
        # Discard the placeholder verdict. Only the exact request is used.
        StringEvaluator.fuzzy_match(", ".join(refs), clean, task["intent"])
    capture.assert_called_once()
    messages = capture.call_args.kwargs["messages"]
    return [{**m, "content": study.safe(m["content"])} for m in messages]


def semantic_answers(run):
    """Separate the source of each answer from the reference and votes."""
    template = study.prompt()
    rows = []
    for i, episode in sorted(run.items()):
        task = study.tasks[i]
        if study.group(task) != "answer":
            continue
        action, _ = terminal_event(episode, template)
        if episode["judge_messages"] != [replay_prompt(task, action)]:
            raise ValueError(f"Semantic prompt replay disagrees for Lite ID {i}")
        primary = votes(episode["judges"]["primary"])
        (secondary,) = votes(episode["judges"]["secondary"])
        if len(primary) != 3:
            raise ValueError("Expected three valid primary calls")
        refs = task["eval"]["reference_answers"]["fuzzy_match"]
        rows.append(
            dict(
                task_id=i,
                source="policy" if episode["stop"] == "exit" else "runner",
                stop=episode["stop"],
                decisions=len(episode["steps"]),
                reference_na=refs == ["N/A"],
                answer=action["answer"],
                primary=primary,
                secondary=secondary,
                binary_disagreement=(primary.count("correct") >= 2)
                != (secondary == "correct"),
                rule_factor=episode["rule_factor"],
            )
        )
    groups = []
    for source in ["policy", "runner"]:
        for na in [False, True]:
            group = [
                r for r in rows if r["source"] == source and r["reference_na"] == na
            ]
            groups.append(
                dict(
                    source=source,
                    reference_na=na,
                    n=len(group),
                    ids=[r["task_id"] for r in group],
                    disagreement_ids=[
                        r["task_id"] for r in group if r["binary_disagreement"]
                    ],
                )
            )
    return dict(eligible=len(rows), groups=groups, tasks=rows)
