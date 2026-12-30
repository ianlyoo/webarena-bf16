"""Render the evaluation section from verified episode records and derived tables."""

import csv
import io
import json
import re


def csv_rows(text):
    return list(csv.DictReader(io.StringIO(text)))


def ids(values):
    return ", ".join(map(str, values)) or "none"


def section(outputs, results):
    def data(name):
        return json.loads(outputs[name + ".json"])

    def episode(i):
        return json.loads((results / "primary" / f"{i:03}.json").read_text())

    main = {r["group"]: r for r in csv_rows(outputs["primary.csv"])}
    summary = main["All"]
    primary = next(
        row
        for row in json.loads((results / "manifest.json").read_text())["runs"]
        if row["name"] == "primary"
    )
    indices = primary["ids"]
    if indices != list(range(min(indices), max(indices) + 1)):
        raise ValueError("List discontinuous IDs explicitly")
    first = episode(min(indices))
    settings = first["settings"]
    server = json.loads(
        (results / "servers" / (first["server_sha256"] + ".json")).read_text()
    )
    boot = server["launcher"]
    hardware = csv_rows(outputs["hardware.csv"])
    if {r["server_sha256"] for r in hardware} != {first["server_sha256"]}:
        raise ValueError("Describe each distinct deployment")
    gpu = hardware[0]
    log = (results / "servers" / (first["server_sha256"] + ".txt")).read_text()
    (driver_cuda,) = re.findall(r"CUDA Version: (\d+\.\d+)", log)
    (launch_line,) = [line for line in log.splitlines() if line.startswith("{")]
    if json.loads(launch_line) != boot or not all(
        item in log
        for item in [
            gpu["device"],
            gpu["driver"],
            gpu["memory_mib"] + "MiB",
            *server["resolved_fields"][1:],
            "unquantized [w=bfloat16]",
            "FLASH_ATTN [kv_cache=bfloat16]",
        ]
    ):
        raise ValueError("Server log and episode receipt differ")
    parsed = data("primary-parser")
    cap = next(s for s in parsed["stops"] if s.startswith("Reach max steps")).split()[
        -1
    ]
    repeat_limit = next(
        s for s in parsed["stops"] if s.startswith("Same action")
    ).split()[-2]
    parse_limit = next(
        s for s in parsed["stops"] if s.startswith("Failed to parse")
    ).split()[-2]
    exit_failures = len(parsed["stops"]["exit"]["fail_ids"])
    primary_judges = data("primary-judges")
    (primary_api,) = primary_judges["response_models"]["primary"]
    (secondary_api,) = primary_judges["response_models"]["secondary"]
    judge_params = primary_judges["request_settings"]
    effort = judge_params["primary"]["output_config"]["effort"]
    calls = primary_judges["call_counts"]
    invalid = primary_judges["failed_calls"]
    n_semantic = primary_judges["eligible"]
    votes = (calls["primary"] - invalid["primary"]) // n_semantic
    secondary_temperature = judge_params["secondary"]["generationConfig"]["temperature"]
    isolation = data("isolation")
    headline, original, omitted = isolation["estimates"]
    fresh = isolation["admin_reset"]
    records = fresh["initial_views"]
    if not all(
        r["original"]["sync_warning"]
        and not r["replacement"]["sync_warning"]
        and r["original"]["messages_sha256"] != r["replacement"]["messages_sha256"]
        for r in records
    ):
        raise ValueError("Inspect the first administrator views")
    sites = []
    for name in ("Admin", "Shopping", "Forum", "GitLab", "Map", "All"):
        r = main[name]
        sites.append(
            f"| {name} | {r['successes']}/{r['n']} | {float(r['success_pct']):.2f}% | {r['steps_per_episode']} | {r['exits']} | {r['limits']} |"
        )
    site_table = "\n".join(sites)
    categories = csv_rows(outputs["failure-review.csv"])
    counts = {r["category"]: int(r["count"]) for r in categories}
    failure_n = sum(counts.values())
    review = json.loads((results / "failure-review.json").read_text())
    (store,) = (r for r in review if r["quote"] == "Create Store")
    failure_decisions = sum(len(episode(r["task_id"])["steps"]) for r in review)
    from grader_audit import findings

    audit_text = findings(
        data("reader-audit"),
        json.loads((results / "related-study.json").read_text()),
        summary,
        cap,
        data("author-reading"),
    )
    answers = data("primary-answers")
    (stopped,) = (r for r in answers["tasks"] if r["task_id"] in answers["changed_ids"])
    (literal,) = stopped["reference"]["must_include"]
    reviews = data("review-counts")
    cases = reviews["observations"]
    off, on, other = (cases[n] for n in ("primary", "native", "repeat"))
    (displayed,) = on["counts"]
    (customer,) = other["counts"]
    if not (
        reviews["task_id"] == stopped["task_id"]
        and off["first_messages"] == on["first_messages"] != other["first_messages"]
        and not off["counts"]
        and on["path"].endswith("/review/product/pending/")
        and "/customerId/" in other["path"]
        and on["score"] == off["score"] == 1
        and other["score"] == 0
        and str(displayed) == literal
        and on["termination"] == other["termination"] == "exit"
        and literal in on["command"]
        and str(customer) in other["command"]
    ):
        raise ValueError("Inspect the review count evidence")
    form = data("draft-state")
    actual, price = [r["literal"] for r in form["draft_literals"]]
    required, amount = [r["literal"] for r in form["reference"]]
    (stopped_na,) = (
        r
        for r in data("primary-answer-sources")["tasks"]
        if r["task_id"] in primary_judges["binary_disagreement_ids"]
    )
    if not (stopped_na["source"] == "runner" and stopped_na["reference_na"]):
        raise ValueError("Check answer provenance")
    (extra,) = (
        row
        for row in data("forum-state")
        if row["score"] and len(row["distinct_observed_comment_paths"]) > 1
    )
    route = data("primary-route-069")
    control = data("place-checks")
    minutes = control["id69_minutes"]
    route_times = [f"{m // 60} h {m % 60} min" for m in minutes[:2]]
    retry_ids = [
        data(k[:-5])["task_id"] for k in sorted(outputs) if k.startswith("interrupted-")
    ]
    rules, semantic = main["Rules"], main["Semantic"]
    comparison = comparisons(outputs, results)
    if "exit-screen.json" in outputs:
        from exit_probe import findings as exit_findings

        comparison += "\n\n" + exit_findings(data("exit-screen"))
    fixture = data("fixture")
    from order_findings import findings as order_findings
    from shipment_case import findings as shipment_findings

    groups = {g: data(g) for g in ("G1", "G3a", "G3b") if g + ".json" in outputs}
    pilot = order_findings(groups)
    if "shipment-write.json" in outputs:
        pilot += "\n" + shipment_findings(data("shipment-write"))
    if "address-grade.json" in outputs:
        from address_grade import findings as address_findings
        from company_cases import findings as company_findings

        pilot += "\n\n" + address_findings(data("address-grade"))
        pilot += "\n\n" + company_findings(data("address-grade")["company_cases"])
    if "order-history.json" in outputs:
        from order_history import findings as history_findings

        pilot = history_findings(data("order-history")) + "\n\n" + pilot
    grid = data("first-order-grid")
    records = {r["lite_id"]: r for r in grid["records"]}
    (mismatch,) = grid["mismatches"]
    target = records[mismatch]
    missing = [i for i in (113, 114) if i in grid["unknown"]]
    if len(missing) != 2:
        raise ValueError("Revisit intermediate observations")

    prefix = ""
    if "stability.json" in outputs:
        from address_case import findings as case_findings
        from stability import findings

        devices = data("replication")["hardware"]
        register = csv_rows(outputs["replication.csv"])
        base_keys = {row["server"] for row in register if row["run"].startswith("suite")}
        prefix = findings(data("stability"), {k: devices[k] for k in base_keys})
        if "thinking42-sites.csv" in outputs:
            draw = {r["group"]: r for r in csv_rows(outputs["thinking42-sites.csv"])}["All"]
            if len(data("stability")["runs"]) != 3 or int(draw["n"]) != len(indices):
                raise ValueError("Expected three complete runs and a full thinking comparison")
            from replication import conditions

            seed = conditions()["thinking42"]["seed"]
            keys = {row["server"] for row in register if row["run"] == "thinking42"}
            setups = sorted({
                f"{h['device']} with driver {h['driver']}, vLLM {h['engine']}, "
                f"PyTorch {h['torch']} and CUDA {h['cuda']}"
                for h in (devices[key] for key in keys)
            })
            prefix += (
                f"With native thinking enabled in a [separate run](tables/thinking42-sites.csv) at seed {seed}, "
                f"the model passed {draw['successes']} of {draw['n']} tasks. "
                f"This run used {' and '.join(setups)}. "
                "The mean and interval use only the three runs with native thinking disabled.\n\n"
            )
            attempt = data("thinking42-exclusion")
            prefix += (
                f"An [earlier attempt](tables/thinking42-exclusion.json) stopped after "
                f"{len(attempt['completed'])} completed tasks with Lite {ids(attempt['in_flight'])} "
                "in progress. Following the rule for interrupted actions, "
                f"we replaced all {attempt['fresh_services']} active "
                "application instances and restarted the full draw. No earlier grade carried over.\n\n"
            )
        overlap = data("discovery-overlap")
        overlap_counts = overlap["counts"]
        peaks = overlap["peak_episodes"]
        prefix += (
            f"With seed {overlap['seed']}, the discovery and fresh runs [shared {overlap_counts['both']} passes](tables/discovery-overlap.json). "
            f"Another {overlap_counts['discovery_only']} passed only in discovery "
            f"and {overlap_counts['fresh_only']} only in the fresh run. First-request message hashes matched on "
            f"{len(overlap['equal_first_requests'])} tasks. Peak concurrent episodes rose from {peaks['discovery']} "
            f"to {peaks['fresh']}. Application history, task order, device and browser handling also changed. "
            "The comparison is descriptive.\n\n"
        )
        if "wishlist-exposure.json" in outputs:
            from wishlist_case import findings as wishlist_findings

            prefix += wishlist_findings(data("wishlist-exposure")) + "\n\n"
        prefix += case_findings(data("address-write")) + "\n\n"
        if "cancellation.json" in outputs:
            from cancellation_case import findings as cancellation_findings

            prefix += cancellation_findings(data("cancellation")) + "\n\n"
        if "readiness.json" in outputs:
            from readiness import findings as readiness_findings

            prefix += readiness_findings(data("readiness")) + "\n\n"
        prefix += "## Discovery run\n\n"
    return f"""# WebArena-Lite evaluation

{prefix}**{boot["model"]} passed {headline["successes"]} of {headline["n"]} tasks in the discovery run ({float(headline["success_pct"]):.1f}%).** The model ended {int(summary["exits"]) - exit_failures} of the {headline["successes"]} passes and {exit_failures} of the {int(summary["n"]) - int(headline["successes"])} failures with an explicit exit. Exit alone is a poor diagnostic of failure. Only {summary["limits"]} episodes used the full budget.

## Protocol

| Component | Executed configuration |
|---|---|
| Checkpoint | `{boot["model"]}` at `{boot["revision"]}` |
| Inference | {gpu["device"]}, driver {gpu["driver"]} (`nvidia-smi` CUDA {driver_cuda}), PyTorch {gpu["torch"]} (built for CUDA {gpu["cuda"]}), vLLM {gpu["engine"]} |
| Precision | Unquantized BF16 weights, KV cache and convolution cache. The recurrent state uses FP32. |
| Harness | WebAgent-R1 Eval at `{first["harness"]}`, Lite IDs {min(indices)}–{max(indices)} |
| Observation | WebRL viewport HTML in Chromium {first["reset"]["browser_version"]}. Earlier pages become placeholders. Prior assistant replies remain. |
| Generation | Checkpoint chat template, native thinking off, seed {settings["seed"]}, temperature {settings["temperature"]}, top-p {settings["top_p"]}, top-k disabled. Up to {settings["max_tokens"]:,} new tokens in a {server["served_model"]["max_model_len"]:,}-token context. |
| Stopping | Model exit, {repeat_limit} identical replies, {parse_limit} consecutive parse failures or {cap} decisions. Decisions include exits and exclude synthetic stops. |

Each task used a fresh browser context and the prescribed logins. The discovery run started with unspecified application history and retained changes across tasks. Shopping and GitLab used repackaged site images. For the two scoring retries, the adapter wrapped the scalar rubric in a list on Lite {retry_ids[0]} and read the browser error document in place on Lite {retry_ids[1]}. Only completed episodes count.

Advanced Reporting led to external documents on Lite {ids(fresh["task_ids"])}. We repeated each affected task once, in sequence on a single fresh instance of the same image, with a browser rule blocking external redirects. All other episodes retained their original grades. The original pass gave {original["successes"]}/{original["n"]} ({original["success_pct"]}%). Omitting the affected tasks gave {omitted["successes"]}/{omitted["n"]} ({omitted["success_pct"]}%). The replacements also started without the synchronization warning seen in each original input.

## Results by starting site

| Site | Passed | Rate | Mean decisions | Exits | At limit |
|---|---:|---:|---:|---:|---:|
{site_table}

Across {int(summary["steps"]):,} decisions the model averaged {float(summary["prompt_per_step"]):,.2f} prompt tokens and {summary["generated_per_step"]} generated tokens. Requests averaged {summary["mean_request_s"]} s including transport. Request and browser work together averaged {summary["mean_request_and_browser_s"]} s per decision, excluding login and grading. The browser measurement includes the observation delay.

The parser rejected {summary["invalid"]} replies ({summary["invalid_pct"]}%). Of these, {parsed["rejected_literal_wait"]} used the literal `Wait` form suggested by the prompt. The next input had identical HTML in {parsed["wait_then_identical_html"]} cases. Generating the prompt examples from passing parser tests would remove this inconsistency. Separately, {summary["repeat_stops"]} episodes stopped on repetition and {summary["parse_stops"]} on consecutive parse failures. Replaying only the stopping rule with one extra step would allow another action in {len(parsed["can_continue_failed_ids"])} failed episodes.

## What the next order task displayed

Of {grid["n"]} discovery tasks starting in the administrator site, {len(grid["shown"])} showed an identifiable order grid (Lite {ids(grid["shown"])}). The other {len(grid["unknown"])} are unknown. The first grid showed an active filter in {len(grid["active"])} case. In Lite {mismatch} the request named order {target["requested"]}. At decision {target["first_grid"]["step"]}, the grid showed only order {target["first_grid"]["order"]}. At decision {target["first_step"]} the detail page was for {target["first_open"]}. Lite {ids(missing)} showed no intervening order grid. The observed sequence motivated a controlled test of the saved view.

### Could the saved view be isolated?

On disposable copies of a single post-cancellation snapshot, the saved administrator view survived a new login. The first order grid contained {fixture["arms"]["retain"]["rows"]} row with the filter retained and {fixture["arms"]["clear"]["rows"]} with it cleared. Repeated grid text and row order matched within each condition. A script reached the requested order from each view. The native tracking update on a separate copy passed the released check and appeared only on the requested record in an independent read. These scripted controls establish that both views allow access to the target.

The slowest of {fixture["timed"]} restores took {fixture["max_s"]:.2f} seconds through a rendered grid (mean {fixture["mean_s"]:.2f}). This selects {fixture["pairs"]} seed pairs under the [study plan](study-plan.md). The [readiness check](order_fixture.py) includes both the database and the search index.

{pilot}

## What the scorer accepted

The agent passed {rules["successes"]}/{rules["n"]} tasks graded entirely by local rules. The remaining {n_semantic} ({main["Answer"]["n"]} answers and {main["Page"]["n"]} page checks) used the released semantic prompt with substitute judges on saved answers or selected page text. The primary judge, `{primary_api}`, used default sampling and adaptive thinking at {effort} effort on {ids(primary_judges["call_dates_utc"]["primary"])} UTC. Each task received {votes} valid votes. Only a full match counted toward the majority. Exact labels were unanimous on {primary_judges["primary_exact_unanimous"]}/{n_semantic}, and binary votes on {primary_judges["primary_binary_unanimous"]}/{n_semantic}. The primary judge yielded {semantic["successes"]}/{n_semantic} passes after local checks. At temperature {secondary_temperature}, `{secondary_api}` gave {primary_judges["secondary_successes"]}/{n_semantic}, or {primary_judges["combined_secondary_successes"]}/{headline["n"]} overall. Failed calls ({invalid["primary"]} primary, {invalid["secondary"]} secondary) were excluded and retried.

The judges agreed on {primary_judges["binary_agreements"]}/{n_semantic}. The secondary judge alone accepted both disputed answers. On Lite {stopped_na["task_id"]}, the runner supplied a repetition notice. Failure to finish does not establish that the request was impossible. On Lite {form["task_id"]}, the draft named order {actual} and ${price} in place of {required} and ${amount}. We retained both primary failures.

Lite {stopped["task_id"]} asked for a count. The digit {literal} in the runner's repetition notice satisfied the required substring. Replacing the forced answer with an empty string changed this score from {stopped["released_score"]} to {stopped["blank_diagnostic_score"]}. The reported rate retains the original rule.

With native thinking on, Lite {reviews["task_id"]} started from identical messages and passed again. This time the agent opened Pending Reviews, saw {displayed} in the record count and answered explicitly. In the seed repeat with thinking off, the agent saw different initial messages and reported {customer} from a single customer's reviews. A score alone hides the distinction between accidental credit, a supported answer and a count taken from the wrong list.

{audit_text}

{comparison}

## Where to intervene

The [failure analysis](tables/failure-review.csv) covers {failure_decisions} decisions in {failure_n} failures sampled by a fixed hash order. Each label links to a decision and an exact excerpt. The sample contained {counts["Wrong target"]} wrong targets, {counts["Failure to recover"]} failures to recover, {counts["Incomplete evidence"]} incomplete evidence chains, {counts["Incorrect value"]} incorrect values, {counts["Reference mismatch"]} possible reference mismatches, {counts["Unverified completion"]} unverified completion and {counts["Incorrect reading of visible evidence"]} misreading of visible evidence.

On Lite {store["task_id"]}, a request to discount shirts led to **{store["quote"]}** at decision {store["decision"]}. A validation error remained after attempts to save. The trace leaves store creation unconfirmed. Lite {extra["task_id"]} passed despite {extra["post_clicks"]} Post clicks and {len(extra["distinct_observed_comment_paths"])} distinct new comment paths with matching text and increased counts. An agent could record the intended object and expected change before acting, then check the resulting object and count before retrying a write.

The environment can also change what counts as a plausible answer. In scripted controls for Lite {route["task_id"]}, the same Philadelphia query yielded {route_times[0]} or {route_times[1]} depending on the map view. {outputs["map-observation.md"].strip()} A routing benchmark could record the intended destination identifier and check it alongside the reported time.
"""


def comparisons(outputs, results):
    settings = json.loads(outputs["native-paired.json"])
    first = settings["blocks"][0]
    repeat = json.loads(outputs["repeat-paired.json"])
    if settings["unpaired_ids"] or repeat["unpaired_ids"]:
        raise ValueError("Missing paired comparisons")
    baseline = first["primary"]
    if (
        first["ids"] != repeat["blocks"][0]["ids"]
        or baseline != repeat["blocks"][0]["primary"]
    ):
        raise ValueError("Unmatched repeated sample")
    matched = csv_rows(outputs["matched.csv"])
    if [int(r["lite_id"]) for r in matched] != first["ids"]:
        raise ValueError("Unmatched task table")
    common = [r for r in matched if int(r["same_initial_messages"])]
    conditions = ("primary", "native", "repeat")
    scores = [sum(int(row[c + "_score"]) for row in common) for c in conditions]
    example = f"{first['ids'][0]:03}.json"
    sampling = [
        json.loads((results / c / example).read_text())["settings"] for c in conditions
    ]
    primary_seed, thinking_seed, other_seed = [s["seed"] for s in sampling]
    if primary_seed != thinking_seed or other_seed == primary_seed:
        raise ValueError("Unexpected paired seeds")
    thought = first["variant"]
    cost = thought["total_generated"] / baseline["total_generated"]
    repeated = repeat["blocks"][0]
    graph, venue = json.loads(outputs["thinking-gains.json"])
    equal = next(
        row for row in settings["blocks"] if row["block"] == "initial_messages_equal"
    )
    (lost,) = first["lost_ids"]
    if (
        set(first["gained_ids"]) != {graph["task_id"], venue["task_id"]}
        or graph["task_id"] not in repeated["gained_ids"]
        or graph["same_first_messages"]
        or not venue["same_first_messages"]
        or equal["gained_ids"] != [venue["task_id"]]
        or lost not in json.loads(outputs["audit.json"])["disagreement_ids"]
        or not all(
            venue[name]["stop"].startswith("Reach max steps")
            for name in ["primary", "native"]
        )
    ):
        raise ValueError("Inspect paired gain and loss attribution")
    # Inspect the first episode with a full streak of malformed exit commands.
    parser = json.loads(outputs["native-parser.json"])
    grouped = {}
    for row in parser["rejected_exit_replay"]:
        if row["finish"] == "stop" and row["accepted_with_closing_parenthesis"]:
            grouped.setdefault(row["task_id"], []).append(row["decision"])
    cases = []
    for task, turns in grouped.items():
        episode = json.loads((results / "native" / f"{task:03}.json").read_text())
        if episode["stop"].startswith("Failed to parse") and turns == list(
            range(turns[0], len(episode["steps"]) + 1)
        ):
            cases.append((task, turns))
    task, turns = cases[0]
    lines = []
    for label, metrics, gains, losses in [
        (f"Off, seed {primary_seed}", baseline, "–", "–"),
        (
            f"On, seed {thinking_seed}",
            first["variant"],
            len(first["gained_ids"]),
            len(first["lost_ids"]),
        ),
        (
            f"Off, seed {other_seed}",
            repeat["blocks"][0]["variant"],
            len(repeat["blocks"][0]["gained_ids"]),
            len(repeat["blocks"][0]["lost_ids"]),
        ),
    ]:
        lines.append(
            f"| {label} | {metrics['successes']}/{metrics['n']} | {gains} | {losses} | {metrics['generated_per_step']} | {metrics['mean_request_s']} |"
        )
    table = "\n".join(lines)
    return f"""## Native thinking and sampling variation

A set of {len(matched)} single-site information requests spans the sites and both grading methods. The sample was chosen for coverage, so the comparison is descriptive. The first contrast switches on native thinking within the same output limit and retains the prompt’s request for reasoning. The second changes only the sampling seed in the policy settings. Gains and losses compare the same tasks with their primary outcomes.

| Thinking | Passed | Gains | Losses | Tokens out per decision | Request time (s) |
|---|---:|---:|---:|---:|---:|
{table}

Thinking used {cost:.1f} times as many generated tokens in total, including {thought["reported_reasoning_tokens"]:,} reasoning tokens. The thinking run differed on {first["outcome_flips"]} grades, the seed repeat on {repeated["outcome_flips"]}. On the {len(common)} tasks with identical initial messages across all settings, the respective pass counts were {scores[0]}, {scores[1]} and {scores[2]}. The runs were sequential and hidden site state could vary.

On Lite {graph["task_id"]}, the primary run read the contributor graph for `{graph["primary"]["project"]}`. The thinking run found `{graph["native"]["project"]}` and named the reference contributor with {graph["native"]["observed_commits"]} commits visible. Their initial inputs differed, and the seed repeat also passed this task with thinking off. Among the {len(equal["ids"])} pairs with matching initial messages, the sole gain was Lite {venue["task_id"]}. Both runs saw errors opening the map object and reached the step limit. The thinking run ended on search results. The name “{venue["required_name"]}” in the sidebar satisfied the check even there. The task asked for the description page. The only loss was the disputed Lite {lost} pass.

Lite {task} illustrates how a long reply can fail before grading. With native thinking on, decisions {turns[0]}–{turns[-1]} attempted to exit. Each generation ended normally. In offline replay, appending a closing parenthesis to each of those {len(turns)} commands made it parse as an exit. The scorer received a parsing-failure notice. The replay tests syntax only and leaves the grade unchanged."""
