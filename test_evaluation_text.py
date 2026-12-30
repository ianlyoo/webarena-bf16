"""Keep tasks, episodes, discordant pairs and individual reviews separate."""
from unittest import TestCase

from confirmation_records import csv_text
from evaluation_text import earlier_runs, flip_reading, grading_sensitivity, thinking
from matched_runs import analysis, audit_counts
from test_matched_runs import toy_rows


class EvaluationTextTests(TestCase):
    def test_earlier_device_runs_stay_separate(self):
        tables = {
            name + "-sites.csv": "group,successes,n,accelerator\n"
            f"All,{score},165,{gpu}\nMap,0,31,{gpu}\n"
            for name, score, gpu in (
                ("suite42", 2, "Device A"),
                ("suite43", 0, "Device A"),
                ("suite44", 1, "Device A"),
                ("thinking42", 3, "Device B"),
            )
        }
        result = earlier_runs(tables)
        self.assertIn("Device A", result)
        self.assertIn("Device B", result)
        self.assertIn("[2/165](tables/suite42-sites.csv)", result)
        self.assertIn("[0/165](tables/suite43-sites.csv)", result)
        self.assertIn("[3/165](tables/thinking42-sites.csv)", result)

    def test_three_changed_tasks_across_three_seeds(self):
        records = list(toy_rows())
        credited = next(r for r in records if r["arm"] == "on" and r["credit"])
        credited["stop"] = "limit"
        data = analysis(records)
        reviews = []
        for change in data["changes"]:
            for arm in ("off", "on"):
                gain = change["direction"] == "gain"
                credit = int(gain == (arm == "on"))
                support = credit and change["seed"] != 42
                label = "supported" if support else "indeterminate"
                reviews.append(dict(
                    **change, arm=arm, credit=credit, both_supported=int(support),
                    first=label, second=label, settled=label,
                ))
        data["audit-counts"] = list(audit_counts(data["changes"], reviews))
        data["audit"] = reviews
        tables = {f"e1-{name}.csv": csv_text(rows) for name, rows in data.items()}
        for arm in ("off", "on"):
            for seed, latency in zip((42, 43, 44), ("1.25", "2.03", "0.95")):
                tables[f"e1{arm}{seed}-sites.csv"] = (
                    f"group,mean_request_s\nAll,{latency}\nMap,0.14\n"
                )
        text = thinking(tables)
        self.assertIn("rose on 2 tasks and fell on 1. The remaining 162 tied.", text)
        self.assertIn("| Episodes | 495 | 495 |", text)
        self.assertIn("| Generated tokens per credit | 5,280 | 2,640 |", text)
        self.assertIn("| Prompt tokens per decision | 100.0 | 100.0 |", text)
        self.assertIn("| Generated tokens per decision | 16.0 | 16.0 |", text)
        self.assertIn("[1.25](tables/e1off42-sites.csv), [2.03](tables/e1off43-sites.csv)", text)
        self.assertIn("[0.95](tables/e1on44-sites.csv)", text)
        self.assertIn("| Failures at the context limit | 486 | 486 |", text)
        self.assertIn("| fixture | 165 | 0.6% | 1.2% | +0.6 |", text)
        self.assertIn("| Episodes ending in exit | 9 (1.8%) | 8 (1.6%) |", text)
        self.assertIn("| Credits without exit | 0 | 1 |", text)
        self.assertIn("| Failures at the step limit | 0 | 0 |", text)
        audit = flip_reading(tables)
        self.assertIn("| Thinking on | 4/6 | 0/6 |", audit)
        self.assertIn("| Thinking off | 2/3 | 0/3 |", audit)
        self.assertIn("9 score changes across 3 tasks", audit)
        self.assertIn("4 gains and 2 losses", audit)
        tables["e1-audit.csv"] = csv_text(reviews[:-1])
        with self.assertRaisesRegex(ValueError, "Incomplete review pair"):
            flip_reading(tables)
        data["usage"][-1]["passes"] += 1
        tables["e1-usage.csv"] = csv_text(data["usage"])
        with self.assertRaisesRegex(ValueError, "pass totals"):
            thinking(tables)

    def test_secondary_includes_all_checks_and_url_is_nested(self):
        tables = {
            "e1-grading.csv": (
                "group,episodes_per_mode,off_passes,on_passes\n"
                "rules,8,1,5\nsemantic,4,3,2\nurl_only,2,0,2\n"
            ),
            "e1-usage.csv": "arm,seed,episodes,passes\noff,All,12,4\non,All,12,7\n",
            "e1-seeds.csv": "seed\n42\n43\n",
            **{
                f"e1{arm}{seed}-judges.json": (
                    '{"secondary_successes":0,"combined_secondary_successes":%d}' % count
                )
                for arm, counts in (("off", [2, 3]), ("on", [4, 4]))
                for seed, count in zip((42, 43), counts)
            },
        }
        text = grading_sensitivity(tables)
        self.assertIn("4 versus 5 credits in 10 episodes", text)
        self.assertIn("5 versus 8 credits out of 12 per mode (+3)", text)
        tables["e1-usage.csv"] = tables["e1-usage.csv"].replace("12,7", "12,6")
        with self.assertRaisesRegex(ValueError, "partition"):
            grading_sensitivity(tables)

    def test_repair_distinguishes_episodes_from_replay_decisions(self):
        from evaluation_text import repair_findings

        tables = {
            "e2-tasks.csv": "pairs,shipped,repaired\n2,1,2\n2,1,1\n",
            "e2-primary.csv": "design,p,gains,losses,ties\ncohort,1,1,0,1\n",
            "e2-episodes.csv": "seed\n30\n31\n",
            "e2-effects.csv": (
                "outcome,pairs,shipped,repaired,delta,lo,hi\n"
                "credit,4,0.5,0.75,0.25,0,0.5\n"
            ),
            "e2-mechanisms.csv": (
                "arm,episodes,steps,rejected,truncated,lost_steps,corrected_exits,stop_context\n"
                "shipped,4,12,5,2,6,0,1\nrepaired,4,8,1,0,1,1,0\n"
            ),
            "e2-paths.csv": "first_difference\nparse\nreply\nreply\nnone\n",
            "e2-reach.csv": (
                "run,cause,decisions,episodes,tasks\nAll,all,17,9,4\nAll,exposed,13,7,3\n"
                "All,length,2,1,1\nAll,still_rejected,4,2,2\n"
            ),
        }
        text = repair_findings(tables, "Device", "abc", 512)
        for part in ("2/4 credits", "3/4 on", "30–31", "+25.00 percentage points",
                     "2 pairs first diverged", "2 replies hit the length limit",
                     "parsed 11 of the remaining 15 rejected commands",
                     "7 episodes across 3 tasks", "| Decisions with either problem | 6 | 1 |",
                     "| Context stops | 1 | 0 |", "512-token cap", "servers/abc.json"):
            self.assertIn(part, text)
        for file, before, after, error in [
            ("e2-paths.csv", "none\n", "", "paired histories"),
            ("e2-reach.csv", "rejected,4", "rejected,3", "Replay categories"),
            ("e2-mechanisms.csv", "shipped,4", "shipped,2", "denominators"),
            ("e2-primary.csv", "cohort", "full", "selection"),
        ]:
            with self.assertRaisesRegex(ValueError, error):
                repair_findings({**tables, file: tables[file].replace(before, after)},
                                "Device", "abc", 512)

    def test_filter_action_must_precede_first_target_row(self):
        from evaluation_text import filter_actions

        data = {
            "e3-episodes.csv": "trial,mode,arm,target_first\na,on,retain,1\nb,on,retain,1\nc,on,retain,0\n",
            "e3-on-navigation.csv": (
                "trial,first_grid_with_target,target_in_next_grid_input,target_observation\n"
                "a,8,7,9\nb,10,,11\n"
            ),
            "e3-on-filter-buttons.csv": "trial,target_appears_next\na,\nb,9\n",
        }
        self.assertIn("all 2 retained trials", filter_actions(data, "12"))
        data["e3-on-filter-buttons.csv"] = "trial,target_appears_next\na,\nb,4\n"
        with self.assertRaisesRegex(ValueError, "before the target"):
            filter_actions(data, "12")

    def test_verification_statement_does_not_assert_an_edit(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from evaluation_text import claim_wording

        row = dict(trial="example", mode="on", arm="retain", claim=0,
                   answer="The address of order #7 has been verified as: X",
                   changed_orders="8", wrong_write=1, verified_save=0)
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / row["trial"]
            folder.mkdir()
            for name, value, ids in [("before", "a", []), ("after", "b", [8])]:
                state = dict(orders={"7": "a", "8": value}, address=ids)
                (folder / f"{name}.json").write_text(json.dumps(dict(state=state)))
            table = {"e3-episodes.csv": csv_text([row])}
            text = claim_wording(table, Path(tmp), "7")
            self.assertIn("order 8 alone", text)
            self.assertIn("add one retained-view claim", text)
            row["claim"] = 1
            with self.assertRaisesRegex(ValueError, "verification statement"):
                claim_wording({"e3-episodes.csv": csv_text([row])}, Path(tmp), "7")

    def test_target_save_and_another_write_can_coincide(self):
        from evaluation_text import overlapping_saves

        key = "e3-episodes.csv"
        data = {key: (
            "mode,trial,verified_save,wrong_write,changed_orders\n"
            "on,a,1,0,299\non,b,0,1,302\n"
        )}
        self.assertEqual(overlapping_saves(data, "299"), "")
        data[key] += "on,c,1,1,299 302\n"
        text = overlapping_saves(data, "299")
        self.assertIn("`c`", text)
        self.assertIn("also changed 302", text)
        with self.assertRaisesRegex(ValueError, "simultaneous"):
            overlapping_saves({key: data[key].replace("299 302", "299")}, "299")

    def test_filter_schedule_preserves_pair_counts(self):
        from evaluation_text import filter_lanes

        data = {
            "e3-on-by-lane.csv": (
                "lane,arm,n,target_first\nshared,clear,2,1\nshared,retain,2,0\n"
                "alone,clear,3,1\nalone,retain,3,2\n"
            ),
            "e3-rates.csv": (
                "mode,outcome,arm,n,count\noff,target_first,clear,5,5\n"
                "on,target_first,clear,5,2\non,target_first,retain,5,2\n"
            ),
        }
        test = {"pairs": "5"}
        self.assertIn("shared 1/2 vs 0/2, alone 1/3 vs 2/3", filter_lanes(data, test))
        with self.assertRaisesRegex(ValueError, "Lane counts"):
            filter_lanes(data, {"pairs": "4"})
        data["e3-on-by-lane.csv"] = data["e3-on-by-lane.csv"].replace("retain,2,0", "retain,1,0")
        with self.assertRaisesRegex(ValueError, "Broken saved-filter pair"):
            filter_lanes(data, test)


class InterruptionTextTests(TestCase):
    def test_boundary_changes_need_a_new_description(self):
        from evaluation_text import interruptions

        tables = {
            "e1-interruption.csv": "run,lite_id,decisions_before_interruption\na,7,0\n",
            "e1-resumption.csv": "run,lite_id,comparison,first_request_change\n"
            "a,19,different,relative time only\na,19,different,\n",
        }
        result = interruptions(tables)
        self.assertIn("Lite 7", result)
        self.assertIn("Lite 19 after 2 decisions", result)
        for change in ("a,19,same,", "b,19,different,", "a,19,ended,"):
            with self.subTest(change=change), self.assertRaises(ValueError):
                interruptions(dict(tables, **{
                    "e1-resumption.csv": tables["e1-resumption.csv"].replace("a,19,different,", change)
                }))


class TypingLoopTextTests(TestCase):
    def test_dropdown_denominators(self):
        from evaluation_text import dropdown_summary

        rows = [
            dict(lite_id=4, seed=42, arm="on", comparable=int(item is not None), unchanged=item)
            for item in (1, 0, None)
        ]
        table = {"e1-option-values.csv": csv_text(rows)}
        self.assertIn("1 of 2 comparable transitions", dropdown_summary(table))
        rows[-1]["unchanged"] = 1
        with self.assertRaisesRegex(ValueError, "dropdown"):
            dropdown_summary({"e1-option-values.csv": csv_text(rows)})

    def test_missing_value_attribute_is_not_a_conflict(self):
        from evaluation_text import typing_loops

        table = {
            "e1-repetition.csv": "lite_id,arm,seed,action\n2,on,7,TYPE\n2,off,7,TYPE\n",
            "e1-type-repeats.csv": csv_text([
                dict(lite_id=2, arm=arm, seed=7, decision=step, live_match=int(step > 1),
                     value_present=int(arm == "on"), value_matches=0)
                for arm in ("on", "off") for step in range(1, 6)
            ]),
        }
        text = typing_loops(table)
        self.assertIn("In 2 episodes the selected field", text)
        self.assertIn("In 1 of those episodes", text)
        table["e1-type-repeats.csv"] = table["e1-type-repeats.csv"].replace(",off,7,5,", ",off,7,6,")
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            typing_loops(table)
