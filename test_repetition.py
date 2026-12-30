from unittest import TestCase
from repetition import click_spacing, repeated_views


class RepeatedViewsTests(TestCase):
    def test_spacing_must_be_the_only_difference_and_the_run_must_continue(self):
        cmd = 'do(action="Click", element="7")'
        def reply(space):
            return dict(action="CLICK", command=cmd, parse_error="",
                        state={"html": "<p>Menu</p>", "url": "x"},
                        raw={"content": "<answer> " + cmd + space + "</answer>"})

        steps = [reply(s) for s in ("", " ", "", " ", "")]
        episode = dict(steps=steps, score=0, stop="exit")
        def read():
            return list(click_spacing({8: episode}, "off", 43))

        self.assertFalse(read())
        steps.append(dict(action="STOP", state={"html": "<p>Open</p>", "url": "x"}))
        row, = read()
        self.assertEqual((row["first_end"], row["decisions"], row["distinct_texts"]), (5, 6, 2))
        steps[1] = reply("  ")
        self.assertFalse(read())
        steps[1] = reply(" ")
        steps[2]["command"] = 'do(action="Click", element="8")'
        self.assertFalse(read())

    def test_view_sequence(self):
        def state(k):
            return {"html": f'<p id="{k}">Entry  {k}</p>', "url": "x"}

        steps = [dict(raw={"content": "scroll", "reasoning": str(k)},
                      action="SCROLL", state=state(k)) for k in range(5)]
        e = dict(steps=steps, final_state=state(5), score=0, stop="Same action for 5 times")

        def read():
            return list(repeated_views({4:e}, "on", 42))

        row, = read()
        self.assertEqual((row["text_changes"], row["distinct_texts"]), (5, 6))
        e["final_state"] = {"html": "<div> Entry 4 </div>", "url": "different"}
        row, = read()
        self.assertEqual((row["text_changes"], row["distinct_texts"]), (4, 5))
        self.assertEqual((row["one_url"], row["last_text_changed"]), (0, 0))
        steps[0]["raw"]["content"] = "click"
        with self.assertRaises(ValueError):
            read()
        e["stop"] = "exit"
        self.assertFalse(read())


class TypedInputTests(TestCase):
    def test_visible_property_and_attribute_are_separate(self):
        from repetition import repeated_typing

        def step(attrs):
            return dict(action="TYPE", element="12", command='do(action="Type", argument="A & B", element="12")',
                        state=dict(html=f'<input id="12" {attrs}>'), parse_error=None,
                        execution_error=None)

        live = 'data-value="A &amp; B"'
        old = 'value="old"'
        steps = [{}, step(old), step(live), step(live + " " + old),
                 step(live + ' value="A &amp; B"'), step("")]
        episode = dict(stop="Same action for 5 times", score=0, steps=steps)
        rows = list(repeated_typing({2: episode}, "on", 43))
        self.assertEqual([r["decision"] for r in rows], [2, 3, 4, 5, 6])
        self.assertEqual([r["live_match"] for r in rows], [0, 1, 1, 1, 0])
        self.assertEqual([r["value_present"] for r in rows], [1, 0, 1, 1, 0])
        self.assertEqual([r["value_matches"] for r in rows], [0, 0, 0, 1, 0])
        steps[3]["state"]["html"] *= 2
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            list(repeated_typing({2: episode}, "off", 43))
