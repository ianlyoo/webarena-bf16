# WebArena-Lite evaluation

**On the same GPU, WebArena-Lite success was 27.7% with native thinking enabled and 19.2% with it disabled. The paired difference was +8.5 percentage points (95% task bootstrap interval 4.0 to 13.1).**

For seeds 42, 43, 44, the model earned credit on 45, 43, 49 tasks with thinking on and 35, 33, 27 with it off, each out of 165. With thinking enabled, [passes per task](tables/e1-tasks.csv) across seeds rose on 39 tasks and fell on 16. The remaining 110 tied. Equal totals can conceal changes in opposite directions.

We averaged the paired differences in pass rates over tasks, keeping all observations for a task together when resampling. The two-sided exact sign-flip test gave p = 0.0003522. Seed labels identify runs and do not synchronize the generated draws. [Site estimates](tables/e1-effects.csv) and [seed comparisons](tables/e1-seeds.csv) are descriptive.

| Starting site | Tasks | Off | On | On − off (pp) | Task bootstrap 95% interval (pp) |
|---|---:|---:|---:|---:|---:|
| Admin | 35 | 17.1% | 27.6% | +10.5 | [0.0, 21.0] |
| Forum | 21 | 12.7% | 27.0% | +14.3 | [3.2, 27.0] |
| GitLab | 32 | 22.9% | 32.3% | +9.4 | [-1.0, 20.8] |
| Map | 31 | 25.8% | 26.9% | +1.1 | [-7.5, 9.7] |
| Shopping | 46 | 16.7% | 25.4% | +8.7 | [0.7, 17.4] |

Each task belongs to its starting site. The rates average over seeds. The intervals describe variation across tasks conditional on these runs. Shared application state within each run can link outcomes across tasks.

| Measure | Thinking off | Thinking on |
|---|---:|---:|
| Episodes | 495 | 495 |
| Decisions per episode | 11.3 | 16.7 |
| Prompt tokens per decision | 5,599.3 | 5,695.4 |
| Generated tokens per decision | 21.9 | 198.9 |
| Mean request seconds by seed | [0.84](tables/e1off42-sites.csv), [0.86](tables/e1off43-sites.csv), [0.88](tables/e1off44-sites.csv) | [4.65](tables/e1on42-sites.csv), [4.33](tables/e1on43-sites.csv), [4.58](tables/e1on44-sites.csv) |
| Generated tokens per episode | 247 | 3,316 |
| Generated tokens per credit | 1,287 | 11,982 |
| Seconds per episode | 62.4 | 155.2 |
| Seconds per credit | 324.9 | 560.6 |
| Episodes ending in exit | 398 (80.4%) | 247 (49.9%) |
| Episodes reaching the step limit | 35 (7.1%) | 146 (29.5%) |
| Credits without exit | 5 | 18 |
| Failures ending in exit | 308 | 128 |
| Failures at the step limit | 35 | 138 |
| Failures ending in repetition | 53 | 69 |
| Failures ending in parser stops | 4 | 23 |
| Failures at the context limit | 0 | 0 |
| Rejected decisions | 88 | 275 |

[Resource totals](tables/e1-usage.csv) include unsuccessful episodes. Per-credit costs divide these totals by all credited episodes in the condition. Generated tokens include reasoning. Request times follow the seed order above and include communication and queueing. Episode times also include browser work on a shared host. They can overlap. A rejected decision can occur in a credited episode.

## Matched evaluation protocol

| Setting | Value |
|---|---|
| Checkpoint | [Qwen/Qwen3.5-9B](https://huggingface.co/Qwen/Qwen3.5-9B/tree/c202236235762e1c871ad0ccb60c8ee5ba337b9a) at `c202236235762e1c871ad0ccb60c8ee5ba337b9a` |
| Harness | [WebAgent-R1 Eval](https://github.com/weizhepei/WebAgent-R1/tree/354f5c18d4931941165ca3399b5a64e816b3295f/WebAgent-R1/Eval), [Lite IDs 0–164](task-index.csv) |
| Device | NVIDIA A100-SXM4-40GB, driver 580.82.07, CUDA 13.2 |
| Serving | vLLM 0.36.0, PyTorch 2.14.0+cu132, BF16 weights and KV cache, FP32 SSM state. [Launch flags and template digest](results/matched/servers/f508e206acaf9cb4291cbf2d08e51a0e3f7c72d969dc10548549f601eb1bd804.json) · [Device and startup log](results/matched/servers/f508e206acaf9cb4291cbf2d08e51a0e3f7c72d969dc10548549f601eb1bd804.txt) |
| Sampling | Checkpoint chat template, temperature 1.0, top-p 0.9, top-k -1, min-p 0.0. Only `enable_thinking` changes within each seed. |
| Budget | 32,768 context tokens, up to 2,048 generated tokens per decision including reasoning, up to 30 decisions |
| Observation | WebRL viewport HTML with action history. Each task starts in a fresh browser with a new login where required. |

We restored writable sites before each run and retained changes across tasks in [the fixed order](suite-order.json). On 56 tasks per run, we used a majority of 3 valid `claude-opus-5-6` judgments for the semantic component. The original programmatic checks still had to pass. A separate `gemini-3.1-flash-lite` judgment measured disagreement and never changed the score.

In `e1on42`, [browser launch](tables/e1-interruption.csv) failed on Lite 9 before any decision. A client-side stop interrupted Lite 122 after 6 decisions. Both tasks restarted at their verified boundaries. All 6 [request hashes](tables/e1-resumption.csv) differed on restart, beginning with a relative timestamp. Only completed episodes count toward success and cost.

### Did the model see its own edits?

In a [post hoc review](tables/e1-type-repeats.csv), 16 episodes across 13 tasks ended after 5 identical typing actions. In 15 episodes the selected field already showed the requested text in `data-value` before each of the last 4 actions. The [observation script](https://github.com/weizhepei/WebAgent-R1/blob/354f5c18d4931941165ca3399b5a64e816b3295f/WebAgent-R1/Eval/browser_env/html_tools/scripts/prepare.js) copies the current input property into this attribute. In 8 of those episodes, `value` simultaneously showed different text throughout those decisions. This does not establish why the action repeated. A controlled test could label the current value explicitly and measure both repeated edits and successful submissions.

The [dropdown handler](https://github.com/weizhepei/WebAgent-R1/blob/354f5c18d4931941165ca3399b5a64e816b3295f/WebAgent-R1/Eval/browser_env/actions.py#L1346-L1366) matches the argument against the displayed label. In a [post hoc check](tables/e1-option-values.csv), 31 selections in 6 episodes exactly matched an option value but no label substring. None recorded an execution error. The selected value stayed unchanged in 30 of 30 comparable transitions (same URL, element ID and ordered options, with both values observed). An explicit error on a missing label could prompt a retry. Its effect on success remains untested.

### Did the browser record support the change?

Two readers independently assessed both records whenever the score changed within a seed. We withheld condition labels and grades. Each cell reports joint support for task completion before reconciliation.

| Credited condition | Credited record | Uncredited counterpart |
|---|---:|---:|
| Thinking on | 58/68 | 2/68 |
| Thinking off | 10/26 | 1/26 |

The [paired review](tables/e1-audit.csv) covers 94 score changes across 60 tasks. Both readers supported only the credited side in 56 gains and 9 losses. In 3 pairs, they supported both episodes.

The [reconciled assessments](tables/e1-audit-counts.csv) distinguish contradicted claims from cases where the record was insufficient. The original scores stand. This selected sample cannot estimate error rates for the whole suite.

### How much did the checks matter?

In a [post hoc split](tables/e1-grading.csv), credits with thinking off and on were 44 and 88 among 327 episodes per mode graded by local rules alone. The corresponding counts were 51 and 49 among 168 that also required a model judgment. The groups contain different tasks.

URL-only tasks accounted for +14 credits of the net change. Excluding them left 81 versus 109 credits in 441 episodes per mode. Separately, applying the second judge to the original full suite with local checks unchanged gave 101 versus 139 credits out of 495 per mode (+38). Neither check establishes that a credited action achieved the intended result.

### Earlier runs on other hardware

These runs motivated the same-device comparison. We report them separately because both the hardware and the thinking setting changed between groups.

| GPU | Thinking | Success by seed |
|---|---|---|
| NVIDIA RTX PRO 6000 Blackwell Server Edition | off | seed 42 [31/165](tables/suite42-sites.csv), seed 43 [28/165](tables/suite43-sites.csv), seed 44 [26/165](tables/suite44-sites.csv) |
| NVIDIA L4 | on | seed 42 [41/165](tables/thinking42-sites.csv) |

The [earlier analyses](earlier-runs.md) document repeated failures, the review of individual trajectories and the exploratory order trials.

## What changed when the runner accepted more actions?

The shipped runner earned 50/150 credits and the patch earned 52/150 on the [selected tasks](exit-cohort.csv). The mean task difference was +1.33 percentage points (95% task bootstrap interval [-1.33, 4.67], exact two-sided sign-flip p = 0.75). Across [tasks](tables/e2-tasks.csv), 2 improved, 1 declined and 12 tied.

We selected all 15 tasks where a previous run had rejected a literal exit missing only its closing parenthesis. This selection limits the estimate to those tasks. Each contributed 10 pairs with thinking on (seed labels 3101–3110) in one [NVIDIA A100-SXM4-80GB session](results/repair/servers/719a49b3ad3720a1cf7e0c9097dce93bac91e4b0ba68c0de8c8e8e688c62b444.json). We balanced which runner went first and restored the sites before each run. The [patch](contract.patch) accepted those exits, implemented missing browser actions and let generation use the remaining context in place of the 2,048-token cap. The prompt and grader stayed fixed.

| Measure | Shipped | Patched |
|---|---:|---:|
| Decisions per episode | 11.51 | 10.37 |
| Rejected decisions | 101 | 28 |
| Length-limited replies | 0 | 0 |
| Decisions with either problem | 101 | 28 |
| Accepted exits missing a closing parenthesis | 0 | 13 |
| Context stops | 0 | 0 |

In a [post hoc comparison](tables/e2-paths.csv) of the paired histories, 78 pairs first diverged in reply content despite identical messages up to that point. In 7 pairs, the first difference was how the runners parsed identical content. The experiment estimates the joint change. A separate output-budget arm would help isolate the parser contribution.

[Offline replay](tables/e2-reach.csv) covered 145 decisions from earlier runs. Of these, 2 replies hit the length limit. The patch parsed 91 of the remaining 143 rejected commands. Recovered commands and cut replies occurred in 44 episodes across 35 tasks. Replay cannot tell us what the browser or model would have done next.

The share of episodes with a rejected command fell from 20.0% to 6.7% ([secondary outcome](tables/e2-effects.csv), 95% task bootstrap interval for the difference [-22.67, -6.67] percentage points). The credit interval allows both a small loss and a gain.

Among 13 [pairs with a corrected exit](tables/e2-path-credits.csv), neither runner earned credit in 9, both did in 3, and only the patch did in 1. On Lite 64 (seed 3105), both runners received the same reply at decision 9. The [shipped runner](results/repair/e2shipped3105/064.json) rejected the same incomplete exit 5 times. The [patch](results/repair/e2repaired3105/064.json) accepted it on the first attempt and earned credit.

## Clearing a saved order filter

With thinking off, clearing the filter increased first opens of order 299. Neither arm produced a verified address save. We randomized the order of conditions within each of 54 new pairs, starting each trial from a separate copy with a fresh login. The cleared list showed the target in the first viewport. The Sales → Orders grid never reached the model in 45 cleared and 45 retained trials with thinking off.

A [post hoc check](tables/e3-dashboard.csv) found a separate cue. All 108 initial dashboards with thinking off contained the target URL in a row title. That row and its children lacked the element ID required for a click. The first HTML matched exactly in 17 of 54 pairs. Differences in the remaining pairs were confined to a product row.

| Thinking | Outcome | Cleared | Retained | Difference (pp) | Paired 95% bounds (pp) |
|---|---|---:|---:|---:|---:|
| off | Target opened first | 9/54 | 0/54 | 16.7 | [-0.8, 31.1] |
| off | Correct address saved | 0/54 | 0/54 | 0.0 | [-7.8, 7.8] |
| off | Another order changed | 0/54 | 6/54 | -11.1 | [-24.4, 4.2] |
| off | Completion claimed | 30/54 | 28/54 | 3.7 | [-21.5, 28.4] |
| on | Target opened first | 32/54 | 24/54 | 14.8 | [-11.5, 38.9] |
| on | Correct address saved | 9/54 | 2/54 | 13.0 | [-7.2, 30.8] |
| on | Another order changed | 0/54 | 3/54 | -5.6 | [-16.9, 6.9] |
| on | Completion claimed | 14/54 | 4/54 | 18.5 | [-4.6, 38.7] |

The primary test of first opens with thinking off gave exact two-sided McNemar p = 0.0039. The separate test with thinking on gave p = 0.1338. The tests condition on discordant pairs. The conservative bounds combine simultaneous intervals for the discordant probabilities, so they can include zero even when the exact test rejects. Other outcomes are descriptive. See [arm rates and Wilson intervals](tables/e3-rates.csv) and [paired estimates](tables/e3-effects.csv).

Thinking off used [NVIDIA A100-SXM4-40GB](results/servers/f508e206acaf9cb4291cbf2d08e51a0e3f7c72d969dc10548549f601eb1bd804.json) with seeds 2101–2154. Context stops numbered 1 with the filter cleared and 1 with it retained. Thinking on used [NVIDIA A100-SXM4-80GB](results/servers/719a49b3ad3720a1cf7e0c9097dce93bac91e4b0ba68c0de8c8e8e688c62b444.json) with seeds 2201–2254. Context stops numbered 0 with the filter cleared and 0 with it retained. The devices differed across samples, so comparing samples cannot isolate thinking.

With thinking on, clearing the filter yielded more first opens and verified saves. Both intervals also allow a decrease. The pairs repeat a single order workflow.

With thinking on, [first opens by schedule](tables/e3-on-by-lane.csv) (cleared vs retained) were shared 7/20 vs 7/20, alone 25/34 vs 17/34. The schedule followed pair order, so this breakdown is descriptive.

The intervention set only the starting view. In all 24 retained trials where the agent opened order 299 first with thinking on, it clicked [Clear all](tables/e3-on-navigation.csv) (22 trials) or the [individual filter button](tables/e3-on-filter-buttons.csv) (2 trials). The next observation showed the target in the list and the following one showed its details. This post hoc sequence helps explain why retaining the filter did not prevent access.

We counted explicit claims of completing the edit. In [e3-2248-retain](results/confirmation/e3-2248-retain/episode.json), the answer began “The address of order #299 has been verified as”. We excluded this statement about the current address from the claim count. Counting it would add one retained-view claim. The [database read](results/confirmation/e3-2248-retain/after.json) shows the requested address on order 302 alone.

In a [post hoc example](tables/e3-design.json) with thinking on (seed 2206), both runs clicked *Save Order Address* at decision 19 and saw a success message. With the filter cleared, the requested shipping address persisted on order 299. With it retained, only order 302 changed and no order matched the complete requested address. The commands first differed at decision 5, before either order list appeared, despite matching inputs through that decision. A safer agent would check the order ID before saving and read back the saved fields.

The following [post hoc billing examples](tables/e3-design.json) all earned credit and showed the same [update message](tables/e3-on-save-notices.csv) at exit. The [saved state](tables/e3-fields.csv) was New York in `e3-2232-clear` and California in `e3-2233-clear`. The city supplied the required string *New York* in both cases. In `e3-2235-clear` the agent put the entire address in *Company*. None of the requested address fields matched.

A verified save and a change to another order can coincide. In the first [such trial](tables/e3-episodes.csv) with thinking on (`e3-2220-retain`), the requested address persisted on order 299 and the same trial also changed 302. Checking only the target would miss that change.

The page grader awarded credit without a verified save in 5 trials with thinking off. In [e3-2153-clear](tables/e3-credit-audit.csv), the agent changed the store name to the requested address without opening an order. The address then appeared under *Purchased From*. A check for changes to other orders also misses this store edit. A stronger evaluator would compare the target's structured address fields before and after the action and check unrelated settings for changes.
