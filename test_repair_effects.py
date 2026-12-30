from unittest import TestCase

from repair_design import assignments, conditions, layout
from repair_effects import compare, episode, mechanisms, path_credits


def example(design, ids):
    return [
        dict(lite_id=i, arm=arm, seed=s, credit=int(arm=="repaired"),
             steps=2, any_rejection=0, rejected_steps=0)
        for _, arm, s in assignments(design) for i in ids
    ]


class RepairEffects(TestCase):
    def test_designs(self):
        full = conditions("full")
        self.assertEqual(set(full), {f"e2repaired{s}" for s in (42,43,44)})
        self.assertTrue(all(r["repaired"] for r in full.values()))
        cohort = conditions("cohort")
        self.assertEqual(len(cohort),20)
        self.assertTrue(all(r["thinking"] for r in cohort.values()))
        self.assertEqual(sum(r["repaired"] for r in cohort.values()),10)

    def test_phases(self):
        plan = [("store",{"a":[9,8,7],"b":[3,2]}), ("map",{"c":[1]}),
                ("store",{"joint":[4]})]
        self.assertEqual(layout(plan,[4,7,9]),[("store",{"a":[9,7]}),("store",{"joint":[4]})])
        self.assertEqual(layout(plan,[1,2,3,4,7,8,9]),plan)
        for bad in ([],[0],[7,7]):
            with self.assertRaises(ValueError):
                layout(plan,bad)

    def test_full_denominator(self):
        rows = example("full",range(165))
        effects, tasks, test = compare(rows,"full",range(165))
        self.assertEqual(len(tasks),165)
        self.assertEqual(effects[0]["pairs"],495)
        self.assertEqual(test["gains"],165)
        self.assertEqual([effects[0][k] for k in ("delta","lo","hi")],[1,1,1])

    def test_ten_pairs_per_task(self):
        rows = example("cohort",[1,2])
        for row in rows:
            row["credit"] *= int(row["seed"]<=3102)
        effects, tasks, test = compare(rows,"cohort",[1,2])
        self.assertEqual(effects[0]["pairs"],20)
        self.assertEqual([effects[0][k] for k in ("delta","lo","hi")],[.2,.2,.2])
        self.assertEqual(tasks[1]["delta"],.2)
        self.assertEqual(test["p"],.5)
        for invalid in (rows[:-1],rows+[rows[0]],rows[:-1]+[rows[0]]):
            with self.assertRaises(ValueError):
                compare(invalid,"cohort",[1,2])
        with self.assertRaises(ValueError):
            compare(example("full",[1,2]),"full",[1,2])

    def test_credits_follow_task_seed_and_arm_with_overlapping_exit_subset(self):
        rows, paths = [], []
        for task, seed, label, old, new, fix in [
            (1, 1, "none", 1, 1, 0), (1, 2, "parse", 0, 1, 1),
            (2, 1, "reply", 1, 0, 0), (2, 2, "messages", 0, 0, 1),
        ]:
            paths.append(dict(lite_id=task, seed=seed, first_difference=label))
            for arm, credit in (("repaired", new), ("shipped", old)):
                rows.append(dict(lite_id=task, seed=seed, arm=arm, credit=credit,
                                 corrected_exits=fix if arm == "repaired" else 0))
        data = {r["group"]: r for r in path_credits(rows, reversed(paths))}
        for label, key in [("none", "both_credited"), ("parse", "gained"),
                           ("reply", "lost"), ("messages", "neither")]:
            self.assertEqual(data[label][key], 1)
        self.assertEqual(data["corrected_exit"], dict(
            group="corrected_exit", pairs=2, both_credited=0, gained=1, lost=0, neither=1,
        ))
        with self.assertRaisesRegex(ValueError, "Unpaired"):
            list(path_credits(rows, paths[:-1]))

    def test_overlapping_rejections_and_cuts(self):
        step = dict(usage=dict(prompt_tokens=100,completion_tokens=50),
                    parse_error=True,finish="length",action="NONE",command="")
        stop = dict(step,parse_error=False,finish="stop",action="STOP",command='exit("done"')
        e = dict(task_id=2, score=0, steps=[step,stop], stop="exit",wall_s=1.0,
                 settings=dict(seed=42,max_tokens=None,chat_template_kwargs={"enable_thinking":True}))
        row = episode(e,"fixture","repaired")
        self.assertEqual([row[k] for k in ("rejected","truncated","lost_steps","corrected_exits")],
                         [1,1,1,1])
        totals = list(mechanisms([row]))[1]
        self.assertEqual((totals["any_lost"],totals["any_cut"],totals["stop_exit"]),(1,1,1))
        with self.assertRaises(ValueError):
            episode(e,"fixture","shipped")
