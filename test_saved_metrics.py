from unittest import TestCase
from saved_metrics import wilson, summarize, read_matches


class SavedMetricsTests(TestCase):
    def test_field_group_does_not_borrow_the_preceding_label(self):
        from bs4 import BeautifulSoup
        from confirmation_case import field_label

        page = BeautifulSoup(
            '<form><div><label>Company</label><input id="a"/></div>'
            '<div><span data-text="Street Address">Street Address</span>'
            '<div><input id="b"/><input id="c"/></div></div>'
            '<div><input id="d"/></div>'
            '<div><label>First</label><label>Last</label><input id="e"/></div></form>',
            "html.parser",
        )
        self.assertEqual(field_label(page.label), "Company")
        self.assertEqual(
            [field_label(page.find(id=k)) for k in "abcdef"],
            ["Company", "Street Address", "Street Address", "unknown", "unknown", "unknown"],
        )

    def test_save_notice_belongs_to_a_decision_input(self):
        from confirmation_case import save_notices

        spec = dict(trial="example", seed=7, arm="clear")
        form = '<button id="6">Save Order Address</button>'
        notice = "<div>You updated the order address.</div>"
        click = dict(state=dict(html=form), action="CLICK", element="6")
        stop = dict(state=dict(html=notice), action="STOP")
        trace = dict(steps=[click, stop], stop="exit")
        row = save_notices(trace, spec)
        self.assertEqual((row["save_clicks"], row["notice_inputs"]), ("1", "2"))
        self.assertEqual((row["notice_after_click"], row["notice_at_exit"]), ("1", 1))
        failed = dict(click, execution_error="failed")
        self.assertEqual(save_notices(dict(trace, steps=[failed, stop]), spec)["save_clicks"], "")
        limited = dict(steps=[click], stop="limit", final_state=dict(html=notice))
        self.assertEqual(save_notices(limited, spec)["notice_inputs"], "")

    def test_target_visibility_and_last_page(self):
        from confirmation_records import navigation

        grid = dict(url="https://example.org/sales/order/",
                    html='<button id="22">Clear all</button><td>000000302</td>')
        shown = dict(grid, html='<a id="38">View</a><tr><td>000000299</td></tr>')
        detail = dict(url=grid["url"] + "view/order_id/299/", html="Order #000000299")
        click = dict(action="CLICK", element="22", state=grid, execution_error=None)
        steps = [click, dict(click, state=shown, element="38")]
        case = dict(trial="example", seed=8, arm="retain", confirmed_step=3)
        data = dict(steps=steps, final_state=detail)
        entry = navigation(data, case, 299)
        self.assertEqual((entry["first_grid_input"], entry["first_grid_with_target"]), (1, 2))
        self.assertEqual((entry["clear_clicks"], entry["target_in_next_grid_input"]), ("1", "1"))
        self.assertEqual(entry["decisions_from_target"], 0)
        back = grid["url"] + "index/order_id/302/"
        returned = [
            dict(click, state=dict(grid, url=back)),
            dict(steps[1], state=dict(shown, url=back)),
        ]
        self.assertEqual(navigation(dict(steps=returned), case, 299), entry)
        hidden = dict(grid, url=back.replace("302", "299"),
                      html="<span>000000299</span><tr><td>000000302</td></tr>")
        miss = navigation(dict(steps=[dict(click, state=hidden)]),
                          dict(case, confirmed_step=None), 299)
        self.assertIsNone(miss["first_grid_with_target"])
        steps.append(dict(click, state=detail))
        self.assertEqual(navigation(data, case, 299)["decisions_from_target"], 1)
        for action in [dict(click, element="3"), dict(click, execution_error="failed")]:
            e = navigation(dict(steps=[action], final_state=shown),
                           dict(case, confirmed_step=None), 299)
            self.assertEqual(e["clear_clicks"], "")
            self.assertIsNone(e["decisions_from_target"])
            self.assertIsNone(e["first_grid_with_target"])

    def test_individual_filter_button_requires_a_unique_id_and_next_input(self):
        from confirmation_records import navigation, navigation_tables

        url = "https://example.org/sales/order/"
        hidden = '<li><span>ID:</span> <span>302</span> <button id="7"> </button></li>'
        target = "<tr><td>000000299</td></tr>"
        case = dict(trial="trial", seed=1, arm="retain", confirmed_step=None)

        def scan(html, *, error="", include_next=True):
            click = dict(action="CLICK", element="7", execution_error=error,
                         state=dict(url=url, html=html))
            shown = dict(action="SCROLL", state=dict(url=url, html=target))
            trace = dict(steps=[click, shown] if include_next else [click], final_state=shown["state"])
            routes, filters = navigation_tables([navigation(trace, case, 299)])
            self.assertEqual(routes[0]["clear_clicks"], "")
            self.assertNotIn("id_filter_clicks", routes[0])
            return filters[0]

        self.assertEqual(scan(hidden), dict(trial="trial", seed=1, arm="retain",
                        id_filter_clicks="1", filter_values="302", target_appears_next="1"))
        self.assertEqual(scan(hidden + target)["target_appears_next"], "")
        self.assertEqual(scan(hidden, include_next=False)["target_appears_next"], "")
        self.assertEqual(scan(hidden, error="failed")["id_filter_clicks"], "")
        for other in (hidden * 2, hidden.replace("ID:", "Name:"),
                      hidden.replace("</li>", "<button></button></li>"),
                      hidden.replace("> </button>", ">View</button>")):
            self.assertEqual(scan(other)["id_filter_clicks"], "")

    def test_scheduled_lanes(self):
        from confirmation import trials
        from confirmation_records import lane_tables

        rows = [dict(s, mode="on", target_first=1, verified_save=0, wrong_write=0,
                     claim=int(s["arm"] == "retain"), credit=0)
                for s in trials() if s["thinking"]]
        labels = {r["trial"]: "shared" if n < 40 else "alone" for n, r in enumerate(rows)}
        detail, groups = lane_tables(rows, labels, True)
        self.assertEqual(len(detail), 108)
        self.assertEqual([g["n"] for g in groups], [20, 20, 34, 34])
        self.assertEqual([g["claim"] for g in groups], [0, 20, 0, 34])
        with self.assertRaises(ValueError):
            lane_tables(rows, labels, False)
        for i in (2, 40, 96):
            bad = dict(labels)
            bad[rows[i]["trial"]] = "alone" if i < 40 else "shared"
            with self.assertRaises(ValueError):
                lane_tables(rows, bad, True)
        alone = dict.fromkeys(labels, "alone")
        self.assertEqual([g["n"] for g in lane_tables(rows, alone, False)[1]], [54, 54])

    def test_bounds(self):
        self.assertAlmostEqual(wilson(0, 20)[1], 0.16112515805281938)
        self.assertAlmostEqual(wilson(20, 20)[0], 0.8388748419471806)

    def test_fields_on_one_address(self):
        rows = [
            dict(street=True, city=True, state=True, zip=False),
            dict(street=False, city=True, state=True, zip=True),
        ]
        self.assertFalse(read_matches(rows))
        rows[0]["zip"] = True
        self.assertTrue(read_matches(rows))

    def test_pairs(self):
        rows = [
            dict(
                task_id=125,
                seed=s,
                thinking=False,
                arm=a,
                target_first=a == "clear" and s < 6,
                verified_save=False,
                wrong_write=False,
                claim=False,
            )
            for s in range(54)
            for a in ("clear", "retain")
        ]
        rates, effects = summarize(rows)
        self.assertEqual(effects[0]["p"], 0.03125)
        self.assertEqual(rates[0]["count"], 6)
        self.assertEqual(effects[0]["delta"], 6 / 54)
        with self.assertRaises(ValueError):
            summarize(rows[2:])
