"""Render one saved-view comparison at a time from the verified trial summaries."""


def paired_result(record):
    result = record["paired"]
    if result is None:
        lo, hi = record["difference_bounds"]
        return (
            "Incomplete pairs preclude the planned test. Assigning all unknown outcomes "
            f"to the two extremes gives a difference from {100 * lo:.1f} to {100 * hi:.1f} percentage points."
        )
    lo, hi = result["ci95"]
    p = result["exact_mcnemar"]
    d = result["difference"]
    cells = {k: len(result[k]) for k in ("both", "neither", "gains", "losses")}
    if sum(cells.values()) != result["pairs"]:
        raise ValueError("Unaccounted seed pairs")
    if lo <= 0 <= hi:
        conclusion = "The interval includes zero and leaves the direction open."
    else:
        direction = "more" if lo > 0 else "less"
        conclusion = f"The requested order opened first {direction} often with the filter cleared on this request."
    return (
        f"The requested order opened first in both trials for {cells['both']} pairs, "
        f"only with the filter cleared for {cells['gains']}, only with it retained for "
        f"{cells['losses']}, and in neither for {cells['neither']}. "
        f"Cleared minus retained was **{100 * d:.1f} percentage points** "
        f"(conservative 95% interval {100 * lo:.1f} to {100 * hi:.1f}, "
        f"two-sided exact McNemar p = {p:.4g}). {conclusion}"
    )


def comparison(group, record):
    task, target = (125, 299) if group == "G3b" else (115, 307)
    reference = f"[trial register](tables/{group}-trials.csv) and [summary](tables/{group}.json)"
    if group == "G3a":
        left, right = record["earlier_clear"], record["arms"]["match"]
        title = "A later check with the requested order already selected"
        intro = (
            f"On Lite {task}, the filter now selected order {target}. These {right['assigned']} seeds "
            "were run later. The earlier cleared trials use the same seeds. Timing and view "
            "differ together, so this comparison is descriptive."
        )
        columns = "Earlier clear | Later matching filter"
    elif group in ("G1", "G3b"):
        left, right = (record["arms"][arm] for arm in ("clear", "retain"))
        title = (
            "Which order opened first?"
            if group == "G1"
            else "A different request on the same site"
        )
        intro = (
            f"Lite {task} asked for a {'tracking update' if task == 115 else 'change of address'} on order {target}. "
            f"We assigned {left['assigned']} seed pairs on this one request. "
            "Each pair used a new copy of the post-cancellation state for each trial, "
            "a fresh login and the same seed in randomized view order. "
            "We retained every assigned start, including trials that never showed an order list."
        )
        columns = "Cleared | Retained on 302"
    else:
        raise ValueError("Unexpected comparison")
    if left["assigned"] != right["assigned"]:
        raise ValueError("Unequal arm sizes")
    lines = [f"### {title}", "", intro, ""]
    if group != "G3a":
        lines.extend([paired_result(record), ""])
    lines.extend([f"| Per trial | {columns} |", "|---|---:|---:|"])

    def row(label, value):
        lines.append(f"| {label} | {value(left)} | {value(right)} |")

    def tally(arm, key):
        x = arm["outcomes"][key]
        return f"{x['yes']}/{x['n']}" if x["n"] else "—"

    def grids(arm):
        return (
            " / ".join(
                f"{', '.join(map(str, item['ids'])) or 'none'} ({item['trials']})"
                for item in arm["first_grid_sets"]
            )
            or "—"
        )

    row("Assigned", lambda a: a["assigned"])
    row("First grid input matched assignment", lambda a: a["view_confirmed"])
    row("No grid in model input", lambda a: a["no_grid_input"])
    row("Grid mismatch reviewed", lambda a: len(a["view_mismatch"]))
    row("IDs in first grid input (trials)", grids)
    row("Requested ID in first grid input", lambda a: tally(a, "target_id_in_grid"))
    row(f"First detail was {target}", lambda a: tally(a, "target_first"))
    row("First detail was 302", lambda a: a["first_302"])
    row("First detail was neither of these orders", lambda a: a["first_other"])
    row("No detail", lambda a: tally(a, "none_opened"))
    row("Unknown first outcome", lambda a: len(a["missing"]))
    for key, label in [
        ("opened_302", "Opened 302 at any point"),
        ("any_wrong_open", "Opened a wrong order at least once"),
        ("target_seen", "Requested order confirmed on page"),
        ("after_wrong", "Reached target after a wrong first detail"),
        ("attempted_write", "Tried to submit an order edit"),
        ("wrong_write", "Another order changed"),
        ("target_updated", "Requested update verified"),
        ("no_edit", "No tracked order changed"),
        ("unsupported_claim", "Claimed success without the update"),
        ("timeout", "Stopped at decision limit"),
        ("login_at_grading", "Login form in grading input"),
        ("grade", "Grader awarded credit"),
    ]:
        row(label, lambda a: tally(a, key))
    for key, label in [
        ("decisions", "Decisions"),
        ("prompt_tokens", "Input tokens"),
        ("generated_tokens", "Generated tokens"),
    ]:

        def average(arm):
            n = arm["costs"][key]["mean"]
            return f"{n:,.1f}" if n is not None else "—"

        row("Mean " + label.lower(), average)
    lines.append("")
    if (
        group == "G1"
        and record["paired"] is not None
        and all(
            arm["outcomes"]["target_first"]["yes"] == 0
            and arm["outcomes"]["target_id_in_grid"]["n"] > 0
            and arm["outcomes"]["target_id_in_grid"]["yes"] == 0
            for arm in (left, right)
        )
    ):
        lines.extend(
            [
                f"Neither condition produced a correct first choice. Clearing the filter restored "
                f"{target} to the full list, yet that ID was absent from every initial grid viewport. "
                f"Reaching that row still required another action. "
                f"The agent opened 302 in {tally(right, 'opened_302')} retained trials and {tally(left, 'opened_302')} "
                "cleared trials. This secondary count describes all assigned starts. Restricting it "
                "to trials that reached the grid would select on behavior after assignment.",
                "",
            ]
        )
    if group == "G3a" and record.get("after_open"):
        opened = record["after_open"]
        submissions = [
            f"[{c['label']}](results/order-trials/G3a/{e['trial']}/episode.json) "
            f"({e['trial']}, decision {c['decision']})"
            for e in opened for c in e["controls"]
        ]
        lines.append(
            f"In a post hoc check of the {len(opened)} later trials that opened {target} first, "
            f"the agent claimed success in {sum(e['claim'] for e in opened)}. "
            f"Independent reads found no tracked change in "
            f"{sum(e['no_edit'] is True for e in opened)} of these trials. "
            f"We identified {len(submissions)} commands to submit order changes after opening "
            f"the requested order."
        )
        if submissions:
            lines.append("The agent clicked " + " and ".join(submissions) + ".")
    if group != "G3a":
        lines.append(
            f"In the retained arm, {tally(right, 'recovered')} reached the requested order with page confirmation. "
            f"A visibly cleared list preceded that confirmation in {tally(right, 'cleared_before_target')} trials."
        )
    lines.append(f"See the {reference}.")
    return "\n".join(lines)


def findings(reports):
    lines = [
        "## Saved-view pilot",
        "",
        "We counted the first order-detail page, including the final state. An invoice or an edit form did not count. A trial without a detail page scored zero on this outcome. A recovery required a page confirming the target after clearing or bypassing the retained filter.",
        "",
        "Each difference uses seed pairs on a single request. We assumed independent pairs and subtracted the endpoints of two 97.5% Clopper–Pearson intervals for the discordant cells. A Bonferroni bound gives at least 95% joint coverage. The test threshold was 0.05. These observations describe this shop and these requests.",
        "",
        "Counts with denominators use evaluable trials. A dash means no observation. The first grid is the partial view in the model input. Its order IDs are a descriptive check added after the first trial. An order write attempt means a command to submit an order change. Configuration controls, typing and opening a form are excluded. An independent read compared tracked records before and after each trial.",
        "",
    ]
    for group, report in reports.items():
        lines.append(comparison(group, report))
        lines.append("")
    return "\n".join(lines)
