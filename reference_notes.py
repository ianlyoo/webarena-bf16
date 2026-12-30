"""Post hoc evidence on tasks with a literal N/A answer reference."""

from urllib.parse import urlsplit


def normalized(text):
    return " ".join(text.casefold().split())


def notes(group, arm, seed, tasks, urls):
    """Document which reference notes reach the grader and which sites appear."""
    names = {urlsplit(url).netloc: site.lower() for site, url in urls.items()}
    for i, episode in sorted(group.items()):
        spec = tasks[i]["eval"]
        if (spec["reference_answers"] or {}).get("fuzzy_match") != ["N/A"]:
            continue
        (messages,) = episode["judge_messages"]
        message = "\n".join(m["content"] for m in messages)
        if "reference answer: N/A" not in message.splitlines():
            raise ValueError("Judge did not receive the expected reference")
        note = (spec.get("string_note") or "").strip()
        views = [s["state"] for s in episode["steps"]] + [episode["final_state"]]
        observed = {names.get(urlsplit(v["url"]).netloc) for v in views}
        observed.discard(None)
        yield dict(
            lite_id=i, arm=arm, seed=seed, credit=episode["score"],
            reference_note=note,
            note_in_judge_prompt=int(normalized(note) in normalized(message)) if note else "",
            sites=" ".join(sorted(tasks[i]["sites"])),
            observed_sites=" ".join(sorted(observed)),
        )
