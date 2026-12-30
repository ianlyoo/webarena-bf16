"""Find a rejected exit whose sole missing token is the closing parenthesis."""

import ast
import json
from random import Random


def literal_exit(command):
    """Only a single string argument is unambiguous, including a named message."""
    if not command:
        return None
    text = command.strip()
    if not text.startswith("exit") or not text.endswith(("'", '"')):
        return None
    try:
        ast.parse(text, mode="eval")
    except SyntaxError:
        pass
    else:
        return None
    try:
        node = ast.parse(text + ")", mode="eval").body
    except SyntaxError:
        return None
    if not (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "exit"
        and len(node.args) + len(node.keywords) == 1
    ):
        return None
    if node.keywords and node.keywords[0].arg != "message":
        return None
    arg = node.args[0] if node.args else node.keywords[0].value
    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
        return arg.value
    return None


def eligible(episodes, template, parse):
    """Call with the patched parser in the isolated runner. Never use outcome labels."""
    for run, i, episode in episodes:
        if i != episode["task_id"]:
            raise ValueError("Episode identity changed")
        for j, step in enumerate(episode["steps"], 1):
            if not step["parse_error"]:
                continue
            answer = literal_exit(step["command"])
            if answer is None:
                continue
            action, command, err = parse(template, step["raw"]["content"] or "")
            if (
                err
                or command != step["command"]
                or action["action_type"].name != "STOP"
                or action["answer"] != answer
            ):
                raise ValueError(f"Patch could not recover {run} task {i} step {j}")
            yield dict(run=run, lite_id=i, step=j, messages_sha256=step["messages_sha256"])


def membership(root):
    """Require every historical and matched observation before freezing IDs."""
    from matched_runs import ORDER
    from replication import conditions

    for folder, runs in (("replication", conditions()), ("matched", ORDER)):
        for run in runs:
            for i in range(165):
                path = root / folder / run / f"{i:03}.json"
                yield run, i, json.loads(path.read_bytes())


def allocation():
    """Balance which arm runs first across ten pairs of fresh site copies."""
    order = ["shipped", "repaired"] * 5
    Random(116002).shuffle(order)
    for seed, first in enumerate(order, 3101):
        second = "shipped" if first == "repaired" else "repaired"
        for position, condition in enumerate((first, second), 1):
            yield dict(seed=seed, position=position, arm=condition)
