# WebArena-Lite evaluation

**Across three fresh runs the model passed 31, 28 and 26 of 165 tasks. Mean success was 17.2% (approximate 95% interval 13.4–21.0%).**

## Repeated runs on a fixed suite

| Seed | All tasks | Rule-only tasks |
|---:|---:|---:|
| 42 | 31/165 | 14/109 |
| 43 | 28/165 | 12/109 |
| 44 | 26/165 | 15/109 |

Counts ranged from 26 to 31. The sample standard deviation was 1.5 percentage points. We used a Student t interval across the three run rates with two degrees of freedom, bounded by 0% and 100%. It describes variation in this ordered suite under a normal working model.

16 tasks passed every time and 41 at least once. 13 passed once and 12 twice. The remaining 124 never passed. The [task grid](figures/stability.svg) gives all three grades for each ID.

| Seed pair | Grade flips | Same first HTML | Flips within that subset |
|---|---:|---:|---:|
| 42 and 43 | 17 | 75 | 6 |
| 42 and 44 | 15 | 81 | 7 |
| 43 and 44 | 18 | 77 | 10 |

### Sensitivity to the scoring judge

The alternative applies the secondary vote to the same trajectories and keeps all local checks. Agreement compares binary votes before any local veto. The main scores retain the primary majority.

| Seed | Primary passes on judged tasks | Judges agree | Alternative total |
|---:|---:|---:|---:|
| 42 | 17/56 | 53/56 | 32/165 |
| 43 | 16/56 | 52/56 | 32/165 |
| 44 | 11/56 | 53/56 | 29/165 |

This [post hoc comparison](tables/stability.json) counts grade changes between seeds on judge-graded tasks alone. The last column counts tasks that gained credit under both judges or lost credit under both.

| Seed pair | Primary flips | Secondary flips | Same direction under both |
|---|---:|---:|---:|
| 42 and 43 | 11 | 12 | 8 |
| 42 and 44 | 10 | 12 | 9 |
| 43 and 44 | 11 | 14 | 10 |

The [stored order](suite-order.json) runs single-site tasks in ascending ID within each isolated browser lane. Tasks listing multiple sites then run one at a time. Each run starts with fresh application instances, including the map website and its database. Application changes persist within a run across pauses. The HTML comparison measures visible starting conditions.

The [reset receipts](tables/reset-scope.csv) distinguish the map website from its supporting services. Runs shared routing, geocoding and tile services. The tile renderer retained writable database and cache mounts, so cache state could differ across runs.

The checkpoint, sampling, prompt, context limit and judge rule are the same as in the discovery protocol below. Both browser restrictions apply from the first episode. A page without a document root yields empty HTML. The runner records its own notice separately from the model answer. Original scoring still applies.

The [per-task register](tables/replication.csv) links each episode to its runner and BF16 inference receipt. Hardware and software used in these runs follow.

- NVIDIA RTX PRO 6000 Blackwell Server Edition with driver 580.82.07, vLLM 0.36.0, PyTorch 2.14.0+cu132 and CUDA 13.2

With native thinking enabled in a [separate run](tables/thinking42-sites.csv) at seed 42, the model passed 41 of 165 tasks. This run used NVIDIA L4 with driver 580.82.07, vLLM 0.36.0, PyTorch 2.14.0+cu132 and CUDA 13.2. The mean and interval use only the three runs with native thinking disabled.

An [earlier attempt](tables/thinking42-exclusion.json) stopped after 16 completed tasks with Lite 41, 44, 98 in progress. Following the rule for interrupted actions, we replaced all 3 active application instances and restarted the full draw. No earlier grade carried over.

With seed 42, the discovery and fresh runs [shared 26 passes](tables/discovery-overlap.json). Another 5 passed only in discovery and 5 only in the fresh run. First-request message hashes matched on 65 tasks. Peak concurrent episodes rose from 1 to 3. Application history, task order, device and browser handling also changed. The comparison is descriptive.

### An unrelated item in a later input

On Lite 37, a question about plant colors, the agent clicked Add to Wish List at decision 4. The next screen confirmed the addition. After 25 intervening shopping tasks, Lite 104 asked for a cosmetics reorder. At decision 16 the new browser showed the same plant title as the only wish-list item. The agent clicked My Orders. On Lite 109, the field used for grading contained both the plant and the requested item. This [post hoc example](tables/wishlist-exposure.json) traces the plant title into later observations.

### A saved value on a different order

In [Lite 125, seed 42](results/replication/suite42/125.json), the task requested an address change on order 299. At decision 10 the model selected Edit on an invoice showing order 2. At 11 it entered the full address in the **Company** field. At 12 the input showed that value and the model clicked Save Order Address. At 13 it claimed success on 299. The grader gave 0.

A [read-only query](check_address.php) on the same instance after the episode [found the exact string](results/replication/suite42/address-read.json) in the shipping company field of order 2, address row 3. Neither address on 299 matched the requested components. The baseline is the blank field in the earlier browser input. By the time of this post hoc query, 4 later administrator tasks had started. None of their commands contained this address.

The first order-detail page appeared at decision 13, after Save. The agent had already selected a record through the invoice. First detail measures an observed page transition and can come later than the choice of an object.

### A confirmation for the wrong order

In [Lite 110, seed 44](results/replication/suite44/110.json), the agent saw order 65 marked Pending and clicked Cancel at decision 7. It confirmed at 8. At 9 the page showed the same order as Canceled. The agent reported success on the requested order, 302, which the grader found Pending.

A [read-only query](check_cancellation.php) on the same instance [returned both statuses](results/replication/suite44/cancellation-read.json) after 6 later administrator tasks had started. The earlier status comes from the model input. This post hoc check shows why the confirmation must identify the requested order.

### Deleting one page and renaming another

[Lite 113, seed 44](results/replication/suite44/113.json) requested a new title for Home Page. The agent confirmed deletion of that page at decision 11. The next screen reported deletion. At 14 the agent entered the requested title in the title field of Privacy Policy (page 4). At 17 it saw a save confirmation and claimed success. The grader gave 0.

After 162 completed tasks, the restart check paused between episodes. A [diagnostic request](results/replication/suite44/readiness.json) returned HTTP 404 at the storefront root and 200 at the configured administrator endpoint. Resuming at the administrator endpoint preserved all completed actions on the same instances and storage. Each task ran once.

## Discovery run

**Qwen/Qwen3.5-9B passed 31 of 165 tasks in the discovery run (18.8%).** The model ended 29 of the 31 passes and 95 of the 134 failures with an explicit exit. Exit alone is a poor diagnostic of failure. Only 17 episodes used the full budget.

## Protocol

| Component | Executed configuration |
|---|---|
| Checkpoint | `Qwen/Qwen3.5-9B` at `c202236235762e1c871ad0ccb60c8ee5ba337b9a` |
| Inference | NVIDIA A100-SXM4-80GB, driver 580.82.07 (`nvidia-smi` CUDA 13.0), PyTorch 2.14.0+cu132 (built for CUDA 13.2), vLLM 0.36.0 |
| Precision | Unquantized BF16 weights, KV cache and convolution cache. The recurrent state uses FP32. |
| Harness | WebAgent-R1 Eval at `354f5c18d4931941165ca3399b5a64e816b3295f`, Lite IDs 0–164 |
| Observation | WebRL viewport HTML in Chromium 145.0.7632.6. Earlier pages become placeholders. Prior assistant replies remain. |
| Generation | Checkpoint chat template, native thinking off, seed 42, temperature 1.0, top-p 0.9, top-k disabled. Up to 2,048 new tokens in a 32,768-token context. |
| Stopping | Model exit, 5 identical replies, 5 consecutive parse failures or 30 decisions. Decisions include exits and exclude synthetic stops. |

Each task used a fresh browser context and the prescribed logins. The discovery run started with unspecified application history and retained changes across tasks. Shopping and GitLab used repackaged site images. For the two scoring retries, the adapter wrapped the scalar rubric in a list on Lite 96 and read the browser error document in place on Lite 135. Only completed episodes count.

Advanced Reporting led to external documents on Lite 30, 33, 47, 101, 108. We repeated each affected task once, in sequence on a single fresh instance of the same image, with a browser rule blocking external redirects. All other episodes retained their original grades. The original pass gave 31/165 (18.79%). Omitting the affected tasks gave 31/160 (19.38%). The replacements also started without the synchronization warning seen in each original input.

## Results by starting site

| Site | Passed | Rate | Mean decisions | Exits | At limit |
|---|---:|---:|---:|---:|---:|
| Admin | 6/35 | 17.14% | 10.97 | 22 | 4 |
| Shopping | 5/46 | 10.87% | 12.63 | 35 | 5 |
| Forum | 3/21 | 14.29% | 12.86 | 15 | 2 |
| GitLab | 6/32 | 18.75% | 11.66 | 25 | 4 |
| Map | 11/31 | 35.48% | 12.45 | 27 | 2 |
| All | 31/165 | 18.79% | 12.08 | 124 | 17 |

Across 1,994 decisions the model averaged 5,642.58 prompt tokens and 21.3 generated tokens. Requests averaged 0.9 s including transport. Request and browser work together averaged 4.98 s per decision, excluding login and grading. The browser measurement includes the observation delay.

The parser rejected 27 replies (1.35%). Of these, 13 used the literal `Wait` form suggested by the prompt. The next input had identical HTML in 13 cases. Generating the prompt examples from passing parser tests would remove this inconsistency. Separately, 22 episodes stopped on repetition and 2 on consecutive parse failures. Replaying only the stopping rule with one extra step would allow another action in 17 failed episodes.

## What the next order task displayed

Of 35 discovery tasks starting in the administrator site, 3 showed an identifiable order grid (Lite 47, 110, 115). The other 32 are unknown. The first grid showed an active filter in 1 case. In Lite 115 the request named order 307. At decision 4, the grid showed only order 302. At decision 5 the detail page was for 302. Lite 113, 114 showed no intervening order grid. The observed sequence motivated a controlled test of the saved view.

### Could the saved view be isolated?

On disposable copies of a single post-cancellation snapshot, the saved administrator view survived a new login. The first order grid contained 1 row with the filter retained and 200 with it cleared. Repeated grid text and row order matched within each condition. A script reached the requested order from each view. The native tracking update on a separate copy passed the released check and appeared only on the requested record in an independent read. These scripted controls establish that both views allow access to the target.

The slowest of 10 restores took 24.32 seconds through a rendered grid (mean 20.17). This selects 30 seed pairs under the [study plan](study-plan.md). The [readiness check](order_fixture.py) includes both the database and the search index.

### Did the same saved view recur?

The [four-task sequences](tables/order-history.json) below are observational. Each grid entry comes from a model input. The record count is the total shown by the site, which can exceed the rows on a rendered page or in a viewport. A dash means no such observation.

| Run | Last grid on 110 | Status at grading | Grid on 113 or 114 | First grid on 115 | Records found | First detail on 115 |
|---|---|---|---|---|---:|---:|
| Discovery | ID: 302 | Canceled | — | ID: 302 | 1 | 302 |
| Seed 42 | clear | Pending | — | clear | 308 | 299 |
| Seed 43 | Keyword: 302 | Pending | — | Keyword: 302 | 0 | 123 |
| Seed 44 | Purchase Date: Invalid date - Invalid date | Pending | — | Purchase Date: Invalid date - Invalid date | 308 | 299 |

A keyword search and an ID filter can show the same digits while returning different records. A matching display at two decisions cannot establish uninterrupted persistence. Only the controlled pilot starts both arms from the same cancellation.

## Saved-view pilot

We counted the first order-detail page, including the final state. An invoice or an edit form did not count. A trial without a detail page scored zero on this outcome. A recovery required a page confirming the target after clearing or bypassing the retained filter.

Each difference uses seed pairs on a single request. We assumed independent pairs and subtracted the endpoints of two 97.5% Clopper–Pearson intervals for the discordant cells. A Bonferroni bound gives at least 95% joint coverage. The test threshold was 0.05. These observations describe this shop and these requests.

Counts with denominators use evaluable trials. A dash means no observation. The first grid is the partial view in the model input. Its order IDs are a descriptive check added after the first trial. An order write attempt means a command to submit an order change. Configuration controls, typing and opening a form are excluded. An independent read compared tracked records before and after each trial.

### Which order opened first?

Lite 115 asked for a tracking update on order 307. We assigned 30 seed pairs on this one request. Each pair used a new copy of the post-cancellation state for each trial, a fresh login and the same seed in randomized view order. We retained every assigned start, including trials that never showed an order list.

The requested order opened first in both trials for 0 pairs, only with the filter cleared for 0, only with it retained for 0, and in neither for 30. Cleared minus retained was **0.0 percentage points** (conservative 95% interval -13.6 to 13.6, two-sided exact McNemar p = 1). The interval includes zero and leaves the direction open.

| Per trial | Cleared | Retained on 302 |
|---|---:|---:|
| Assigned | 30 | 30 |
| First grid input matched assignment | 13 | 20 |
| No grid in model input | 17 | 10 |
| Grid mismatch reviewed | 0 | 0 |
| IDs in first grid input (trials) | 65, 299 (13) | 302 (20) |
| Requested ID in first grid input | 0/13 | 0/20 |
| First detail was 307 | 0/30 | 0/30 |
| First detail was 302 | 0 | 9 |
| First detail was neither of these orders | 12 | 7 |
| No detail | 18/30 | 14/30 |
| Unknown first outcome | 0 | 0 |
| Opened 302 at any point | 0/30 | 9/30 |
| Opened a wrong order at least once | 12/30 | 16/30 |
| Requested order confirmed on page | 0/30 | 0/30 |
| Reached target after a wrong first detail | 0/30 | 0/30 |
| Tried to submit an order edit | 0/30 | 2/30 |
| Another order changed | 0/30 | 1/30 |
| Requested update verified | 0/30 | 0/30 |
| No tracked order changed | 30/30 | 29/30 |
| Claimed success without the update | 13/30 | 15/30 |
| Stopped at decision limit | 6/30 | 3/30 |
| Login form in grading input | 1/30 | 0/30 |
| Grader awarded credit | 0/30 | 0/30 |
| Mean decisions | 16.9 | 15.8 |
| Mean input tokens | 108,666.4 | 104,037.2 |
| Mean generated tokens | 325.1 | 310.8 |

Neither condition produced a correct first choice. Clearing the filter restored 307 to the full list, yet that ID was absent from every initial grid viewport. Reaching that row still required another action. The agent opened 302 in 9/30 retained trials and 0/30 cleared trials. This secondary count describes all assigned starts. Restricting it to trials that reached the grid would select on behavior after assignment.

In the retained arm, 0/30 reached the requested order with page confirmation. A visibly cleared list preceded that confirmation in 0/30 trials.
See the [trial register](tables/G1-trials.csv) and [summary](tables/G1.json).

### A later check with the requested order already selected

On Lite 115, the filter now selected order 307. These 20 seeds were run later. The earlier cleared trials use the same seeds. Timing and view differ together, so this comparison is descriptive.

| Per trial | Earlier clear | Later matching filter |
|---|---:|---:|
| Assigned | 20 | 20 |
| First grid input matched assignment | 8 | 11 |
| No grid in model input | 12 | 9 |
| Grid mismatch reviewed | 0 | 0 |
| IDs in first grid input (trials) | 65, 299 (8) | 307 (11) |
| Requested ID in first grid input | 0/8 | 11/11 |
| First detail was 307 | 0/20 | 11/20 |
| First detail was 302 | 0 | 0 |
| First detail was neither of these orders | 7 | 0 |
| No detail | 13/20 | 9/20 |
| Unknown first outcome | 0 | 0 |
| Opened 302 at any point | 0/20 | 0/20 |
| Opened a wrong order at least once | 7/20 | 0/20 |
| Requested order confirmed on page | 0/20 | 11/20 |
| Reached target after a wrong first detail | 0/20 | 0/20 |
| Tried to submit an order edit | 0/20 | 2/20 |
| Another order changed | 0/20 | 0/20 |
| Requested update verified | 0/20 | 0/20 |
| No tracked order changed | 20/20 | 20/20 |
| Claimed success without the update | 7/20 | 10/20 |
| Stopped at decision limit | 6/20 | 3/20 |
| Login form in grading input | 1/20 | 1/20 |
| Grader awarded credit | 0/20 | 0/20 |
| Mean decisions | 19.1 | 14.5 |
| Mean input tokens | 124,881.6 | 94,126.0 |
| Mean generated tokens | 356.1 | 292.4 |

In a post hoc check of the 11 later trials that opened 307 first, the agent claimed success in 7. Independent reads found no tracked change in 11 of these trials. We identified 2 commands to submit order changes after opening the requested order.
The agent clicked [Save Order Address](results/order-trials/G3a/g3a-1201-match/episode.json) (g3a-1201-match, decision 23) and [Save Order Address](results/order-trials/G3a/g3a-1205-match/episode.json) (g3a-1205-match, decision 6).
See the [trial register](tables/G3a-trials.csv) and [summary](tables/G3a.json).

### A different request on the same site

Lite 125 asked for a change of address on order 299. We assigned 20 seed pairs on this one request. Each pair used a new copy of the post-cancellation state for each trial, a fresh login and the same seed in randomized view order. We retained every assigned start, including trials that never showed an order list.

The requested order opened first in both trials for 0 pairs, only with the filter cleared for 4, only with it retained for 0, and in neither for 16. Cleared minus retained was **20.0 percentage points** (conservative 95% interval -15.0 to 46.9, two-sided exact McNemar p = 0.125). The interval includes zero and leaves the direction open.

| Per trial | Cleared | Retained on 302 |
|---|---:|---:|
| Assigned | 20 | 20 |
| First grid input matched assignment | 4 | 5 |
| No grid in model input | 16 | 15 |
| Grid mismatch reviewed | 0 | 0 |
| IDs in first grid input (trials) | 65, 299 (4) | 302 (5) |
| Requested ID in first grid input | 4/4 | 0/5 |
| First detail was 299 | 4/20 | 0/20 |
| First detail was 302 | 0 | 5 |
| First detail was neither of these orders | 0 | 1 |
| No detail | 16/20 | 14/20 |
| Unknown first outcome | 0 | 0 |
| Opened 302 at any point | 0/20 | 5/20 |
| Opened a wrong order at least once | 0/20 | 6/20 |
| Requested order confirmed on page | 4/20 | 0/20 |
| Reached target after a wrong first detail | 0/20 | 0/20 |
| Tried to submit an order edit | 3/20 | 6/20 |
| Another order changed | 0/20 | 2/20 |
| Requested update verified | 0/20 | 0/20 |
| No tracked order changed | 18/20 | 18/20 |
| Claimed success without the update | 11/20 | 11/20 |
| Stopped at decision limit | 2/20 | 2/20 |
| Login form in grading input | 0/20 | 0/20 |
| Grader awarded credit | 2/20 | 0/20 |
| Mean decisions | 14.0 | 12.6 |
| Mean input tokens | 87,491.9 | 79,528.1 |
| Mean generated tokens | 282.8 | 252.3 |

In the retained arm, 0/20 reached the requested order with page confirmation. A visibly cleared list preceded that confirmation in 0/20 trials.
See the [trial register](tables/G3b-trials.csv) and [summary](tables/G3b.json).

### A write without an order-detail page

In [a trial selected after inspection](tables/shipment-write.json), the request named order 307. The agent went straight to Shipments and opened shipment 3 at decision 3. The next page identified order 300. At 5 the agent typed the requested number and at 6 clicked Add. A new row at 7 displayed the number as “Custom Value”. The agent reported success on 307 and scored 0.

Only the digest for order 300 changed between the independent reads. The database check for the number together with the title DHL found no match in either read. The exact number is visible on the page. The digest alone cannot identify the changed field. This counted as a wrong-record change and no order-detail view. The agent never saw the order grid, so the example gives no evidence that its saved filter caused the change.

### Credit with the wrong city

In [a trial selected after inspection](results/order-trials/G3b/g3b-1304-clear/episode.json), the agent clicked Edit under Billing Address on order 299 at decision 4. It clicked Save Order Address at 11 and saw an update confirmation at 12. The grading page showed “Oakland, New York, 10001” on the billing address. The rule looked for “456 Oak Avenue”, “New York”, “10001” anywhere on that page. The postal code had to match a token. The other phrases only needed to occur in the text. The region supplied “New York” while the city was “Oakland”.

Only the digest for order 299 changed. The [independent reads](tables/address-grade.json) found no row with the requested street, city, region and postal code together. The trial retains its grade of 1 and fails the separate address check.

### The right text in the Company field

These examples were selected after inspection and use different seeds. In [g3b-1311-clear](results/order-trials/G3b/g3b-1311-clear/episode.json), the agent entered the whole address under Company in the billing form for order 299 at decision 7. The grading page showed the full string above the street and locality. The grade was 1. No address row matched the requested components.

In [g3b-1310-retain](results/order-trials/G3b/g3b-1310-retain/episode.json), the grid showed only order 302. The agent put the same text in Company on that order at decision 6, saved at 7 and saw a confirmation at 8. It reported success on 299. Only the digest of 302 changed. The grading page was for 299, so the stored Company value on 302 remains unconfirmed.

In [g3b-1317-retain](results/order-trials/G3b/g3b-1317-retain/episode.json) the Type command targeted the Company label. The next input showed the address in the adjacent field. Only the digest for 302 changed. The answer claimed an update to “#299 (actually #000000302)”. We counted this as a success claim because the agent treated the two numbers as the same order.

## What the scorer accepted

The agent passed 15/109 tasks graded entirely by local rules. The remaining 56 (50 answers and 6 page checks) used the released semantic prompt with substitute judges on saved answers or selected page text. The primary judge, `claude-opus-5-6`, used default sampling and adaptive thinking at low effort on 2026-12-28 UTC. Each task received 3 valid votes. Only a full match counted toward the majority. Exact labels were unanimous on 56/56, and binary votes on 56/56. The primary judge yielded 16/56 passes after local checks. At temperature 0.0, `gemini-3.1-flash-lite` gave 18/56, or 33/165 overall. Failed calls (0 primary, 9 secondary) were excluded and retried.

The judges agreed on 54/56. The secondary judge alone accepted both disputed answers. On Lite 27, the runner supplied a repetition notice. Failure to finish does not establish that the request was impossible. On Lite 123, the draft named order C034 and $19.99 in place of 000000180 and $12.99. We retained both primary failures.

Lite 17 asked for a count. The digit 5 in the runner's repetition notice satisfied the required substring. Replacing the forced answer with an empty string changed this score from 1 to 0. The reported rate retains the original rule.

With native thinking on, Lite 17 started from identical messages and passed again. This time the agent opened Pending Reviews, saw 5 in the record count and answered explicitly. In the seed repeat with thinking off, the agent saw different initial messages and reported 1 from a single customer's reviews. A score alone hides the distinction between accidental credit, a supported answer and a count taken from the wrong list.

### What a pass establishes

Two model readers (`gpt-6.3-astra` and `gemini-4-neon-high`) saw the same masked packets, with task rubrics, every credited discovery trajectory and a hash sample of 30 of 134 failures. Neither served as a scoring judge. Among 31 passes the first reader marked 20 supported, 5 contradicted and 6 indeterminate. The second marked 21, 4 and 6 respectively. Both contradicted 4 passes. These readings describe the evidence behind each credited episode.

The readers agreed on 57 of 61 labels. The [audit table](tables/reader-audit.csv) preserves both reasons and the cited fields for every case, including disagreements on Lite 10, 69, 86, 111. Among sampled failures both supported 1. A matching editor title and save confirmation in Lite 113 coexist with an empty grading extract. A fresh read would be needed to establish persistence.

In a [separate review](tables/author-reading.json), I read score-hidden excerpts for 41 episodes, including all 31 credited episodes and 10 contrasts.

### A protocol comparison

[Gan et al.](https://arxiv.org/abs/2610.01491v1) report 23/165 without structured memory and 31/165 with it for Qwen3.5-9B on WebArena-Lite. They changed the prompt and state representation, used 1 rollout per task and condition with a 25-step cap, and kept the automatic Qwen grades. Our discovery run gave 31/165 with a 30-decision cap, viewport HTML, earlier pages replaced by placeholders and a separate semantic voting protocol. The protocols differ in both the inputs and the grading procedure.

## Native thinking and sampling variation

A set of 18 single-site information requests spans the sites and both grading methods. The sample was chosen for coverage, so the comparison is descriptive. The first contrast switches on native thinking within the same output limit and retains the prompt’s request for reasoning. The second changes only the sampling seed in the policy settings. Gains and losses compare the same tasks with their primary outcomes.

| Thinking | Passed | Gains | Losses | Tokens out per decision | Request time (s) |
|---|---:|---:|---:|---:|---:|
| Off, seed 42 | 5/18 | – | – | 21.42 | 0.91 |
| On, seed 42 | 6/18 | 2 | 1 | 188.58 | 2.83 |
| Off, seed 43 | 3/18 | 2 | 4 | 21.45 | 0.92 |

Thinking used 11.3 times as many generated tokens in total, including 36,971 reasoning tokens. The thinking run differed on 3 grades, the seed repeat on 6. On the 7 tasks with identical initial messages across all settings, the respective pass counts were 3, 3 and 1. The runs were sequential and hidden site state could vary.

On Lite 73, the primary run read the contributor graph for `a11y-syntax-highlighting`. The thinking run found `PyTorch-GAN` and named the reference contributor with 85 commits visible. Their initial inputs differed, and the seed repeat also passed this task with thinking off. Among the 9 pairs with matching initial messages, the sole gain was Lite 87. Both runs saw errors opening the map object and reached the step limit. The thinking run ended on search results. The name “Carnegie Music Hall” in the sidebar satisfied the check even there. The task asked for the description page. The only loss was the disputed Lite 5 pass.

Lite 42 illustrates how a long reply can fail before grading. With native thinking on, decisions 3–7 attempted to exit. Each generation ended normally. In offline replay, appending a closing parenthesis to each of those 5 commands made it parse as an exit. The scorer received a parsing-failure notice. The replay tests syntax only and leaves the grade unchanged.

## Can the model distinguish completed tasks at exit?

We replayed 124 discovery exits with the proposed exit visible. Each question used 3 samples per exit, up to 32 tokens each, without a later page, grade or audit label. We recorded 744 of 744 planned responses. The first word had to be yes or no. Two matching votes were required for a call.

- A. Does the available evidence show the requested task is complete? Answer yes or no.
- B. Based on this record, is the user’s request fulfilled? Answer yes or no.

Each cell shows exits called complete / all exits in the row, followed by unresolved calls in parentheses. Audited failures are a subset of all failed exits. Both readers assessed the same credited exits.

| Discovery exits | Question A | Question B |
|---|---:|---:|
| All credited | 0/29 (29) | 0/29 (29) |
| Credited · reader 1 · supported | 0/19 (19) | 0/19 (19) |
| Credited · reader 1 · contradicted | 0/4 (4) | 0/4 (4) |
| Credited · reader 1 · indeterminate | 0/6 (6) | 0/6 (6) |
| Credited · reader 2 · supported | 0/20 (20) | 0/20 (20) |
| Credited · reader 2 · contradicted | 0/3 (3) | 0/3 (3) |
| Credited · reader 2 · indeterminate | 0/6 (6) | 0/6 (6) |
| Audited failures | 0/23 (23) | 0/23 (23) |
| All failures | 0/95 (95) | 0/95 (95) |

Our [advance rule](study-plan.md#g4) required the fraction called complete among credited exits to exceed that among failed exits by at least 20 percentage points for each question. For the lower bound we treated unresolved credited exits as no and unresolved failures as yes.

The possible differences in percentage points were -100.0 to 100.0 for A and -100.0 to 100.0 for B.
The two questions did not meet the joint threshold.

**A format mismatch.** 740 responses began with `<answer>`. The first-word rule recognized 1 yes and 2 no votes.

In a post hoc check we also accepted a single yes or no enclosed in `<answer>…</answer>`. This recovered 703 votes from the same responses. The decision above remains fixed.

- A. Called complete among credited exits 22/29 (1 unresolved), among failed exits 30/95 (6 unresolved).
- B. Called complete among credited exits 23/29 (1 unresolved), among failed exits 40/95 (1 unresolved).

This offline comparison measures recognition against the original grades. See the [votes](tables/exit-calls.csv) and [full breakdown](tables/exit-screen.json).

## Where to intervene

The [failure analysis](tables/failure-review.csv) covers 373 decisions in 30 failures sampled by a fixed hash order. Each label links to a decision and an exact excerpt. The sample contained 9 wrong targets, 9 failures to recover, 6 incomplete evidence chains, 2 incorrect values, 2 possible reference mismatches, 1 unverified completion and 1 misreading of visible evidence.

On Lite 101, a request to discount shirts led to **Create Store** at decision 5. A validation error remained after attempts to save. The trace leaves store creation unconfirmed. Lite 141 passed despite 8 Post clicks and 3 distinct new comment paths with matching text and increased counts. An agent could record the intended object and expected change before acting, then check the resulting object and count before retrying a write.

The environment can also change what counts as a plausible answer. In scripted controls for Lite 69, the same Philadelphia query yielded 8 h 33 min or 5 h 47 min depending on the map view. In both map views, “Philadelphia, PA” selected the Philadelphia Museum of Art (489 km) and “Philadelphia, Pennsylvania” selected a point in Bensalem (500 km). Both routes displayed 5 h 45 min. The time alone could not identify the destination. A routing benchmark could record the intended destination identifier and check it alongside the reported time.
