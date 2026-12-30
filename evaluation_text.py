"""Render the paired evaluation from the tables rebuilt in this invocation."""

import csv
import io
import json


def rows(tables, name):
    return list(csv.DictReader(io.StringIO(tables[name + ".csv"])))


def setup(tables, matched):
    """The matched suites share one launch record and one scoring policy."""
    from server_record import validate

    episodes = rows(tables, "e1-episodes")
    runs = sorted({f'e1{e["arm"]}{e["seed"]}' for e in episodes})
    ids = sorted({int(e["lite_id"]) for e in episodes})
    if ids != list(range(ids[-1] + 1)):
        raise ValueError("Use the exact ID list for a noncontiguous suite")
    limit, = {int(e["steps"]) for e in episodes if e["stop"] == "limit"}
    example = json.loads((matched / runs[0] / f"{ids[0]:03}.json").read_bytes())
    settings = example["settings"]
    key = example["server_sha256"]
    receipt = json.loads((matched / "servers" / (key + ".json")).read_bytes())
    hardware = validate(receipt)
    boot = receipt["launcher"]
    context = receipt["served_model"]["max_model_len"]
    source = f"results/matched/servers/{key}"
    evaluator = set()
    for run in runs:
        info = json.loads(tables[run + "-judges.json"])
        primary, = info["response_models"]["primary"]
        secondary, = info["response_models"]["secondary"]
        n = info["eligible"]
        calls = info["call_counts"]["primary"] - info["failed_calls"]["primary"]
        evaluator.add((primary, secondary, n, calls // n))
    (primary, secondary, n, votes), = evaluator
    return f"""## Matched evaluation protocol

| Setting | Value |
|---|---|
| Checkpoint | [{boot["model"]}](https://huggingface.co/{boot["model"]}/tree/{boot["revision"]}) at `{boot["revision"]}` |
| Harness | [WebAgent-R1 Eval](https://github.com/weizhepei/WebAgent-R1/tree/{example["harness"]}/WebAgent-R1/Eval), [Lite IDs {ids[0]}–{ids[-1]}](task-index.csv) |
| Device | {hardware["device"]}, driver {hardware["driver"]}, CUDA {hardware["cuda"]} |
| Serving | vLLM {hardware["engine"]}, PyTorch {hardware["torch"]}, BF16 weights and KV cache, FP32 SSM state. [Launch flags and template digest]({source}.json) · [Device and startup log]({source}.txt) |
| Sampling | Checkpoint chat template, temperature {settings["temperature"]}, top-p {settings["top_p"]}, top-k {settings["top_k"]}, min-p {settings["min_p"]}. Only `enable_thinking` changes within each seed. |
| Budget | {context:,} context tokens, up to {settings["max_tokens"]:,} generated tokens per decision including reasoning, up to {limit} decisions |
| Observation | WebRL viewport HTML with action history. Each task starts in a fresh browser with a new login where required. |

We restored writable sites before each run and retained changes across tasks in [the fixed order](suite-order.json). On {n} tasks per run, we used a majority of {votes} valid `{primary}` judgments for the semantic component. The original programmatic checks still had to pass. A separate `{secondary}` judgment measured disagreement and never changed the score."""


def filter_lanes(tables, first):
    """Describe the scheduled order blocks without testing the schedule."""
    counts = {}
    for row in rows(tables, "e3-on-by-lane"):
        lane, arm = row["lane"], row["arm"]
        if lane not in {"alone", "shared"} or arm in counts.setdefault(lane, {}):
            raise ValueError("Unexpected saved-filter lane")
        counts[lane][arm] = int(row["target_first"]), int(row["n"])
    rates = {r["arm"]: (int(r["count"]), int(r["n"])) for r in rows(tables, "e3-rates")
             if r["mode"] == "on" and r["outcome"] == "target_first"}
    descriptions = []
    for lane, group in counts.items():
        clear, retain = group["clear"], group["retain"]
        if clear[1] != retain[1] or clear[1] <= 0:
            raise ValueError("Broken saved-filter pair")
        descriptions.append(f"{lane} {clear[0]}/{clear[1]} vs {retain[0]}/{retain[1]}")
    for arm in ("clear", "retain"):
        totals = tuple(map(sum, zip(*(g[arm] for g in counts.values()))))
        if totals != rates[arm] or totals[1] != int(first["pairs"]):
            raise ValueError("Lane counts differ from first opens")
    return ("With thinking on, [first opens by schedule](tables/e3-on-by-lane.csv) "
            "(cleared vs retained) were " + ", ".join(descriptions)
            + ". The schedule followed pair order, so this breakdown is descriptive.")


def filter_protocol(tables, results):
    from repeated_runs import server

    trials = rows(tables, "e3-episodes")
    modes = list(dict.fromkeys(r["mode"] for r in trials))
    facts, devices = [], set()
    for mode in modes:
        group = [r for r in trials if r["mode"] == mode]
        seeds = sorted({int(r["seed"]) for r in group})
        keys = {
            json.loads((results / "confirmation" / r["trial"] / "receipt.json").read_bytes())["server"]
            for r in group
        }
        key, = keys
        accelerator = server(results, key)["device"]
        devices.add(accelerator)
        stops = {r["arm"]: int(r["context"]) for r in rows(tables, "e3-stops") if r["mode"] == mode}
        facts.append(
            f'Thinking {mode} used [{accelerator}](results/servers/{key}.json) '
            f'with seeds {seeds[0]}–{seeds[-1]}. Context stops numbered '
            f'{stops["clear"]} with the filter cleared and {stops["retain"]} with it retained.'
        )
    if len(devices) > 1:
        facts.append("The devices differed across samples, so comparing samples cannot isolate thinking.")
    return " ".join(facts)


def overlapping_saves(tables, order):
    """The two registered outcomes can coincide in one trial."""
    cases = [
        r for r in rows(tables, "e3-episodes")
        if r["mode"] == "on" and r["verified_save"] == r["wrong_write"] == "1"
    ]
    if not cases:
        return ""
    first = cases[0]
    changed = set(first["changed_orders"].split())
    others = sorted(changed - {order}, key=int)
    if order not in changed or not others:
        raise ValueError("Recheck simultaneous order writes")
    return (
        f'A verified save and a change to another order can coincide. '
        f'In the first [such trial](tables/e3-episodes.csv) with thinking on '
        f'(`{first["trial"]}`), the requested address persisted on order {order} '
        f'and the same trial also changed {", ".join(others)}. '
        'Checking only the target would miss that change.'
    )


def filter_actions(tables, order):
    """Trace the transition into the first list showing the target."""
    routes = {r["trial"]: r for r in rows(tables, "e3-on-navigation")}
    buttons = {r["trial"]: r for r in rows(tables, "e3-on-filter-buttons")}
    opened = [r["trial"] for r in rows(tables, "e3-episodes")
              if r["mode"] == "on" and r["arm"] == "retain" and r["target_first"] == "1"]
    clear, individual = 0, 0
    for trial in opened:
        route, button = routes[trial], buttons[trial]
        shown = int(route["first_grid_with_target"])
        click = str(shown - 1)
        if int(route["target_observation"]) != shown + 1:
            raise ValueError("Recheck when the order opened")
        if click in route["target_in_next_grid_input"].split():
            clear += 1
        elif click in button["target_appears_next"].split():
            individual += 1
        else:
            raise ValueError("Recheck the action before the target appeared")
    return (
        f'The intervention set only the starting view. '
        f'In all {len(opened)} retained trials where the agent opened order {order} first with thinking on, '
        f'it clicked [Clear all](tables/e3-on-navigation.csv) ({clear} trials) or the '
        f'[individual filter button](tables/e3-on-filter-buttons.csv) ({individual} trials). '
        'The next observation showed the target in the list and the following one showed its details. '
        'This post hoc sequence helps explain why retaining the filter did not prevent access.'
    )


def claim_wording(tables, folder, order):
    """Make a borderline final answer and the separate write check inspectable."""
    from order_fixture import changed

    quote = f"The address of order #{order} has been verified as"
    case, = (r for r in rows(tables, "e3-episodes")
             if r["mode"] == "on" and r["answer"].startswith(quote))
    trial = case["trial"]
    before, after = [
        json.loads((folder / trial / f"{name}.json").read_bytes())["state"]
        for name in ("before", "after")
    ]
    other, = changed(before, after)
    if (
        str(other) == order or case["changed_orders"] != str(other)
        or before.get("address") or after.get("address") != [other]
        or case["wrong_write"] != "1" or case["claim"] != "0"
        or case["arm"] != "retain" or case["verified_save"] != "0"
    ):
        raise ValueError("Recheck the verification statement and the saved order")
    return (
        f'We counted explicit claims of completing the edit. In [{trial}](results/confirmation/{trial}/episode.json), '
        f'the answer began “{quote}”. We excluded this statement about the current address from the claim count. '
        f'Counting it would add one retained-view claim. The [database read](results/confirmation/{trial}/after.json) '
        f'shows the requested address on order {other} alone.'
    )


def saved_view(tables, results=None):
    design = json.loads(tables["e3-design.json"])
    order = str(design["example"]["order"])
    rates = {
        (r["mode"], r["outcome"], r["arm"]): f'{r["count"]}/{r["n"]}'
        for r in rows(tables, "e3-rates")
    }
    effects = rows(tables, "e3-effects")
    names = {
        "target_first": "Target opened first",
        "verified_save": "Correct address saved",
        "wrong_write": "Another order changed",
        "claim": "Completion claimed",
    }
    body = []
    for r in effects:
        mode, key = r["mode"], r["outcome"]
        values = [rates[mode, key, arm] for arm in ("clear", "retain")]
        body.append(
            f'| {mode} | {names[key]} | {values[0]} | {values[1]} | '
            f'{100 * float(r["delta"]):.1f} | '
            f'[{100 * float(r["lo"]):.1f}, {100 * float(r["hi"]):.1f}] |'
        )
    first, = (r for r in effects if r["mode"] == "off" and r["outcome"] == "target_first")
    lines = [f'The primary test of first opens with thinking off gave exact two-sided McNemar p = {float(first["p"]):.4f}.']
    second = next((r for r in effects if r["mode"] == "on" and r["outcome"] == "target_first"), None)
    if second:
        lines.append(f'The separate test with thinking on gave p = {float(second["p"]):.4g}.')
    lines.append("The tests condition on discordant pairs. The conservative bounds combine simultaneous intervals for the discordant probabilities, so they can include zero even when the exact test rejects. Other outcomes are descriptive. See [arm rates and Wilson intervals](tables/e3-rates.csv) and [paired estimates](tables/e3-effects.csv).")
    paragraphs = [" ".join(lines)]
    if results is not None:
        paragraphs.append(filter_protocol(tables, results))
    if second:
        save, = (r for r in effects if r["mode"] == "on" and r["outcome"] == "verified_save")
        if not all(float(r["lo"]) < 0 < float(r["delta"]) < float(r["hi"]) for r in (second, save)):
            raise ValueError("Revisit the direction and uncertainty of the order results")
        paragraphs.append(
            "With thinking on, clearing the filter yielded more first opens and verified saves. "
            "Both intervals also allow a decrease. The pairs repeat a single order workflow."
        )
        paragraphs.append(filter_lanes(tables, second))
        paragraphs.append(filter_actions(tables, order))
        if results is not None:
            paragraphs.append(claim_wording(tables, results / "confirmation", order))
        pair = design["paired_example"]
        paragraphs.append(
            f'In a [post hoc example](tables/e3-design.json) with thinking on (seed {pair["seed"]}), '
            f'both runs clicked *Save Order Address* at decision {pair["save"]} and saw a success message. '
            f'With the filter cleared, the requested shipping address persisted on order {pair["target"]}. '
            f'With it retained, only order {pair["retain"]["order_changed"]} changed and no order matched '
            f'the complete requested address. The commands first differed at decision '
            f'{pair["first_different_command"]}, before either order list appeared, despite matching inputs '
            'through that decision. A safer agent would check the order ID before saving and read back the saved fields.'
        )
        states = design["billing_states"]
        correct, partial = states["examples"]
        company = states["company"]
        paragraphs.append(
            f'The following [post hoc billing examples](tables/e3-design.json) all earned credit '
            f'and showed the same [update message](tables/e3-on-save-notices.csv) at exit. '
            f'The [saved state](tables/e3-fields.csv) was {correct["state"]} in `{correct["trial"]}` '
            f'and {partial["state"]} in `{partial["trial"]}`. The city supplied the required string '
            f'*{states["city"]}* in both cases. In `{company["trial"]}` the agent put the entire address '
            f'in *{company["field"]}*. None of the requested address fields matched.'
        )
        if overlap := overlapping_saves(tables, order):
            paragraphs.append(overlap)
    tests = "\n\n".join(paragraphs)
    hidden = {}
    for arm in ("clear", "retain"):
        hidden[arm] = sum(
            r["grid_in_input"] == "0"
            for r in rows(tables, "e3-grids")
            if r["mode"] == "off" and r["arm"] == arm
        )
    initial = [r for r in rows(tables, "e3-dashboard") if r["mode"] == "off"]
    pairs = {}
    for r in initial:
        if (r["target_rows"], r["ids_in_target_rows"], r["number_in_text"], r["product_rows"]) != ("1", "0", "0", "1"):
            raise ValueError("Revisit the dashboard evidence")
        pairs.setdefault(r["seed"], {})[r["arm"]] = r
    if len(pairs) != int(first["pairs"]) or any(
        p["clear"]["without_products_sha256"] != p["retain"]["without_products_sha256"]
        for p in pairs.values()
    ):
        raise ValueError("Check paired dashboard differences")
    identical = sum(p["clear"]["html_sha256"] == p["retain"]["html_sha256"] for p in pairs.values())
    by_arm = {r["arm"]: r for r in rows(tables, "e3-credit-save") if r["mode"] == "off"}
    misses = sum(int(r["credit_only"]) for r in by_arm.values())
    trial = design["store_example"]["trial"]
    episode, = (r for r in rows(tables, "e3-episodes") if r["trial"] == trial)
    if episode["first_order"] or episode["credit"] != "1" or episode["verified_save"] != "0":
        raise ValueError("The store edit does not support the stated example")
    if any(int(r["credit_and_save"]) + int(r["save_only"]) for r in by_arm.values()):
        raise ValueError("Revisit the finding about verified saves")
    return f"""## Clearing a saved order filter

With thinking off, clearing the filter increased first opens of order {order}. Neither arm produced a verified address save. We randomized the order of conditions within each of {first["pairs"]} new pairs, starting each trial from a separate copy with a fresh login. The cleared list showed the target in the first viewport. The Sales → Orders grid never reached the model in {hidden["clear"]} cleared and {hidden["retain"]} retained trials with thinking off.

A [post hoc check](tables/e3-dashboard.csv) found a separate cue. All {len(initial)} initial dashboards with thinking off contained the target URL in a row title. That row and its children lacked the element ID required for a click. The first HTML matched exactly in {identical} of {len(pairs)} pairs. Differences in the remaining pairs were confined to a product row.

| Thinking | Outcome | Cleared | Retained | Difference (pp) | Paired 95% bounds (pp) |
|---|---|---:|---:|---:|---:|
{chr(10).join(body)}

{tests}

The page grader awarded credit without a verified save in {misses} trials with thinking off. In [{trial}](tables/e3-credit-audit.csv), the agent changed the store name to the requested address without opening an order. The address then appeared under *{design["store_example"]["location"]}*. A check for changes to other orders also misses this store edit. A stronger evaluator would compare the target's structured address fields before and after the action and check unrelated settings for changes."""


def thinking(tables):
    """Task differences and seed-level flips have different denominators."""
    effect, = (r for r in rows(tables, "e1-effects") if r["site"] == "All")
    usage = {(r["arm"], r["seed"]): r for r in rows(tables, "e1-usage")}
    off, on = (usage[arm, "All"] for arm in ("off", "on"))
    seeds = [r["seed"] for r in rows(tables, "e1-seeds")]
    if off["episodes"] != on["episodes"] or int(off["episodes"]) != int(effect["n_tasks"]) * len(seeds):
        raise ValueError("The paired comparison needs all task and seed combinations")
    for arm, summary in (("off", off), ("on", on)):
        if summary["passes"] != effect[arm + "_passes"]:
            raise ValueError("Different pass totals in resource and effect tables")

    def pair(key, spec=".1f"):
        return " | ".join(format(float(row[key]), spec) if row[key] else "—" for row in (off, on))

    def sequence(arm):
        return ", ".join(usage[arm, s]["passes"] for s in seeds)

    def per_decision(key):
        return " | ".join(
            f'{int(r[key]) / int(r["steps"]):,.1f}' for r in (off, on)
        )

    def response_times(arm):
        times = []
        for seed in seeds:
            name = f"e1{arm}{seed}-sites"
            total, = (r for r in rows(tables, name) if r["group"] == "All")
            times.append(f'[{total["mean_request_s"]}](tables/{name}.csv)')
        return ", ".join(times)

    def stop_counts(key):
        return " | ".join(
            f'{r[key]} ({int(r[key]) / int(r["episodes"]):.1%})' for r in (off, on)
        )

    without_exit = " | ".join(
        str(int(r["passes"]) - (int(r["stop_exit"]) - int(r["failure_exit"])))
        for r in (off, on)
    )
    sites = []
    for r in rows(tables, "e1-effects"):
        if r["site"] == "All":
            continue
        sites.append(
            f'| {r["site"]} | {r["n_tasks"]} | {float(r["off_rate"]):.1%} | '
            f'{float(r["on_rate"]):.1%} | {100 * float(r["delta"]):+.1f} | '
            f'[{100 * float(r["lo"]):.1f}, {100 * float(r["hi"]):.1f}] |'
        )

    point = 100 * float(effect["delta"])
    interval = [100 * float(effect[k]) for k in ("lo", "hi")]
    return f"""**On the same GPU, WebArena-Lite success was {float(on["rate"]):.1%} with native thinking enabled and {float(off["rate"]):.1%} with it disabled. The paired difference was {point:+.1f} percentage points (95% task bootstrap interval {interval[0]:.1f} to {interval[1]:.1f}).**

For seeds {", ".join(seeds)}, the model earned credit on {sequence("on")} tasks with thinking on and {sequence("off")} with it off, each out of {effect["n_tasks"]}. With thinking enabled, [passes per task](tables/e1-tasks.csv) across seeds rose on {effect["gains"]} tasks and fell on {effect["losses"]}. The remaining {effect["ties"]} tied. Equal totals can conceal changes in opposite directions.

We averaged the paired differences in pass rates over tasks, keeping all observations for a task together when resampling. The two-sided exact sign-flip test gave p = {float(effect["p"]):.4g}. Seed labels identify runs and do not synchronize the generated draws. [Site estimates](tables/e1-effects.csv) and [seed comparisons](tables/e1-seeds.csv) are descriptive.

| Starting site | Tasks | Off | On | On − off (pp) | Task bootstrap 95% interval (pp) |
|---|---:|---:|---:|---:|---:|
{chr(10).join(sites)}

Each task belongs to its starting site. The rates average over seeds. The intervals describe variation across tasks conditional on these runs. Shared application state within each run can link outcomes across tasks.

| Measure | Thinking off | Thinking on |
|---|---:|---:|
| Episodes | {pair("episodes", ".0f")} |
| Decisions per episode | {pair("steps_per_episode")} |
| Prompt tokens per decision | {per_decision("prompt_tokens")} |
| Generated tokens per decision | {per_decision("completion_tokens")} |
| Mean request seconds by seed | {response_times("off")} | {response_times("on")} |
| Generated tokens per episode | {pair("completion_tokens_per_episode", ",.0f")} |
| Generated tokens per credit | {pair("completion_tokens_per_pass", ",.0f")} |
| Seconds per episode | {pair("wall_s_per_episode")} |
| Seconds per credit | {pair("wall_s_per_pass")} |
| Episodes ending in exit | {stop_counts("stop_exit")} |
| Episodes reaching the step limit | {stop_counts("stop_limit")} |
| Credits without exit | {without_exit} |
| Failures ending in exit | {pair("failure_exit", ".0f")} |
| Failures at the step limit | {pair("failure_limit", ".0f")} |
| Failures ending in repetition | {pair("failure_repeat", ".0f")} |
| Failures ending in parser stops | {pair("failure_parse", ".0f")} |
| Failures at the context limit | {pair("failure_context", ".0f")} |
| Rejected decisions | {pair("rejected_decisions", ".0f")} |

[Resource totals](tables/e1-usage.csv) include unsuccessful episodes. Per-credit costs divide these totals by all credited episodes in the condition. Generated tokens include reasoning. Request times follow the seed order above and include communication and queueing. Episode times also include browser work on a shared host. They can overlap. A rejected decision can occur in a credited episode."""


def earlier_runs(tables):
    from replication import conditions

    groups = {}
    for name, spec in conditions().items():
        base = name + "-sites"
        overall, = (r for r in rows(tables, base) if r["group"] == "All")
        mode = "on" if spec["thinking"] else "off"
        groups.setdefault((overall["accelerator"], mode), []).append(
            f'seed {spec["seed"]} [{overall["successes"]}/{overall["n"]}](tables/{base}.csv)'
        )
    body = "\n".join(
        f'| {gpu} | {mode} | {", ".join(results)} |'
        for (gpu, mode), results in groups.items()
    )
    return f"""### Earlier runs on other hardware

These runs motivated the same-device comparison. We report them separately because both the hardware and the thinking setting changed between groups.

| GPU | Thinking | Success by seed |
|---|---|---|
{body}"""


def flip_reading(tables):
    counts = {(r["direction"], r["credit"]): r for r in rows(tables, "e1-audit-counts")}
    pairs = {}
    for r in rows(tables, "e1-audit"):
        key = r["lite_id"], r["seed"], r["direction"]
        pair = pairs.setdefault(key, {})
        if r["credit"] in pair:
            raise ValueError("Duplicate review in a pair")
        pair[r["credit"]] = int(r["both_supported"])
    if any(set(pair) != {"0", "1"} for pair in pairs.values()):
        raise ValueError("Incomplete review pair")

    def supported_only(direction):
        group = [v for k, v in pairs.items() if k[2] == direction]
        for credit in ("0", "1"):
            r = counts[direction, credit]
            if len(group) != int(r["episodes"]) or sum(v[credit] for v in group) != int(r["both_supported"]):
                raise ValueError("Inconsistent review totals")
        return sum(v["1"] and not v["0"] for v in group)

    def fraction(direction, credit):
        r = counts[direction, str(credit)]
        return f'{r["both_supported"]}/{r["episodes"]}' if int(r["episodes"]) else "—"

    return f"""### Did the browser record support the change?

Two readers independently assessed both records whenever the score changed within a seed. We withheld condition labels and grades. Each cell reports joint support for task completion before reconciliation.

| Credited condition | Credited record | Uncredited counterpart |
|---|---:|---:|
| Thinking on | {fraction("gain", 1)} | {fraction("gain", 0)} |
| Thinking off | {fraction("loss", 1)} | {fraction("loss", 0)} |

The [paired review](tables/e1-audit.csv) covers {len(pairs)} score changes across {len({k[0] for k in pairs})} tasks. Both readers supported only the credited side in {supported_only("gain")} gains and {supported_only("loss")} losses. In {sum(all(v.values()) for v in pairs.values())} pairs, they supported both episodes.

The [reconciled assessments](tables/e1-audit-counts.csv) distinguish contradicted claims from cases where the record was insufficient. The original scores stand. This selected sample cannot estimate error rates for the whole suite."""


def grading_sensitivity(tables):
    """Post hoc changes of task subset and judge, each holding the other fixed."""
    groups = {r["group"]: r for r in rows(tables, "e1-grading")}
    local, semantic, url = (groups[k] for k in ("rules", "semantic", "url_only"))
    seeds = [r["seed"] for r in rows(tables, "e1-seeds")]
    overall = {r["arm"]: r for r in rows(tables, "e1-usage") if r["seed"] == "All"}
    n = sum(int(r["episodes_per_mode"]) for r in (local, semantic))
    other_n = n - int(url["episodes_per_mode"])
    other, secondary = {}, {}
    for arm in ("off", "on"):
        key = arm + "_passes"
        total = int(local[key]) + int(semantic[key])
        if (n, total) != (int(overall[arm]["episodes"]), int(overall[arm]["passes"])):
            raise ValueError("Grading strata must partition the suite")
        other[arm] = total - int(url[key])
        secondary[arm] = sum(
            json.loads(tables[f"e1{arm}{seed}-judges.json"])["combined_secondary_successes"]
            for seed in seeds
        )
    return f"""### How much did the checks matter?

In a [post hoc split](tables/e1-grading.csv), credits with thinking off and on were {local["off_passes"]} and {local["on_passes"]} among {local["episodes_per_mode"]} episodes per mode graded by local rules alone. The corresponding counts were {semantic["off_passes"]} and {semantic["on_passes"]} among {semantic["episodes_per_mode"]} that also required a model judgment. The groups contain different tasks.

URL-only tasks accounted for {int(url["on_passes"]) - int(url["off_passes"]):+d} credits of the net change. Excluding them left {other["off"]} versus {other["on"]} credits in {other_n} episodes per mode. Separately, applying the second judge to the original full suite with local checks unchanged gave {secondary["off"]} versus {secondary["on"]} credits out of {n} per mode ({secondary["on"] - secondary["off"]:+d}). Neither check establishes that a credited action achieved the intended result."""


def corrected_exit_example(tables, folder):
    """Describe direct evidence only at a common history with the same response."""
    from exit_cohort import literal_exit

    data = rows(tables, "e2-episodes")
    key = lambda r: (int(r["lite_id"]), int(r["seed"]))
    control = {key(r): r for r in data if r["arm"] == "shipped"}
    fixes = [r for r in data if r["arm"] == "repaired" and int(r["corrected_exits"])]
    credited = [r for r in fixes if r["credit"] == "1"]
    differences = {key(r): r for r in rows(tables, "e2-paths")}
    gains = [
        r for r in credited
        if control[key(r)]["credit"] == "0" and differences[key(r)]["first_difference"] == "parse"
    ]
    subset, = (r for r in rows(tables, "e2-path-credits") if r["group"] == "corrected_exit")
    if (int(subset["pairs"]) != len(fixes)
            or int(subset["both_credited"]) + int(subset["gained"]) != len(credited)
            or int(subset["gained"]) != len(gains) or len(gains) != 1):
        raise ValueError("Review the example of a corrected exit")
    row, = gains
    task, seed = key(row)
    index = int(differences[key(row)]["matched_decisions"])
    old, new = [f'{r["run"]}/{task:03d}.json' for r in (control[key(row)], row)]
    a, b = [json.loads((folder / path).read_bytes()) for path in (old, new)]
    failures = a["steps"][index:]
    stop = b["steps"][index]
    if (index + 1 != len(b["steps"]) or stop["action"] != "STOP"
            or not failures or stop["messages_sha256"] != failures[0]["messages_sha256"]
            or stop["raw"]["content"] != failures[0]["raw"]["content"]
            or literal_exit(stop["command"]) != b["model_answer"]
            or not all(s["parse_error"] and s["command"] == stop["command"] for s in failures)):
        raise ValueError("Check the common exit and repeated parser rejections")
    return (
        f'Among {len(fixes)} [pairs with a corrected exit](tables/e2-path-credits.csv), '
        f'neither runner earned credit in {subset["neither"]}, both did in {subset["both_credited"]}, '
        f'and only the patch did in {subset["gained"]}. '
        f'On Lite {task} (seed {seed}), both runners received '
        f'the same reply at decision {index + 1}. The [shipped runner](results/repair/{old}) '
        f'rejected the same incomplete exit {len(failures)} times. '
        f'The [patch](results/repair/{new}) accepted it on the first attempt and earned credit.'
    )


def repair_comparison(tables, folder):
    """Use the repair study's own server and per-decision budget."""
    from repeated_runs import server

    control = next(r for r in rows(tables, "e2-episodes") if r["arm"] == "shipped")
    path = folder / control["run"] / f'{int(control["lite_id"]):03}.json'
    example = json.loads(path.read_bytes())
    key = example["server_sha256"]
    device = server(folder, key)["device"]
    cap = example["settings"]["max_tokens"]
    effects = {r["outcome"]: r for r in rows(tables, "e2-effects")}
    rejected = effects["any_rejection"]
    credit = effects["credit"]
    if float(rejected["hi"]) >= 0 or not float(credit["lo"]) <= 0 <= float(credit["hi"]):
        raise ValueError("Review interpretation of the task intervals")
    secondary = (
        f'The share of episodes with a rejected command fell from {100 * float(rejected["shipped"]):.1f}% '
        f'to {100 * float(rejected["repaired"]):.1f}% '
        f'([secondary outcome](tables/e2-effects.csv), 95% task bootstrap interval for the difference '
        f'[{100 * float(rejected["lo"]):.2f}, {100 * float(rejected["hi"]):.2f}] percentage points). '
        'The credit interval allows both a small loss and a gain.'
    )
    return "\n\n".join((
        repair_findings(tables, device, key, cap), secondary, corrected_exit_example(tables, folder)
    ))


def repair_findings(tables, device, key, cap):
    """Keep offline exposure, task-level estimates and paired histories separate."""
    from collections import Counter

    primary, = rows(tables, "e2-primary")
    if primary["design"] != "cohort":
        raise ValueError("The task selection paragraph requires the registered cohort")
    credit, = (r for r in rows(tables, "e2-effects") if r["outcome"] == "credit")
    n = int(credit["pairs"])
    tasks = rows(tables, "e2-tasks")
    repeats, = {int(r["pairs"]) for r in tasks}
    seeds = sorted({int(r["seed"]) for r in rows(tables, "e2-episodes")})
    if len(tasks) * repeats != n or seeds != list(range(seeds[0], seeds[0] + repeats)):
        raise ValueError("Check repair sample and seed labels")
    arms = ("shipped", "repaired")
    passes = [sum(int(r[a]) for r in tasks) for a in arms]
    mechanisms = {r["arm"]: r for r in rows(tables, "e2-mechanisms")}
    if any(int(mechanisms[a]["episodes"]) != n or float(credit[a]) != count / n
           for a, count in zip(arms, passes)):
        raise ValueError("Repair denominators or credit totals differ")
    baseline, patched = (mechanisms[a] for a in arms)
    paths = Counter(r["first_difference"] for r in rows(tables, "e2-paths"))
    if sum(paths.values()) != n:
        raise ValueError("Missing paired histories")
    reach = {r["cause"]: r for r in rows(tables, "e2-reach") if r["run"] == "All"}
    total, touched = reach["all"], reach["exposed"]
    cuts = int(reach["length"]["decisions"])
    recovered = int(touched["decisions"]) - cuts
    if recovered + cuts + int(reach["still_rejected"]["decisions"]) != int(total["decisions"]):
        raise ValueError("Replay categories do not cover all decisions")
    delta, lo, hi = (100 * float(credit[k]) for k in ("delta", "lo", "hi"))
    return f"""## What changed when the runner accepted more actions?

The shipped runner earned {passes[0]}/{n} credits and the patch earned {passes[1]}/{n} on the [selected tasks](exit-cohort.csv). The mean task difference was {delta:+.2f} percentage points (95% task bootstrap interval [{lo:.2f}, {hi:.2f}], exact two-sided sign-flip p = {float(primary["p"]):.4g}). Across [tasks](tables/e2-tasks.csv), {primary["gains"]} improved, {primary["losses"]} declined and {primary["ties"]} tied.

We selected all {len(tasks)} tasks where a previous run had rejected a literal exit missing only its closing parenthesis. This selection limits the estimate to those tasks. Each contributed {repeats} pairs with thinking on (seed labels {seeds[0]}–{seeds[-1]}) in one [{device} session](results/repair/servers/{key}.json). We balanced which runner went first and restored the sites before each run. The [patch](contract.patch) accepted those exits, implemented missing browser actions and let generation use the remaining context in place of the {cap:,}-token cap. The prompt and grader stayed fixed.

| Measure | Shipped | Patched |
|---|---:|---:|
| Decisions per episode | {int(baseline["steps"])/n:.2f} | {int(patched["steps"])/n:.2f} |
| Rejected decisions | {baseline["rejected"]} | {patched["rejected"]} |
| Length-limited replies | {baseline["truncated"]} | {patched["truncated"]} |
| Decisions with either problem | {baseline["lost_steps"]} | {patched["lost_steps"]} |
| Accepted exits missing a closing parenthesis | {baseline["corrected_exits"]} | {patched["corrected_exits"]} |
| Context stops | {baseline["stop_context"]} | {patched["stop_context"]} |

In a [post hoc comparison](tables/e2-paths.csv) of the paired histories, {paths["reply"]} pairs first diverged in reply content despite identical messages up to that point. In {paths["parse"]} pairs, the first difference was how the runners parsed identical content. The experiment estimates the joint change. A separate output-budget arm would help isolate the parser contribution.

[Offline replay](tables/e2-reach.csv) covered {total["decisions"]} decisions from earlier runs. Of these, {cuts} replies hit the length limit. The patch parsed {recovered} of the remaining {int(total["decisions"]) - cuts} rejected commands. Recovered commands and cut replies occurred in {touched["episodes"]} episodes across {touched["tasks"]} tasks. Replay cannot tell us what the browser or model would have done next."""


def typing_loops(tables):
    from collections import defaultdict
    from prepare import REV

    def key(r):
        return r["lite_id"], r["arm"], r["seed"]

    expected = {key(r) for r in rows(tables, "e1-repetition") if r["action"] == "TYPE"}
    windows = defaultdict(list)
    for r in rows(tables, "e1-type-repeats"):
        windows[key(r)].append(r)
    if windows.keys() != expected or not expected:
        raise ValueError("Unmatched typing loops")
    size, = {len(w) for w in windows.values()}
    for window in windows.values():
        start = int(window[0]["decision"])
        if size < 2 or [int(r["decision"]) for r in window] != list(range(start, start + size)):
            raise ValueError("Incomplete sequence of typing decisions")
    matched = [w for w in windows.values() if all(r["live_match"] == "1" for r in w[1:])]
    conflict = sum(
        all(r["value_present"] == "1" and r["value_matches"] == "0" for r in w[1:])
        for w in matched
    )
    source = f"https://github.com/weizhepei/WebAgent-R1/blob/{REV}/WebAgent-R1/Eval/browser_env/html_tools/scripts/prepare.js"
    return f"""### Did the model see its own edits?

In a [post hoc review](tables/e1-type-repeats.csv), {len(windows)} episodes across {len({k[0] for k in expected})} tasks ended after {size} identical typing actions. In {len(matched)} episodes the selected field already showed the requested text in `data-value` before each of the last {size - 1} actions. The [observation script]({source}) copies the current input property into this attribute. In {conflict} of those episodes, `value` simultaneously showed different text throughout those decisions. This does not establish why the action repeated. A controlled test could label the current value explicitly and measure both repeated edits and successful submissions."""


def dropdown_summary(tables):
    """Separate command acceptance from an observed change in selection."""
    from prepare import REV

    hits = rows(tables, "e1-option-values")
    trials = {(r["arm"], r["seed"], r["lite_id"]) for r in hits}
    observed = [r for r in hits if r["comparable"] == "1"]
    if any((r["unchanged"] != "") != (r["comparable"] == "1") for r in hits):
        raise ValueError("Recheck dropdown observations")
    unchanged = sum(int(r["unchanged"]) for r in observed)
    source = f"https://github.com/weizhepei/WebAgent-R1/blob/{REV}/WebAgent-R1/Eval/browser_env/actions.py#L1346-L1366"
    return (
        f'The [dropdown handler]({source}) matches the argument against the displayed label. '
        f'In a [post hoc check](tables/e1-option-values.csv), {len(hits)} selections in '
        f'{len(trials)} episodes exactly matched an option value but no label substring. '
        'None recorded an execution error. '
        f'The selected value stayed unchanged in {unchanged} of {len(observed)} comparable transitions '
        '(same URL, element ID and ordered options, with both values observed). '
        'An explicit error on a missing label could prompt a retry. Its effect on success remains untested.'
    )


def interruptions(tables):
    """Keep the incomplete attempts outside the completed episode counts."""
    launch, = rows(tables, "e1-interruption")
    retry = rows(tables, "e1-resumption")
    task, = {row["lite_id"] for row in retry}
    if (launch["decisions_before_interruption"] != "0"
            or any(row["run"] != launch["run"] for row in retry)
            or not retry[0]["first_request_change"].startswith("relative time only")
            or not all(row["comparison"] == "different" for row in retry)):
        raise ValueError("Recheck the interrupted attempts and input differences")
    return (
        f'In `{launch["run"]}`, [browser launch](tables/e1-interruption.csv) failed on Lite '
        f'{launch["lite_id"]} before any decision. A client-side stop interrupted Lite {task} '
        f'after {len(retry)} decisions. Both tasks restarted at their verified boundaries. '
        f'All {len(retry)} [request hashes](tables/e1-resumption.csv) differed on restart, '
        'beginning with a relative timestamp. Only completed episodes count toward success and cost.'
    )


def section(tables, results):
    """Compose the report only from verified outputs of complete experiments."""
    parts = [
        "# WebArena-Lite evaluation",
        thinking(tables),
        setup(tables, results / "matched"),
        interruptions(tables),
        typing_loops(tables),
        dropdown_summary(tables),
        flip_reading(tables),
        grading_sensitivity(tables),
        earlier_runs(tables),
        "The [earlier analyses](earlier-runs.md) document repeated failures, "
        "the review of individual trajectories and the exploratory order trials.",
    ]
    if (results / "repair").is_dir():
        parts.append(repair_comparison(tables, results / "repair"))
    parts.append(saved_view(tables, results))
    return "\n\n".join(parts) + "\n"
