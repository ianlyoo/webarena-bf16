"""Post hoc checks of repeated responses and the views that followed them."""

from bs4 import BeautifulSoup


def text(state):
    strings = BeautifulSoup(state["html"], "html.parser").stripped_strings
    return " ".join(" ".join(strings).split())


def click_spacing(group, arm, seed):
    """First nonterminal five-click window varying only in wrapper spacing."""
    tag = "</answer>"
    for i, e in sorted(group.items()):
        steps = e["steps"]
        for end in range(5, len(steps)):
            window = steps[end - 5:end]
            if any(s["action"] != "CLICK" or s["parse_error"] for s in window):
                continue
            if len({s["command"] for s in window}) != 1:
                continue
            replies = {s["raw"]["content"] or "" for s in window}
            if len(replies) != 2:
                continue
            short, long = sorted(replies, key=len)
            body = short.removesuffix(tag)
            if not short.endswith(tag) or not body.endswith(")") or long != body + " " + tag:
                continue
            states = [s["state"] for s in steps[end - 5:end + 1]]
            yield dict(
                lite_id=i, arm=arm, seed=seed, credit=e["score"], first_end=end,
                decisions=len(steps), one_url=int(len({s["url"] for s in states}) == 1),
                distinct_texts=len({text(s) for s in states}),
            )
            break


def repeated_views(group, arm, seed):
    for i, e in sorted(group.items()):
        if e["stop"] != "Same action for 5 times":
            continue
        tail = e["steps"][-5:]
        if len(tail) != 5 or len({s["raw"]["content"] or "" for s in tail}) != 1:
            raise ValueError("Expected five identical action responses")
        states = [s["state"] for s in tail] + [e["final_state"]]
        views = list(map(text, states))
        yield dict(
            lite_id=i, arm=arm, seed=seed, credit=e["score"],
            action=tail[-1]["action"],
            one_url=int(len({s["url"] for s in states}) == 1),
            distinct_texts=len(set(views)),
            text_changes=sum(a != b for a, b in zip(views, views[1:])),
            last_text_changed=int(views[-1] != views[-2]),
        )


def repeated_typing(group, arm, seed):
    """Inspect the input preceding each action in a terminal typing loop."""
    import ast

    for i, e in sorted(group.items()):
        if e["stop"] != "Same action for 5 times" or e["steps"][-1]["action"] != "TYPE":
            continue
        end = len(e["steps"])
        window = e["steps"][-5:]
        if len(window) != 5 or len({s["command"] for s in window}) != 1:
            raise ValueError("Changed commands in a repeated typing window")
        call = ast.parse(window[0]["command"], mode="eval").body
        if not isinstance(call, ast.Call):
            raise ValueError("Missing command arguments")
        argument, = (ast.literal_eval(k.value) for k in call.keywords if k.arg == "argument")
        if not isinstance(argument, str) or not argument:
            raise ValueError("Missing literal text for typing")
        for j, s in enumerate(window, end - 4):
            if s["action"] != "TYPE" or s["parse_error"]:
                raise ValueError("Inconsistent typing action")
            page = BeautifulSoup(s["state"]["html"], "html.parser")
            fields = page.find_all(id=s["element"])
            if len(fields) != 1 or fields[0].name != "input":
                raise ValueError("Ambiguous input field")
            field = fields[0]
            yield dict(
                lite_id=i, arm=arm, seed=seed, credit=e["score"], decision=j,
                element=s["element"], input_type=field.get("type", "text"),
                live_match=int(field.get("data-value") == argument),
                value_present=int(field.has_attr("value")),
                value_matches=int(field.get("value") == argument),
                execution_error=int(bool(s["execution_error"])),
            )
