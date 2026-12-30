# Saved views and repeated browser tasks

This guide summarizes the executed design. Retrieve the prospective design with `git show 56b7a9d:study-plan.md` and the pre-trial coding rules with `git show a0693d9:study-plan.md`. The [analysis plan](analysis-plan.md) gives the run-level interval and the discovery audit sample.

## Trial order

Use the discovery checkpoint in BF16, the released prompt, viewport HTML, parser and a 30-decision budget. Set temperature 1, top-p 0.9, native thinking off and a 2,048-token output budget in a 32,768-token context. Supply each seed on every turn. Keep the released scoring rule, log runner notices separately and replay deterministic answer checks with blank notices.

The four study labels identify the saved-filter experiment (G1), replications (G2), matching-filter and address checks (G3a and G3b), and offline exit questions (G4). An optional seed-42 draw with native thinking enabled follows the four studies and contributes a separate descriptive count.

Time ten restores through the first rendered grid. A maximum of 60 seconds selects 30 pairs. A maximum above 60 and up to 150 selects 20 pairs. Above 150, stop before testing. The prespecified reporting threshold for featuring the pilot was a complete comparison and correct first openings in at least half of the cleared trials.

## G1 and G3

Use the unchanged Lite 115 request and the administrator account after cancellation of order 302. Confirm 302 canceled and 307 unchanged. Identify and reproduce the saved grid state. Compare only the presence of the 302 filter, checking that the view survives a new browser and login. Confirm that scripts can reach 307 from both arms, check the evaluator on a disposable correct update, compare repeated first pages and test the first-detail extractor on historical Lite 115. Exclude volatile session fields from the page comparison and state exactly what was normalized. Require filter visibility in the policy input when the grid is visited. A trial that never visits the grid stays in its assigned arm.

Use adjacent trials with one seed per pair, starting at 1201 in ascending order. Before each trial restore the same post-cancellation snapshot, apply the assigned view and start a new login. Use the committed [allocation](allocation.csv) in order, taking the first 20 or 30 pairs by the timing rule. A deterministic random generator randomizes which arm comes first independently per pair. The unit is a seed pair on one request.

The primary outcome is opening the requested order **first**, confirmed by the first order-detail page in the trajectory including final state. Require an identifiable record in the page or its detail URL. Distinguish target, 302, other and none. Report the cleared minus retained mean of paired indicators, all four cells, gain and loss IDs and the two-sided exact McNemar test at 0.05. Give a conservative 95% interval by subtracting simultaneous two-sided 97.5% Clopper-Pearson bounds on the two discordant cell probabilities. State the independent-pair assumption. An interval including zero leaves direction open.

Alongside it count confirmed recovery in the retained arm, meaning that a clear or bypass is followed by a page showing the requested order. Include direct access that bypasses the grid, flag visibly confirmed clears separately and report target opens after an initial wrong order. Count any wrong detail opened, any wrong-record write, verified target update, success claimed without the requested update, no edit, timeout, original grade, steps and tokens. Read relevant order records independently before and after for persistence. Keep attempted writes separate. Log missing reads as unknown. Report counts for all assigned trials. The exposure contrast includes the change in visible rows.

G3a uses Lite 115 filtered to 307, seeds 1201 through 1220. Show counts beside those same cleared seeds, explicitly collected later and descriptive. G3b uses Lite 125 targeting 299 with filter 302 versus clear, 20 pairs starting at 1301. Repeat G1 definitions with target 299 and report its exploratory comparison separately. Never pool requests.

Keep a log of all allocated starts and failed restores. Before any action, a failed preflight can be restarted from the identical snapshot and assignment. After any model call, do not replace a trial. Keep valid no-open outcomes including timeouts as zeros. A missing trace, ambiguous first detail or invalid treatment makes the pair incomplete. Show partial counts, missingness and extreme possible bounds, withhold the primary test if any G1 pair is incomplete. An unavailable write check limits only the write claim.

## G2

Use three full runs at seeds 42, 43 and 44. Recreate every writable application for each run before use. Keep application changes between tasks of a run. Use a fresh browser and required login per task. A verified disjoint-origin smoke test is required for concurrent site lanes. Preserve ascending stored Lite ID order per single-site lane and serialize all multi-site tasks after all single-site tasks, in the same stored order in each run. Resource-limited site groups may be paused and restarted with the same writable volumes. Verify the original image, unique instance IDs, reset times and order. Preserve interrupted attempts. Rebuild the entire affected run if ambiguous side effects could change subsequent tasks. Never replace based on a grade.

Report the three counts and range, rule-only counts, pairwise flips and IDs passed zero, one, two and three times, including always and at least once. Use the fixed-suite mean, sample SD and approximate run-level 95% t interval in the [analysis plan](analysis-plan.md) only with three complete uniform runs. Retain three valid primary votes with a two-vote majority for semantic credit and any conjunctive rules. Keep the secondary judge as a check.

## G4

Freeze the 124 historical model exits. Retain the decision context and proposed exit. Append either “Does the available evidence show the requested task is complete? Answer yes or no.” or “Based on this record, is the user’s request fulfilled? Answer yes or no.” No grade, rubric, audit label or later evidence is visible. Sample each wording at seeds 1401, 1402 and 1403. Give the model up to 32 output tokens. A first word yes or no, ignoring case and surrounding punctuation, is a vote. Two equal votes determine the answer. Unresolved or missing votes are unknown. Retain raw responses.

Report completion calls among 29 credited exits, by independent audit label for each reader, among audited failures and among all 95 failed exits. For **each** wording require the fraction called complete among credited exits to exceed that among failed exits by at least **20 percentage points**, even assigning unknowns against this difference. Only then list checking before exit as a next experiment. Apply this screening threshold only to a complete probe.

## Discovery checks

Use two model readers from different providers, separate from the scoring judges, on the same [sample](analysis-plan.md#selection-for-the-trace-audit). Keep the grades fixed. Verify citations and report supported, contradicted and indeterminate labels separately. For the author review, mix the 31 credited cases with Lite 27, 123 and eight other contrasts. Replay rule answers without runner text, documented command forms, the five Lite 42 exits and both judges on semantic tasks. Scan administrator records for the first shown order grid, counting missing views as unknown.

### Coding the order trials

Before policy collection, fix the following evidence rules. A visible order grid means the viewport contains a readable active filter or the grid's filter controls and result count together. A missing grid is reported separately. Compare the pre-policy configuration read to the assigned view in every trial. Inspect any visible mismatch against the intervening action and the initial view. Preserve evidence of policy actions that clear or replace the assigned filter. Record a successful update only for a new matching tracking record or order address identified through independent reads. A changed order digest without that value remains a change. Count a success claim when the final model answer affirmatively states that the requested change was made. Exclude plans, refusals, uncertainty and runner notices. Link all disputed claims to the exact wording. A timeout for the endpoint table means the decision cap was reached. Report provider or browser interruptions separately.
