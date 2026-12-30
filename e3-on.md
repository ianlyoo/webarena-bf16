# Can native thinking recover from the saved view?

Repeat the design in e3-off.md with native thinking enabled. The primary comparison within this experiment is the first opening of order 299 under clear versus retained. The prediction is that a stale view still reduces first opens even with thinking. Report the same independent save checks, wrong writes and success claims, with the same denominators, intervals and two-sided tests. Treat the comparison across thinking modes as exploratory.

Use 54 new pairs (108 trials) in seed order 2201–2254. Draw the order bits from Random(116003) after skipping the first 54 bits drawn individually by getrandbits(1) for the prior sample. Use the same order snapshot, one new copy and login per trial, one GPU model for both arms and the original policy and grader. Only enable_thinking changes within the policy settings beyond seeds. The same stopping and interruption rules apply, with a separate completeness requirement for this sample by 2026-12-31 00:00 UTC.

A trial whose prompt reaches the context limit is complete with that stop reason. An infrastructure interruption is a fault unrelated to the trajectory, such as a transport, GPU or site-host failure. Keep the 32,768-token context, with no clipping or resampling. Score the state at termination and count these stops by arm. A refused input incurs no generated action.

## Device and scheduling

The accelerator for this study is an NVIDIA A100-SXM4-80GB. Model requests are serialized. Estimate the clear versus retain effect within this sample. Report the two thinking conditions separately. A difference across devices cannot isolate thinking. Give first opens by scheduling lane descriptively without a test. Use the following schedule fixed before either study begins.

Start the repair study first. Run one intact pair from the saved-filter study during the first store phase of each repair run, in run order. Pair numbers 1 through 20 follow the registered stream in order, independent of outcomes. The remaining 34 pairs follow the repair study. Each arm of the repair comparison has ten runs with the same planned load. Retain all ten pairs per selected task and all 54 saved-filter pairs in their respective analyses.

Use a spare browser lane only with at most two store lanes, disjoint site ports and browser scopes, total container limits within 18 GB and at least 25 GiB free beyond the 27 GiB reserved for a fresh stack. If these conditions fail at the start, run separately. Close the saved-filter lane before the next site phase. In a conflict the repair study takes priority. Preserve an interrupted attempt and resume under the saved-filter interruption rule without blocking repair work. Keep every completed trial. At each block project the remaining repair duration. If the projection exceeds the data deadline, end sharing from the next block onward, record the change in a dated protocol note and complete the remaining pairs in order after the repair runs.

Record shared for the store episodes assigned a concurrent pair and for the two trials in that pair, and alone for other episodes. Label shared elapsed times and exclude them from time-per-pass comparisons with separate runs. Keep the 2026-12-31 00:00 UTC cutoff for each study independently. Omit an incomplete study in full.
