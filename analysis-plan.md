# Analysis of the fixed suite

The estimate is mean harness success on Lite IDs 0–164 over three fresh stochastic runs. The discovery set has a different application history and contributes only to the separate discovery analyses. See the [study design](study-plan.md) for seeds, resets, order and the saved-view comparisons.

For each task, use the product of local checks and, where applicable, majority credit from three valid primary votes. The alternative judge and trace readings give sensitivity checks. Report counts, rates, range, sample standard deviation, pairwise changes and IDs passing zero, one, two or three times.

For the approximate 95% interval, take the mean of the three run rates plus or minus 4.302653 times their sample standard deviation divided by the square root of three, clipped to the probability scale. This run-level Student t interval assumes independent, normally distributed run rates on the fixed suite and has two degrees of freedom.

## Selection for the trace audit

Select all credited discovery episodes and the first 30 failures ordered by SHA-256 of UTF-8 `review-v2-ID`, replacing ID with the unpadded decimal Lite ID. Mix and sort by ID. Hide grade, judge votes and policy identity. Record a label and decision with an exact field excerpt for each case. The denominator for the share of contradicted passes is all credited episodes.

The interval for the repeated runs and the sampling rule for the retrospective audit are recorded in `git show b57a9ca:analysis-plan.md`. The execution design in `git show 56b7a9d:study-plan.md` replaces the initial schedule and intervention proposals.
