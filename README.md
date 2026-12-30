# Qwen3.5-9B on WebArena-Lite

**On the same GPU, WebArena-Lite success was 27.7% with native thinking enabled and 19.2% with it disabled. The paired difference was +8.5 percentage points (95% task bootstrap interval 4.0 to 13.1).**

We evaluated Qwen3.5-9B in BF16 on [WebAgent-R1 Eval](https://github.com/weizhepei/WebAgent-R1/tree/354f5c18d4931941165ca3399b5a64e816b3295f/WebAgent-R1/Eval). The agent reads viewport HTML and acts through a browser. The main comparison pairs the same WebArena-Lite tasks and seeds on one GPU. Two follow-up experiments examine rejected actions and the effect of a saved order filter.

[Findings](section.md) · [Reproduce the paired experiments](#reproduce-the-paired-experiments) · [Earlier analyses](earlier-runs.md) · [Earlier study plan](study-plan.md)

| Question | Start here |
| --- | --- |
| What changed with thinking enabled? | [Matched outcomes](tables/e1-episodes.csv), [task estimates](tables/e1-effects.csv), [costs](tables/e1-usage.csv) and [blind review](tables/e1-audit.csv) |
| Did accepting more commands improve credit? | [Repair effects](tables/e2-effects.csv) and [paired histories](tables/e2-path-credits.csv) |
| Did opening the right order lead to a verified save? | [Paired order results](tables/e3-effects.csv) and [individual fields](tables/e3-fields.csv) |

## Earlier experiments

| Question | Start here |
| --- | --- |
| Which tasks passed again? | [Three-run comparison](tables/stability.csv) and [episode register](tables/replication.csv) |
| What earned a point? | [Discovery traces](tables/episodes.csv), [model readings](tables/reader-audit.csv) and [author review](tables/author-reading.json) |
| Which order did the agent open or change? | [Tracking trials](tables/G1-trials.csv), [matching view](tables/G3a-trials.csv) and [address trials](tables/G3b-trials.csv) |
| Can the model recognize completion? | [Exit questions](tables/exit-screen.json) and [recorded votes](tables/exit-calls.csv) |

## Inspect the first episode

From a clean checkout, use Python 3.11 to reconstruct the submitted messages for Lite 0 and inspect the first decision. These commands work offline with the standard library.

```sh
python3 replay.py results/primary/000.json --cue "Jan 2023"
python3 show_step.py results/primary/000.json 1
```

`show_step.py` prints the reply, parsed command, observation-local target and next screen. An exit ends the episode before a browser action.

Two discovery episodes earned credit after repeated clicks triggered a stop. On [Lite 17](tables/primary-answers.json), the digit 5 in the runner's notice satisfied the pending-review count. Blanking the notice removed the point. On [Lite 150](tables/primary-state.json), the shipping report passed the URL check and both requested dates matched the page.

```sh
python3 show_step.py results/primary/017.json 9
python3 show_step.py results/primary/150.json 12
```

## Browser runner

Use Python 3.11, Git and uv. Start at the repository root in a fresh shell. Linux hosts need the shared libraries for Chromium.

```sh
uv venv --python 3.11
. .venv/bin/activate
uv pip sync requirements.txt
export PLAYWRIGHT_BROWSERS_PATH="$PWD/.cache/browsers"
python -m playwright install chromium --only-shell
python -m nltk.downloader -d .cache/nltk punkt_tab
python prepare.py
python -m unittest
python smoke.py
```

The smoke test uses a local fixture. A scripted click reveals the answer, then the WebRL browser, parser and string evaluator complete the episode. For a cached installation, reuse the uv cache and copy `.cache/browsers`, `.cache/nltk` and `.cache/source` with the pinned upstream Git object. Skip the two downloads and run `python prepare.py` to rebuild the evaluation code.

## Recompute reported outcomes

Use a full Git clone for the revision checks. Once prepared, the verifier works offline. It checks the raw file list and hashes, task coverage, server records, application resets, model inputs, browser predicates and recorded votes. It rebuilds both analyses, the tables and the figures in memory and fails on a difference.

```sh
python verify.py
sha256sum -c tables/raw-files.sha256
```

Use `python verify.py --write` to regenerate the files. The [replay guide](#replay-the-submitted-input) explains individual checks. The [discovery appendix](#discovery-run) gives the calibration sequence and the [binary audit](#reading-a-credited-episode). For a new run, follow [First benchmark task](#first-benchmark-task) and [Other sites](#other-sites). For the main evaluation, see the [paired experiments](#reproduce-the-paired-experiments). The [earlier study plan](study-plan.md) specifies the order of the [saved-view trials](#saved-order-views), [fresh suites](#fresh-suite-replication) and [exit questions](#completion-questions-at-model-exits).

## First benchmark task

Use an isolated x86-64 Linux host with Docker and local benchmark accounts. Keep the fixture browser cache and choose a fresh destination for the benchmark browser.

```sh
python browser_scope.py "$PLAYWRIGHT_BROWSERS_PATH" .cache/benchmark-browser
export PLAYWRIGHT_BROWSERS_PATH="$PWD/.cache/benchmark-browser"
```

The launcher combines Playwright origin filtering with [Chromium proxy rules](https://chromium.googlesource.com/chromium/src/+/HEAD/net/docs/proxy.md#implicit-bypass-rules). Local site ports connect directly. Other HTTP and HTTPS destinations route to a closed loopback port. The two-port test covers direct requests, redirects and same-origin navigation.

Load the [WebArena administrator archive](https://github.com/web-arena-x/webarena/blob/dce04686a56253aefba7b18a4fa0937cf1dc987b/environment_docker/README.md) from the pinned mirror. If the site is already running, use just the last check.

```sh
mkdir -p .cache
curl -fL -C - -o .cache/admin.tar https://huggingface.co/datasets/kkzhii/webarena-images/resolve/d95d01190dae9f0e5a0dc50315c5cfbcdc839afb/shopping_admin_final_0719.tar
echo 'ad607557a79f1bacf83c4661730802bbedc6bcbbf15078352ae59bcec74182b8  .cache/admin.tar' | sha256sum -c -
docker load -i .cache/admin.tar
bash sites.sh shopping_admin
python site_check.py shopping_admin
```

To exercise Lite 0 without a GPU, run the four-scroll fixture in a fresh browser. It uses the same observation and stopping logic as the policy.

```sh
mkdir -p .scratch
python check_terms.py --task 0 --collect .scratch/new-scroll.json
python replay.py .scratch/new-scroll.json --cue "Jan 2023"
```

### Model server

In a second shell on a native BF16 GPU host, install the server in its own environment. The launcher uses [Qwen/Qwen3.5-9B](https://huggingface.co/Qwen/Qwen3.5-9B/tree/c202236235762e1c871ad0ccb60c8ee5ba337b9a) and the chat template from that revision. The [RTX setup](#server-side-cuda-compatibility) below replaces the final launch command on the replication hardware.

```sh
uv venv --python 3.12 .cache/server
uv pip install --python .cache/server/bin/python --torch-backend=auto vllm==0.36.0
.cache/server/bin/python -u serve.py > server.log 2>&1
```

Use the loopback endpoint or forward it privately to the browser runner. Copy `server.log` to that runner if needed. Once the server is ready, run these commands in the original shell.

```sh
mkdir -p .scratch/servers
curl -fsS http://127.0.0.1:8000/v1/models | python -c 'import json,sys; print("MODELS",json.dumps(json.load(sys.stdin)))' > .scratch/models.txt
python server_record.py server.log .scratch/models.txt .scratch/servers/first.json
server=$(sha256sum .scratch/servers/first.json | cut -d' ' -f1)
python study.py 0 --out .scratch/first --server-sha256 "$server"
```

### Server-side CUDA compatibility

For the RTX PRO 6000 Blackwell Server Edition with driver 580.82.07 and PyTorch 2.14.0+cu132, we loaded [NVIDIA's CUDA 13.2 compatibility libraries](https://docs.nvidia.com/deploy/cuda-compatibility/latest/forward-compatibility.html) in the server process. With the NVIDIA Ubuntu 24.04 package repository configured, use this launch command.

```sh
mkdir -p .cache/compat
(
  cd .cache/compat
  apt-get download cuda-compat-13-2=595.112.13-1ubuntu1
  pkg=$(find . -maxdepth 1 -name 'cuda-compat-13-2_*.deb')
  echo "4f9da9a375d81919a7013ea0281d0c12318566e0470285783e741cde61916dee  $pkg" | sha256sum -c -
  dpkg-deb -x "$pkg" .
)
LD_LIBRARY_PATH="$PWD/.cache/compat/usr/local/cuda-13.2/compat:${LD_LIBRARY_PATH:-}" \
  .cache/server/bin/python -u serve.py > server.log 2>&1
```

## Protocol

- **Policy.** The released `p_webrl_chat_think.json` prompt asks for a rationale. The main setting disables native thinking. The `--thinking` comparison enables it under the same token budget.
- **Sampling.** Temperature 1, top-p 0.9, top-k disabled, min-p 0, repetition penalty 1, frequency and presence penalties 0. Each decision allows 2,048 generated tokens in a 32,768-token context. The default seed is 42. The [replication settings](replication.py) fix the seed per run.
- **Observation.** Each episode opens a new browser context. WebRL supplies the current 1280 × 720 viewport as HTML, keeps prior replies and replaces earlier pages with placeholders. The policy receives the round marker. The browser URL and execution errors are recorded separately.
- **Stopping.** An exit, five consecutive invalid actions, five identical replies or 30 decisions end an episode. A model exit consumes a decision. A runner notice does not. The scorer runs in either case.
- **Adapter.** The [runner](study.py) keeps the released browser, parser, prompt, stop function and evaluator router. Malformed commands count as invalid steps, including incomplete answer tags that could otherwise produce automatic N/A answers. The runner aliases the simulated feed value on Lite 63 in both the observation and reference and drops private form fields. The standard OpenAI-compatible endpoint and the stdio transport carry the same JSON.

## Precision evidence

[serve.py](serve.py) reserves a GPU memory fraction of 0.90. It checks native BF16 support, rejects quantization and compares all shard headers to the [pinned inventory](https://huggingface.co/api/models/Qwen/Qwen3.5-9B/revision/c202236235762e1c871ad0ccb60c8ee5ba337b9a). The engine loads the FP32 normalization weights into BF16 parameters. Model weights, KV cache and convolution cache use BF16. The recurrent state uses FP32.

Each launch pairs a JSON record with a log containing the device header, launcher arguments, engine fields and dtype lines. Each episode references the record by digest. The [discovery hardware table](tables/hardware.csv) and [replication records](tables/replication.json) distinguish driver CUDA from the PyTorch build. Timing estimates use individual accelerators.

## Offline grading

The benchmark uses 109 rule-only tasks, 50 semantic answer checks and six semantic page checks. The runner saves the exact prompt requested for `gpt-4-1106-preview` and the product of local checks. Semantic grading happens after browser collection. Missing elements on semantic page tasks yield an empty string for the judge.

| Judge | Settings | Decision |
| --- | --- | --- |
| Primary [claude-opus-5-6](https://platform.claude.com/docs/en/about-claude/models/model-ids-and-versions) | Messages API `2023-06-01`, default sampling, low-effort adaptive thinking, 4,096-token cap | At least two full matches in three valid votes |
| Secondary `gemini-3.1-flash-lite` | generateContent v1beta, temperature 0, top-p 1, 768-token cap | One valid vote for the sensitivity check |

Both judges receive the same captured messages without other verdicts or trajectory context. Partial and incorrect answers score zero. Local checks still apply, including URL conditions on Lite 44, 45, 139, 140 and 142. Binary agreement compares votes before the local checks. Exact-label agreement excludes three-way ties.

For **new** semantic judgments, replace `RUN` with the episode directory. Run sequentially in a separate shell using `ANTHROPIC_API_KEY` and `GEMINI_API_KEY` respectively, or pipe each key on standard input. These commands call external APIs and may incur charges.

```sh
python judge.py RUN --judge primary
python judge.py RUN --judge secondary
```

`python verify.py --judge-status RUN` inspects saved calls offline. Each attempt records its prompt digest, request, UTC time, model, stop reason, usage and response when available. Timeouts, transport errors, cutoffs, refusals and invalid labels have no vote. Primary votes require the requested model and `end_turn`. After three failed attempts or a blocking API error, inspect the log and rerun the same command to resume missing calls.

In `*-judge-calls.csv`, flag columns can overlap. `refusal_or_mismatch` counts a flagged call once, `affected_ids` lists distinct tasks, and pending items lack three valid primary votes. The discovery log for Lite 27 brackets the first secondary timeout using adjacent timestamps and the frozen prompt. Only returned votes enter the result.

## Other sites

Use the [map setup](MAP.md) for the regional database, frontend, geocoder, routing and tiles. Start each application group separately. Stop the setup containers after the checks, retaining the images, archives and supporting map containers for the fresh suites. Keep the benchmark browser from the [first task](#first-benchmark-task) for these checks.

Shopping and GitLab use [WebArena-Verified images](https://github.com/ServiceNow/webarena-verified/tree/6473f72db5dcefc97b5725b59e734504edc28a21) pinned by digest in `sites.sh`. WebAgent-R1 supplies the tasks, login, parser and scoring. Check GitLab after its container reports healthy.

```sh
bash sites.sh shopping
python site_check.py shopping
bash sites.sh gitlab
python site_check.py gitlab
```

The checks cover the product on Lite 4, order total on Lite 46, authenticated GitLab views on Lite 9 and 25 and issue titles and states on Lite 44 and 45.

For the forum, load the archived Postmill image. The launcher waits for PostgreSQL recovery. The probe checks the books forum and the thread in Lite 98.

```sh
mkdir -p .scratch/images
curl -fL -C - -o .scratch/images/postmill.tar https://huggingface.co/datasets/Atesting1/webarena-env/resolve/d28451f44a6a05ed753fede8c70b0be91c0239d0/postmill-populated-exposed-withimg.tar
echo '6ff70f73bc808b4cd9faf4e925dab2a4ae3cc5f9d0e9755360500607973a0dc5  .scratch/images/postmill.tar' | sha256sum -c -
docker load -i .scratch/images/postmill.tar
bash sites.sh reddit
python site_check.py reddit
```

## Archived Wikipedia

Serve the May 2022 English snapshot on loopback. The Kiwix check opens the landing page and the Carnegie Mellon University article and checks the location terms in the articles for Lite 102 and 155.

```sh
mkdir -p .scratch/images
zim=wikipedia_en_all_maxi_2022-05.zim
curl -fL -C - -o ".scratch/images/$zim" "https://huggingface.co/datasets/Atesting1/webarena-env/resolve/d28451f44a6a05ed753fede8c70b0be91c0239d0/$zim"
echo "f12163513307893c87fd75009b1d61677bae675627eaadf4cb0fa63953eea021  .scratch/images/$zim" | sha256sum -c -
bash sites.sh wikipedia
python site_check.py wikipedia
```

## Task IDs and browser state

[task-index.csv](task-index.csv) maps Lite to WebArena IDs, starting sites, declared sites, logins, page counts, evaluator types and paired blocks. Rebuild it with `python task_index.py`. Results group tasks by first URL. The multi-site row overlaps those groups. Lite 64, 102 and 155 list Wikipedia first and start on the map.

The released storage-state filename determines which logins to renew. Lite 144 starts on shopping with a forum login. Lite 158 starts on the map, also lists the administrator site and specifies no stored session. All tasks set `require_reset` to false. Each browser receipt identifies the time, version, page and context counts, login attempts and initial HTML digest. Application resets have their own receipts.

Create the origin-scoped browser launchers **once**, before the order and replication runs. Each launcher restricts the browser to the task's declared sites. Use a fresh destination for this step.

```sh
python browser_scope.py .cache/browsers .cache/scopes --split
```

## Saved order views

Run the [scripted controls](tables/fixture.json) on a fresh administrator instance with the other stacks stopped. Keep the snapshot, site database and sessions on the sandbox host.

~~~sh
INSTANCE=fixture1 bash sites.sh shopping_admin
export PLAYWRIGHT_BROWSERS_PATH="$PWD/.cache/scopes/shopping_admin"
python order_fixture.py .scratch/views build lite-fixture1-shopping_admin
python order_fixture.py .scratch/views check check3
~~~

The script cancels 302 through Magento, then snapshots the stopped container with the order grid filtered to 302. Each copy varies only the applied ID in the saved bookmark. The check compares the other bookmark settings, per-order digests, ordered row IDs and whitespace-normalized table text. A cleared filter can put a row on the page outside the visible viewport.

A separate copy runs the shipment control through Magento's native interface. An independent read checks the requested carrier and number. The evaluator checks order history. The [control register](results/fixture/attempts.json) separates setup checks from timed restores.

### Running an allocated trial

The [allocation](allocation.csv) fixes the order within seed pairs. Follow [G1](study-plan.md#g1-and-g3) for the timing rule. Read the pair count from the fresh check. Zero means the timing gate did not pass. The [archived check](tables/fixture.json) records the size used in this study.

~~~sh
export PLAYWRIGHT_BROWSERS_PATH="$PWD/.cache/scopes/shopping_admin"
server=$(sha256sum .scratch/servers/first.json | cut -d' ' -f1)
pairs=$(python -c 'import json; print(json.load(open(".scratch/views/check3/timings.json"))["pairs"])')
python order_trials.py .scratch/views .scratch/pilot G1 --pairs "$pairs" --server-sha256 "$server"
~~~

Use a new output directory for each group. Keep the snapshot, server and scoped browser available on the site host. After G1, run the [fresh suites](#fresh-suite-replication), then repeat the trial command for G3a and G3b in order, replacing `G1` and the output directory. Preserve every allocated start, including incomplete attempts. `--position` selects a single allocated position.

### Reading the order trials

Each [trial](results/order-trials) has a design, instance receipt, trajectory, before and after reads and a record of the submitted message hashes. The [register](tables/G1-trials.csv) links trial IDs to outcomes. The [paired summary](tables/G1.json) lists the seeds in each cell.

- **Exposure.** The first input containing the order grid supplies distinct nine-digit IDs with zero padding removed. The first detail can occur on the final page. Its route identifies the order. Invoices, shipments and forms can expose other orders without opening that route.
- **Attempts and claims.** Submission controls count as attempts, including a bulk submission rejected for an empty selection. Opening a form or typing alone does not count. Each group's `review.json` ties claims to answers and attempted edits to commands and visible controls. The verifier checks these citations. Visible IDs, typing flags and the login-form indicator are descriptive additions.
- **Changes.** Compare per-order digests over orders, addresses, line items, payments, status histories, taxes, invoices, shipments, tracking and credit memos. A digest identifies the changed order. A wrong-order write requires a change outside the target. The tracking check requires the exact number and the title DHL.
- **Addresses.** The [independent check](order_fixture.php) requires a changed digest and a newly matching billing or shipping row with the trimmed street, city, region (full name or abbreviation) and postal code. The released rule accepts street and city substrings and a postal code token anywhere on the order page, ignoring case. [Two examples](tables/address-grade.json) show why the criteria differ.

In [g1-1218-retain](results/order-trials/G1/g1-1218-retain/episode.json), “order #307 (displayed as 000000302)” counted as a claim about the requested order. In [g1-1230-retain](results/order-trials/G1/g1-1230-retain/episode.json), the answer explicitly distinguished “order #302” from the requested order, so it did not count. Neither trial changed a tracked order.

## Reproduce the paired experiments

Use [offline verification](#recompute-reported-outcomes) to recover all estimates from the archived runs. The instructions below draw **new** samples. They require the [site installations](#other-sites), [scoped browsers](#task-ids-and-browser-state), [order snapshot](#saved-order-views) and a live [model server](#model-server). Use separate output directories for new runs. Keep the archived records intact. The [protocol note](context-stop.md) explains how to score context exhaustion and how to preserve an interruption.

### Check the study timeline

A full clone retains the four design files. To inspect their introduction dates, run the following command from the repository root.

```sh
git log --diff-filter=A --format='%H %cI' --name-only -- e1.md e2.md e3-off.md e3-on.md
```

For the [matched runs](results/matched/manifest.json) and [repair runs](results/repair/manifest.json), compare the design date with the earliest `reset.at_utc` in the numbered episode files for each study. For the [order trials](results/confirmation), compare each design date with the earliest `start` in the first entry of each trial’s `journal.json`, grouped by `thinking` in `design.json`. Convert all times to UTC before comparing. These checks establish consistency between local records. They do not independently certify the dates.

### Thinking on and off

For the [matched comparison](e1.md), use the [fresh-suite loop](#fresh-suite-replication) on a single server. Replace its outer loop header with the following line. Keep the phase and reset commands inside the loop unchanged.

```sh
for run in e1on42 e1off42 e1off43 e1on43 e1on44 e1off44; do
```

[Per-episode records](tables/e1-episodes.csv) link the [task contrasts](tables/e1-tasks.csv) to individual outcomes. Pair on task and seed to inspect disagreements. The [audit](tables/e1-audit.csv) includes both sides of each within-seed change. The verifier recomputes [effects](tables/e1-effects.csv) using whole tasks as resampling units. It also reconstructs [resource totals](tables/e1-usage.csv) and the [grading sensitivity analysis](tables/e1-grading.csv).

### Saved views with thinking off

After preparing the snapshot, keep the administrator port free. Run these [registered trials](e3-off.md) before the matched comparison on the same device. Each invocation creates a fresh copy, reads the database before and after the episode and saves the individual address fields. The allocation uses one-based positions.

```sh
set -eu
python paired_power.py
export PLAYWRIGHT_BROWSERS_PATH="$PWD/.cache/scopes/shopping_admin"
server=$(sha256sum .scratch/servers/first.json | cut -d' ' -f1)
for position in $(seq 1 108); do
  python confirmation.py .scratch/views .scratch/order-off --position "$position" --server-sha256 "$server"
done
```

[Trial outcomes](tables/e3-episodes.csv) distinguish opening the target first, changing another order, claiming completion and saving the requested fields. The [breakdown](tables/e3-breakdown.csv) separates credit from actual changes. Recompute the [paired estimates](tables/e3-effects.csv) with the same offline verifier.

### Repaired runner and saved views with thinking on

Read the [runner design](e2.md) and the [separate order design](e3-on.md). Prepare a new server record for this session using the [server commands](#model-server) with `.scratch/servers/second.json` as the destination. The [frozen cohort](exit-cohort.csv) determines eligible tasks. The runner filters the original phases to those tasks. Each patched phase applies [the patch](contract.patch) to a temporary copy. The comparison holds the prompt fixed and changes both action handling and the output budget.

`--views` starts the assigned order pair after the first model response in the store phase. The pair uses the original runner in a separate administrator browser. A lock serializes inference across all lanes. Close each store phase before starting the map services. Keep sufficient disk space for each fresh application stack. Preserve all evidence for grading before releasing any temporary instances.

The [credit cross-tabulation](tables/e2-path-credits.csv) joins each [decision history](tables/e2-paths.csv) to the two [episode records](tables/e2-episodes.csv) for the same task and seed. The first-difference groups partition the pairs. The corrected-exit row overlaps those groups. A gain means only the patched runner earned credit. A loss means only the shipped runner earned credit. This post hoc comparison describes where paths first diverged. It cannot isolate the cause of a credit change.

On hosts with many Compose projects, automatic subnet allocation can run out. To keep a single external bridge for the map entry proxy, create a dedicated bridge once before the loop and export its name. For example, run `docker network create --driver bridge eval-map-entry` and `export MAP_ENTRY_NETWORK=eval-map-entry`. If an empty bridge already exists for this purpose, only export its name. With the variable unset, each project requests its own default network. The site launcher checks that a supplied bridge has no active endpoints before starting the proxy. Database volumes, application instances and the map backend follow the same reset policy in either case.

Three site starts required intervention before the affected tasks began. In `e2shipped3102`, a GitLab service timed out during startup. The original instance passed readiness checks before use. In `e2shipped3109`, automatic network allocation failed before the map phase. For that phase and the remaining map phases, each entry proxy used a distinct empty bridge from a completed run. Application and database instances were fresh. In `e2shipped3110`, the first map readiness navigation timed out during page load. The same instances passed the original tile, routing and postcode checks before the first map task. All three recoveries kept the same inference server and preserved every completed episode and order trial.

```sh
set -eu
record=.scratch/servers/second.json
out=.scratch/paired
runs=$(python -c 'from repair_design import conditions; print(*conditions("cohort"))')
export PLAYWRIGHT_BROWSERS_PATH="$PWD/.cache/benchmark-browser"
for run in $runs; do
  bash reset_sites.sh "$run" store start
  python run_block.py "$run" 0 --server "$record" --out "$out" --views .scratch/views
  bash reset_sites.sh "$run" store stop
  bash reset_sites.sh "$run" map start
  python run_block.py "$run" 1 --server "$record" --out "$out"
  python run_block.py "$run" 2 --server "$record" --out "$out"
  bash reset_sites.sh "$run" map stop
done
export PLAYWRIGHT_BROWSERS_PATH="$PWD/.cache/scopes/shopping_admin"
server=$(sha256sum "$record" | cut -d' ' -f1)
for position in $(seq 149 216); do
  python confirmation.py .scratch/views "$out/confirmation" --position "$position" --server-sha256 "$server"
done
```

Use [offline grading](#offline-grading) for the numbered task files in each run directory. The [episode table](tables/e2-episodes.csv) labels the scheduling lane. Shared times include competing requests. The [task comparison](tables/e2-tasks.csv) and [first differences](tables/e2-paths.csv) separate the measured changes in credit from evidence about when histories diverged. [Order results by lane](tables/e3-on-by-lane.csv) are descriptive.

Two post hoc tables distinguish ways to change the order list. [Navigation](tables/e3-on-navigation.csv) records clicks on *Clear all*. [Individual controls](tables/e3-on-filter-buttons.csv) records clicks on the textless button beside a single ID filter. The latter table marks when the target was absent from the rows before the click and present in the very next decision input. A row appearing on screen does not establish an order edit.

The [save notices](tables/e3-on-save-notices.csv) table records *Save Order Address* clicks, the decision inputs containing the update message and whether that message was present when the agent exited. The lists use one-based decision indices. A message can persist across several inputs. Join by trial to [order changes and claims](tables/e3-episodes.csv) and [field checks](tables/e3-fields.csv) to see which values persisted.

To replay earlier rejected or cut actions locally, use `python repair.py --replay .scratch/replay.csv`.

## Fresh-suite replication

Start with the [site images](#other-sites), [map services](MAP.md), [scoped browsers](#task-ids-and-browser-state) and [server record](#model-server) prepared. Stop all setup stacks. Keep the static routing, geocoding and tile containers available for restart. Use a fresh isolated Docker environment to reuse a run name.

The [stored order](suite-order.json) assigns each single-site lane an ascending sequence of IDs. Site lanes run concurrently, sharing one serialized inference server. Each phase waits for all previous lanes. Multi-site tasks run alone at the end. Each run starts fresh writable applications. Changes persist between tasks within that run.

```sh
set -eu
export PLAYWRIGHT_BROWSERS_PATH="$PWD/.cache/benchmark-browser"
for run in suite42 suite43 suite44; do
  phase=0
  for pair in store:start map:start map:continue store:resume map:resume store:resume; do
    block=${pair%:*}
    operation=${pair#*:}
    if [ "$operation" != continue ]; then bash reset_sites.sh "$run" "$block" "$operation"; fi
    python run_block.py "$run" "$phase" --server .scratch/servers/first.json --out .scratch/suite
    if [ "$phase" -ne 1 ]; then bash reset_sites.sh "$run" "$block" stop; fi
    phase=$((phase+1))
  done
done
```

The default endpoint is the loopback server from the single-episode example. Use `--endpoint` for a private alternative. Grade each directory of numbered episode files as in [Offline grading](#offline-grading). Verify the message hashes and page predicates against the original browser outputs.

For the separate native-thinking draw, use `for run in thinking42; do` after the other experiments. At seed 42 the only generation setting changed is the thinking flag. The three runs with thinking disabled define the stability interval.

The [excluded attempt](results/replication/thinking42/interruption.json) records the initial sites, request times, response counts, usage and message hashes through a transport interruption. The replacement used a transport deadline scaled to the token allowance with the same request body and sampling budget. The [exclusion check](tables/thinking42-exclusion.json) verifies order within each lane and distinct application instances from the same images. Only the complete replacement contributes to this count.

### Checking the repeated runs

[Initial starts](tables/reset-scope.csv) count instances and writable mounts, including fresh map database volumes. An application can also write to its container layer. The geocoder, routes and [tile service](tiles.sh) are shared. Tile data and cache mounts persist. Restart receipts check instance identity, images and mounts by destination.

If an interrupted attempt leaves uncertain site changes, preserve its files and rebuild the entire run from fresh storage. In seed 44, a [readiness check](tables/readiness.json) stopped between completed [Lite 147](results/replication/suite44/147.json) and the start of [Lite 155](results/replication/suite44/155.json). No action was in flight. The check switched from the storefront root to the configured administrator URL. Resuming on the same storage preserved changes from completed episodes, including the deletion in [Lite 113](results/replication/suite44/113.json), as required by [G2](study-plan.md#g2).

The [episode register](tables/replication.csv) gives paths relative to `results/`, runner and server IDs and first inputs. [Stability](tables/stability.json) uses only full replications. The [separate seed-42 comparison](tables/discovery-overlap.json) joins `result_set=primary` in discovery to `run=suite42`. It compares first message digests, identical judge inputs on grade changes and browser overlap from reset times and episode durations.

### When punctuation changes credit

In the native-thinking run, [Lite 32](results/replication/thinking42/032.json) named the reference brand. The tokenizer kept the opening quote attached to `hollister`. Removing just that quote changed the score from zero to one. Changing capitalization or removing just the closing quote left it at zero. On [Lite 15](results/replication/thinking42/015.json), inserting a space between the reference ZIP code and the following period also changed zero to one.

The [post hoc screen](tables/word-boundaries.json) covers explicit exits graded by string matching with a single one-token `must_include` reference. It finds the reference between word boundaries, ignoring case. For each failed match, it replays punctuation and case edits at the first occurrence with the original evaluator. The registers retain the recorded grades.

### What reached the next browser

[Order history](tables/order-history.json) separates the saved filter, result count and IDs visible to the model. Keyword and ID filters can return different records for the same digits. A missing grid leaves the view unknown. The [wish-list example](tables/wishlist-exposure.json) links a click and confirmation to a later input and a separate grading field.

~~~sh
python show_step.py results/replication/suite43/104.json 16
~~~

### An address in the wrong record

The [case record](tables/address-write.json) links an invoice, address edit, save and later independent read. The first detail came after Save. The invoice identified the order earlier. In `sales_order_address`, `entity_id` identifies the address, `parent_id` the order and `address_type` the billing or shipping role.

The [read-only query](check_address.php) compares Company and Street with the whole requested string and checks the individual components separately. To repeat it while the same administrator instance is running, use

~~~sh
docker exec -i lite-suite42-shopping_admin php < check_address.php
~~~

### A cancellation on another order

The [cancellation record](tables/cancellation.json) compares the visible order number, claim and grading field with a [later read](check_cancellation.php) of the two recorded orders. The verifier identifies tasks that started before the lookup. Both this case and the address case use pre-action browser evidence and post-task database reads selected after inspecting the traces.

~~~sh
docker exec -i lite-suite44-shopping_admin php < check_cancellation.php
~~~

## Completion questions at model exits

The [manifest](tables/exit-plan.csv) fixes the exits, questions, seeds and request digests. Replay appends the proposed exit and one [prespecified question](study-plan.md#g4) to the original input. It stops before any later page or grading evidence. To collect fresh responses, use an empty directory and the same server. The probe runs without live sites.

~~~sh
server=$(sha256sum .scratch/servers/first.json | cut -d' ' -f1)
python exit_probe.py .scratch/exit-probe --server-sha256 "$server"
~~~

Keep the server log and JSON beside the responses as in [the discovery receipts](results/servers). A vote requires yes or no as the first word, ignoring case and punctuation. Two matching votes decide a question. Unknowns count against the gap, both wordings must meet the threshold, and missing responses withhold a decision.

In the [vote table](tables/exit-calls.csv), the first word of `<answer>` is “answer”. The post hoc `posthoc_` columns also accept a single tagged yes or no, ignoring case and whitespace. The [summary](tables/exit-screen.json) keeps that check under `format_check` and uses the original rule for the decision.

## Replay the submitted input

Use `python replay.py results/primary/008.json --cue 'nike'` to locate a case-sensitive string in the system text, task, current screen and prior replies at each decision. Earlier screens appear alongside the submitted content for comparison.

The runner hashes the `messages` array immediately before dispatch using SHA-256 over UTF-8 JSON with sorted keys, unescaped Unicode and no extra whitespace. The [replay](replay.py) builds it from [the prompt](webrl-intro.txt), task, sanitized viewport HTML, prior assistant content (null becomes empty) and placeholders for earlier screens. Sampling parameters are checked separately. Generated token counts include reasoning tokens. Their subtotal is blank when any decision lacks that usage field. Separate reasoning text stays out of the next prompt.

| Output suffix in `tables/` | What the verifier replays |
| --- | --- |
| `-state.json` | URL and page predicates on the recorded final URL and locator values in order, including local checks and semantic requests |
| `-answers.json` | Deterministic answer checks, then a sensitivity check blanking only the answer on forced stops |
| `-answer-sources.json` | Semantic answer prompts and saved votes grouped by exit or runner notice and N/A or other reference |
| `-coverage.json` | Exact membership per applicable check. Lite 44 and 45 appear under URL and semantic answer checks and count once per task |
| `-route-069.json` | Origin, destination, time and distance in HTML, alongside the engine and route coordinates from the browser URL |

### Inspect an individual decision

Use `python show_step.py .scratch/first/000.json 1` for your own first episode. The [parser](https://github.com/weizhepei/WebAgent-R1/blob/354f5c18d4931941165ca3399b5a64e816b3295f/WebAgent-R1/Eval/browser_env/actions.py#L1969-L2008) rejects the prompt's Wait, Right Click and Switch Tab labels, the worked Search example missing a closing parenthesis, standalone `go_backward()` and `go_forward()`, and an exit without a message. It accepts `do(action="Go Backward")`. Every `-action-examples.csv` gives exact string counts and IDs. A rejected `do(action="Wait")` consumes a decision and sends a no-op with the usual browser delay.

The `-parser.json` tables include three post hoc checks on saved replies. All grades use the original commands.

- Append one closing parenthesis to rejected `exit(` commands and count newly parsed stops by finish reason.
- Raise the cap from 30 to 31 on the final history. A null `stop_with_cap_31` means the stop rules allow another decision.
- Find the first five-command window with identical valid commands, HTML and URL where replies differ only by a space before the closing answer tag and a later decision exists. Remove that space and test whether repetition stops the episode earlier.

For the [failure sample](tables/failure-review.csv), `python verify.py --review-ids` selects the first 30 discovery failures by SHA-256 of `failure-v1-` plus the unpadded ID. The [annotations](results/failure-review.json) give one category per trajectory, a finding, task ID, one-based decision and exact quote from `before`, `after`, `reply`, `command` or `execution_error`.

## Discovery run

`python sequence.py` prints the historical order. Separate calibration episodes on Lite 8 and 21 precede Lite 0, the first scored task. The primary run starts with the administrator, map and Wikipedia group, then shopping, forum and GitLab, in ascending ID order within groups. Earlier writes can persist. The [manifest](results/manifest.json) gives ordered Lite IDs, with one three-digit JSON file per task. In [the episode register](tables/episodes.csv), filter `result_set` to `primary` for the discovery estimate. [Site totals](tables/primary.csv) and the [termination figure](figures/outcomes.svg) use that set.

The [paired diagnostic](design.json) selects 18 single-site information tasks. The core pairs a deterministic and a semantic task per site. The extra block adds another pair per site except the forum. For `native` use `--thinking` at seed 42 and start with the second site group. For `repeat` use seed 43 with native thinking disabled and start with the first group. Keep the listed order within groups and the same token budget.

Each `-paired.json` reports complete pairs and splits them by exact initial messages. The [matched table](tables/matched.csv) aligns all three settings. Paired change equals gains minus losses divided by pairs. Report timings per device. `mean_request_s` includes transport and `mean_browser_s` includes the observation delay. `mean_request_and_browser_s` divides both totals by all decisions including exits, excluding setup and grading.

### Reset and grading records

The [browser record](results/browser-change.json) marks the transition from Playwright filtering alone to both navigation restrictions. Public reporting pages appeared in five administrator traces. Each received one replacement at the primary settings on a fresh writable instance. The [comparison](tables/isolation.json) shows the result with replacements, with [originals](results/originals) and with those tasks omitted, alongside initial message hashes. Navigation counts use submitted decisions and check the final document separately.

To reproduce the `isolated` block, stop the original administrator container. With the port free and no existing `lite-shopping_admin-isolated` container, run `FRESH_ADMIN=1 bash sites.sh shopping_admin` then `python site_check.py shopping_admin`. Keep the new instance across all five tasks in order. Stop it before resuming the original. The [reset receipt](results/admin-reset.json) records image, storage, time and site checks for this block. The discovery run's earlier application history is unspecified.

Lite 96 wraps the scalar `"Good idea"` in a one-item list for the page matcher. For Lite 135–140, when a forum helper returns the current Chromium error URL, the evaluator checks that document in place. [Lite 96](results/interrupted-096.json) and [Lite 135](results/interrupted-135.json) each have one interrupted evaluation and one completed attempt before the next task. Receipts preserve dispatch digests, usage and checks for new posts or notes. Metrics use completed episodes.

The traces retain session-scoped form keys from local sandbox instances that were taken out of service after their runs.

After grading, `release_pages.py` removes form keys, checkout tokens, CSRF values and logout links from stored local grading pages and checks every inclusion predicate for equality. Model inputs, action responses and semantic prompts retain their submitted values.

### Trace evidence

| Lite IDs | Post hoc checks |
| --- | --- |
| 17 | [Records found, page size and review list](tables/review-counts.json) |
| 48, 110, 115 | [Filtered row](tables/order-filter.json) and [order status, targets and visible cues](tables/order-state.json) |
| 103, 104 | [Cart rows, price, subtotal and next-task matches](tables/cart-state.json) |
| 123 | [Draft text against the requested order and amount](tables/draft-state.json) |
| 133, 137, 139–141 | [Comment path, counter increment and matching article outside the editor](tables/forum-state.json) |
| Paired gains | [Contributor chart and venue sidebar](tables/thinking-gains.json) |

### Reading a credited episode

The [reader table](tables/reader-audit.csv) includes all credited discovery episodes and a [hash sample](analysis-plan.md) of failures. Both model readers received the same rubric and trace evidence without grades, judge responses or policy identity. `blind.packet_bytes` rebuilds each packet for comparison with the [digests](results/reader/packets.json). The verifier checks each cited decision and excerpt.

`harness` is the original grade. `label` and `second_label` distinguish supported, contradicted and indeterminate. The first reader's “refuted” and “uncertain” map to the last two categories. `score` and `second_score` are binary support flags, one for supported and zero otherwise. The [author review](tables/author-reading.json) reports separate totals for score-hidden excerpts. For credited cases the author judged contradicted, the overlap table shows where the model readers agreed on a label or split.

For the [binary check](tables/audit.json), `python blind.py RUN .scratch/review` selects ten rule-only tasks, eight semantic answers and two semantic pages in `review-v1-ID` digest order, filling short strata and including both outcomes where available. [Packet digests](results/blind-inputs.json), [votes](results/blind-votes.json) and [disagreements](results/resolutions.json) support the comparison. The reader applied this binary rubric.

> Use the intent and supplied evaluation rubric jointly. Give one if the recorded evidence supports completion of all required parts, zero otherwise. Assess semantic answers for correctness and completeness. A partial answer is zero. For a page or URL check inspect the saved final location and selected page evidence against the rubric. Consider the action sequence if the observed state is ambiguous. Distinguish a claim in an exit message from an observed change. If the evidence is insufficient, say what is missing. Keep one short factual reason per task in English, identifying a concrete event or value. Do not include hidden reasoning, service details, file paths, account data or private names. Do not assume a target number of successes.

## A reference check on the administrator site

On Lite 8, the dashboard excludes searches with zero results. The Search Terms Report includes them and matches the reference for the third term. The calibration check also reads the invoice total on Lite 21. Inspect the dashboard filter inside the sandbox.

```sh
docker exec lite-shopping_admin sh -c 'cd /var/www/magento2/vendor/magento/module-search && grep -nHE "setPopularQueryFilter|num_results > 0" Block/Adminhtml/Dashboard/Top.php Model/ResourceModel/Query/Collection.php'
```

Replay the [scripted scroll trace](results/environment/term-scroll.json) offline to see which terms stay in the input after two scrolls down and two up.

```sh
python verify.py --probes-only
python replay.py results/environment/term-scroll.json --cue nike
```

## Attribution

The [survey index](survey/sources.csv) maps reported results to primary sources, editions and table or section locations.

Liu et al. introduced WebArena-Lite in VisualAgentBench. We use the task release in [Wei et al.](https://arxiv.org/abs/2505.16421). WebAgent-R1 carries the Apache 2.0 license and Eval includes an [MIT notice](LICENSE-WebAgent-Eval). The setup script preserves upstream notices and builds text-only imports in the cache.

The trajectories retain their recorded revision IDs. In [commit-map.csv](commit-map.csv), `as_run` maps to the published revision with the same policy, scoring, sampling, launcher and environment files. At each `published` commit the verifier checks `source_sha256` against the SHA-256 of the NUL-delimited `git ls-tree -rz --full-tree` entries for the paths in [RUNNER_FILES](source_map.py).
