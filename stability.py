"""Tabulate the same task IDs across completed, uniformly run seeds."""

import csv
from collections import Counter
from datetime import datetime, timedelta
from io import StringIO
from itertools import combinations

from contrasts import rate_summary


def discovery_overlap(discovery, fresh):
    """Describe the two seed-42 protocols without pooling their scores."""
    ids = list(range(165))
    if sorted(discovery) != ids or sorted(fresh) != ids:
        raise ValueError("Incomplete protocol comparison")

    def peak(group):
        events = []
        for e in group.values():
            start = datetime.fromisoformat(e["reset"]["at_utc"]) - timedelta(
                seconds=e["reset_s"]
            )
            events.extend([(start, 1), (start + timedelta(seconds=e["wall_s"]), -1)])
        active = maximum = 0
        for _, delta in sorted(events):
            active += delta
            maximum = max(active, maximum)
        return maximum

    cells = ("neither", "fresh_only", "discovery_only", "both")
    members = {key: [] for key in cells}
    same_input = []
    semantic_changes = {}
    for i in ids:
        a, b = discovery[i], fresh[i]
        fields = (
            "intent",
            "old_task_id",
            "group",
            "sites",
            "start_url",
            "settings",
            "weights",
            "harness",
        )
        if a["settings"]["seed"] != 42 or any(a[k] != b[k] for k in fields):
            raise ValueError(f"Task or generation settings changed for Lite {i}")
        if a["score"] not in (0, 1) or b["score"] not in (0, 1):
            raise ValueError(f"Invalid grade for Lite {i}")
        members[cells[2 * int(a["score"]) + int(b["score"])]].append(i)
        if a["steps"][0]["messages_sha256"] == b["steps"][0]["messages_sha256"]:
            same_input.append(i)
        if a["score"] != b["score"] and a["group"] != "rules":
            semantic_changes[i] = a["judge_messages"] == b["judge_messages"]
    return dict(
        seed=discovery[0]["settings"]["seed"],
        n=len(ids),
        counts={k: len(v) for k, v in members.items()},
        ids=members,
        equal_first_requests=same_input,
        judge_inputs_equal_by_semantic_flip=semantic_changes,
        peak_episodes=dict(discovery=peak(discovery), fresh=peak(fresh)),
    )


def stability(runs):
    seeds = list(runs)
    if not seeds or seeds != [42, 43, 44][: len(seeds)]:
        raise ValueError("Unexpected seed sequence")
    ids = sorted(runs[seeds[0]])
    if ids != list(range(165)) or any(sorted(runs[s]) != ids for s in seeds):
        raise ValueError("Task IDs must match")
    scores = []
    results = []
    for seed, group in runs.items():
        if any(
            e["settings"]["seed"] != seed or e["score"] not in (0, 1)
            for e in group.values()
        ):
            raise ValueError("Run seed or score mismatch")
        by_id = {i: group[i]["score"] for i in ids}
        rules = [e["score"] for e in group.values() if e["group"] == "rules"]
        results.append(
            dict(
                seed=seed,
                passed=sum(by_id.values()),
                n=len(ids),
                rule_passes=sum(rules),
                rule_n=len(rules),
            )
        )
        scores.append(by_id)
    output = StringIO()
    table = csv.writer(output, lineterminator="\n")
    table.writerow(
        [
            "lite_id",
            "first_declared_site",
            "grading",
            *[f"seed_{s}" for s in seeds],
            "passes",
            "distinct_first_pages",
        ]
    )
    count = Counter()
    marks = {}
    for i in ids:
        cases = [group[i] for group in runs.values()]
        if (
            len(
                {
                    (
                        r["group"],
                        r["intent"],
                        r["start_url"],
                        r["old_task_id"],
                        tuple(r["sites"]),
                    )
                    for r in cases
                }
            )
            != 1
        ):
            raise ValueError("Inconsistent task metadata")
        marks[i] = [g[i] for g in scores]
        k = sum(marks[i])
        count[k] += 1
        first = {e["reset"]["initial_html_sha256"] for e in cases}
        table.writerow(
            [i, cases[0]["sites"][0], cases[0]["group"], *marks[i], k, len(first)]
        )
    out = dict(
        runs=results,
        frequency=[count[k] for k in range(len(runs) + 1)],
        at_least_once=len(ids) - count[0],
    )
    pairs = []
    for a, b in combinations(seeds, 2):
        x, y = runs[a], runs[b]
        equal = [
            i
            for i in ids
            if x[i]["reset"]["initial_html_sha256"]
            == y[i]["reset"]["initial_html_sha256"]
        ]
        flips = [i for i in ids if x[i]["score"] != y[i]["score"]]
        pairs.append(
            dict(
                seeds=[a, b],
                flips=flips,
                equal_first_html=equal,
                flipped_with_equal_html=sorted(set(flips) & set(equal)),
            )
        )
    out["pairs"] = pairs
    if len(runs) == 3:
        out["baseline"] = rate_summary(scores)
    return out, output.getvalue(), marks


def judge_stability(groups, summaries):
    """Compare credit changes on judge-graded tasks, holding trajectories fixed."""
    primary, secondary, runs = {}, {}, []
    eligible = None
    for seed, group in groups.items():
        ids = {i for i, e in group.items() if e["group"] != "rules"}
        check = summaries[seed]
        if len(ids) != check["eligible"] or (eligible is not None and ids != eligible):
            raise ValueError("Different judge-graded tasks")
        eligible = ids
        passed = {i for i in ids if group[i]["score"]}
        gains = set(check["secondary_gain_ids"])
        losses = set(check["secondary_loss_ids"])
        if not gains <= ids - passed or not losses <= passed:
            raise ValueError("Invalid judge substitution")
        alternative = (passed - losses) | gains
        rule_passes = sum(e["score"] for i, e in group.items() if i not in ids)
        if len(alternative) + rule_passes != check["combined_secondary_successes"]:
            raise ValueError("Inconsistent alternative grade total")
        primary[seed], secondary[seed] = passed, alternative
        runs.append(
            dict(
                seed=seed,
                n=len(group),
                judged=len(ids),
                credited=len(passed),
                agree=check["binary_agreements"],
                alternative=len(alternative) + rule_passes,
            )
        )
    pairs = []
    for a, b in combinations(groups, 2):
        left = primary[a] ^ primary[b]
        right = secondary[a] ^ secondary[b]
        same = {i for i in left & right if (i in primary[a]) == (i in secondary[a])}
        pairs.append(
            dict(
                seeds=[a, b],
                primary_flips=sorted(left),
                secondary_flips=sorted(right),
                same_direction=sorted(same),
                opposite_direction=sorted((left & right) - same),
            )
        )
    return dict(runs=runs, pairs=pairs)


def grid(report, marks):
    seeds = [r["seed"] for r in report["runs"]]
    if len(seeds) != 3 or sorted(marks) != list(range(165)):
        raise ValueError("Need three complete Lite runs for this figure")
    ink = "#173247"
    colors = ["#e8eef1", "#b8d8de", "#287780", "#003f49"]
    labels = ["Never", "Once", "Twice", "All three"]
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1080 602" width="1080" height="602" role="img">',
        "<title>Grades for each WebArena-Lite task across three complete runs</title>",
        "<desc>Read by ascending Lite ID. The three marks under each ID show the grades in seed order. A filled mark is a pass.</desc>",
        '<rect width="1080" height="602" fill="white"/>',
        f'<g font-family="Arial, Helvetica, sans-serif" fill="{ink}">',
        '<text x="15" y="31" font-size="26" font-weight="bold">Which tasks pass again?</text>',
        f'<text x="1065" y="29" font-size="17" text-anchor="end">Lite ID above grades for seeds {", ".join(map(str, seeds))} · Filled mark = pass</text>',
    ]
    for i, m in marks.items():
        k = sum(m)
        x = 15 + (i % 15) * 70
        y = 50 + (i // 15) * 44
        fg = "white" if k >= 2 else ink
        svg.append(
            f'<g transform="translate({x},{y})"><title>Lite {i} · '
            + ", ".join(f"{s} {'pass' if b else 'fail'}" for s, b in zip(seeds, m))
            + "</title>"
        )
        svg.append(f'<rect width="65" height="39" rx="3" fill="{colors[k]}"/>')
        svg.append(
            f'<text x="32.5" y="18" font-size="17" font-weight="bold" text-anchor="middle" fill="{fg}">{i}</text>'
        )
        for j, b in enumerate(m):
            svg.append(
                f'<rect x="{10 + 16 * j}" y="25" width="12" height="7" rx="1" fill="{fg if b else "none"}" stroke="{fg}" stroke-width="1.4"/>'
            )
        svg.append("</g>")
    svg.append('<path d="M15 546H1060" stroke="#ccd6db"/>')
    for j, (label, value) in enumerate(zip(labels, report["frequency"])):
        x = 15 + 201 * j
        svg.append(
            f'<rect x="{x}" y="563" width="20" height="20" rx="2" fill="{colors[j]}"/>'
        )
        svg.append(
            f'<text x="{x + 30}" y="580" font-size="19">{label} · {value}</text>'
        )
    svg.append(
        f'<text x="1060" y="580" font-weight="bold" font-size="19" text-anchor="end">At least once · {report["at_least_once"]}</text>'
    )
    return "\n".join([*svg, "</g></svg>", ""])


def findings(data, hardware):
    rows = data["runs"]
    n = rows[0]["n"]
    counts = [r["passed"] for r in rows]
    if len(rows) == 1:
        lead = f"The first fresh run passed {counts[0]} of {n} tasks."
    elif len(rows) == 2:
        lead = f"The first two fresh runs passed {counts[0]} and {counts[1]} of {n} tasks."
    else:
        b = data["baseline"]
        lo, hi = b["interval_pct"]
        lead = f"Across three fresh runs the model passed {counts[0]}, {counts[1]} and {counts[2]} of {n} tasks. Mean success was {b['mean_pct']:.1f}% (approximate 95% interval {lo:.1f}–{hi:.1f}%)."
    text = [
        f"**{lead}**",
        "",
        "## Repeated runs on a fixed suite",
        "",
        "| Seed | All tasks | Rule-only tasks |",
        "|---:|---:|---:|",
    ]
    text.extend(
        f"| {r['seed']} | {r['passed']}/{r['n']} | {r['rule_passes']}/{r['rule_n']} |"
        for r in rows
    )
    if len(rows) == 3:
        x0, x1, x2, x3 = data["frequency"]
        text += [
            "",
            f"Counts ranged from {min(counts)} to {max(counts)}. The sample standard deviation was {b['sd_pp']:.1f} percentage points. We used a Student t interval across the three run rates with two degrees of freedom, bounded by 0% and 100%. It describes variation in this ordered suite under a normal working model.",
            "",
            f"{x3} tasks passed every time and {data['at_least_once']} at least once. {x1} passed once and {x2} twice. The remaining {x0} never passed. The [task grid](figures/stability.svg) gives all three grades for each ID.",
        ]
    if len(rows) > 1:
        text += [
            "",
            "| Seed pair | Grade flips | Same first HTML | Flips within that subset |",
            "|---|---:|---:|---:|",
        ]
        for p in data["pairs"]:
            a, b = p["seeds"]
            text.append(
                f"| {a} and {b} | {len(p['flips'])} | {len(p['equal_first_html'])} | {len(p['flipped_with_equal_html'])} |"
            )
    if "judge_check" in data:
        check = data["judge_check"]
        text += [
            "",
            "### Sensitivity to the scoring judge",
            "",
            "The alternative applies the secondary vote to the same trajectories and keeps all local checks. Agreement compares binary votes before any local veto. The main scores retain the primary majority.",
            "",
            "| Seed | Primary passes on judged tasks | Judges agree | Alternative total |",
            "|---:|---:|---:|---:|",
        ]
        for r in check["runs"]:
            text.append(
                f"| {r['seed']} | {r['credited']}/{r['judged']} | {r['agree']}/{r['judged']} | {r['alternative']}/{r['n']} |"
            )
        if check["pairs"]:
            text += [
                "",
                "This [post hoc comparison](tables/stability.json) counts grade changes between seeds on judge-graded tasks alone. The last column counts tasks that gained credit under both judges or lost credit under both.",
                "",
                "| Seed pair | Primary flips | Secondary flips | Same direction under both |",
                "|---|---:|---:|---:|",
            ]
            for p in check["pairs"]:
                a, b = p["seeds"]
                text.append(
                    f"| {a} and {b} | {len(p['primary_flips'])} | {len(p['secondary_flips'])} | {len(p['same_direction'])} |"
                )
    devices = sorted(
        {
            (h["device"], h["driver"], h["engine"], h["torch"], h["cuda"])
            for h in hardware.values()
        }
    )
    text += [
        "",
        "The [stored order](suite-order.json) runs single-site tasks in ascending ID within each isolated browser lane. Tasks listing multiple sites then run one at a time. Each run starts with fresh application instances, including the map website and its database. Application changes persist within a run across pauses. The HTML comparison measures visible starting conditions.",
        "",
        "The [reset receipts](tables/reset-scope.csv) distinguish the map website from its supporting services. Runs shared routing, geocoding and tile services. The tile renderer retained writable database and cache mounts, so cache state could differ across runs.",
        "",
        "The checkpoint, sampling, prompt, context limit and judge rule are the same as in the discovery protocol below. Both browser restrictions apply from the first episode. A page without a document root yields empty HTML. The runner records its own notice separately from the model answer. Original scoring still applies.",
        "",
        "The [per-task register](tables/replication.csv) links each episode to its runner and BF16 inference receipt. Hardware and software used in these runs follow.",
        "",
    ]
    text += [
        f"- {d} with driver {v}, vLLM {e}, PyTorch {t} and CUDA {c}"
        for d, v, e, t, c in devices
    ]
    return "\n".join(text) + "\n\n"
