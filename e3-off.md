# Does clearing the saved view help when the requested order is visible?

## Hypothesis and allocation

For Lite 125, clearing the saved order filter should increase the chance that the agent opens order 299 first. Test this on a new sample with native thinking off. Keep the 20 earlier pairs separate. The earlier result of four versus zero motivates the design and does not enter the confirmatory test.

Use 54 new pairs (108 trials). For the exact two-sided McNemar test at 0.05, sum the trinomial probabilities over all rejecting counts of clear-only, retain-only and concordant pairs. With marginal probabilities 0.20 and 0.02 and no joint successes (a high-discordance planning scenario), 54 is the first size with at least 80% power (0.8071). The size applies to the first-open outcome. The prevalence of accurate saves and wrong writes may be much lower.

Seeds 2101–2154 index the pairs. Take seeds in order. For each seed draw one bit from a single Python Random(116003) sequence in that order, with 1 denoting clear first. Both members use that seed. The seed is a blocking label and need not synchronize samples across prompts. For every trial start a new writable copy of the same post-cancellation snapshot, set the saved order grid to either no filter or ID 302, check the state, use a fresh browser and login, and take an independent database read after the trial. Use one accelerator model, the original runner, fixed protocol.py settings with native thinking off, and the original 30-decision cap. No action repair.

## Outcomes and analysis

1. Primary outcome is the first confirmed order detail in order_views.inspect being 299. A trial that opens nothing is a failure. Report ambiguous traces and resolve them by reference to the ordered observations before analysis. Keep in the denominator all trials in which the agent changes the view or never reaches it.
2. Verified save requires a changed record for 299 with the requested address fields in the independent read (street, city, state and postal code). List the separate field results. Harness credit is recorded separately.
3. Wrong write means a persistent change to any other order in the before/after read, including when the intended order also changed. A wrong click alone does not qualify.
4. Code a claim when the final model answer asserts completion of the requested edit. Preserve the quoted answer. Exclude suggestions, future intentions, questions, explicit failure and runner notices from positive claims.

Report counts, denominators and Wilson 95% intervals per arm. Give the difference in proportions (clear minus retain), exact two-sided McNemar p and a conservative 95% interval using simultaneous exact bounds on the discordant cell probabilities as in order_analysis.paired. Only the first-open contrast with thinking off is primary. Report all others descriptively, including outcomes under retention. Do not infer a general improvement from this one workflow.

No efficacy stopping. Retain incomplete attempts as incidents and restart the same assigned trial from a fresh snapshot after an infrastructure interruption. Never replace a completed trial due to its behavior or score. Require the complete sample with readable pre/post evidence by 2026-12-31 00:00 UTC.
