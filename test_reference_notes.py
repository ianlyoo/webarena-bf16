from unittest import TestCase
from reference_notes import notes


class ReferenceTests(TestCase):
    def test_notes_are_not_scores(self):
        task = dict(eval=dict(reference_answers={"fuzzy_match": ["N/A"]},
                              string_note="no such forum"), sites=["forum", "shop"])
        message = {"content": "reference answer: N/A"}
        e = dict(steps=[{"state": {"url":"http://store/a"}}],
                 final_state={"url":"chrome-error://chromewebdata/"},
                 judge_messages=[[message]], score=1)
        def row():
            return list(notes({1:e}, "off", 43, {1:task},
                              {"SHOP":"http://store", "FORUM":"http://forum"}))
        first, = row()
        self.assertEqual((first["note_in_judge_prompt"], first["credit"]), (0, 1))
        self.assertEqual((first["sites"], first["observed_sites"]), ("forum shop", "shop"))
        message["content"] += "\nNO such  forum"
        self.assertEqual(row()[0]["note_in_judge_prompt"], 1)
        task["eval"]["string_note"] = None
        self.assertEqual(row()[0]["note_in_judge_prompt"], "")
        message["content"] = "student answer: N/A"
        with self.assertRaises(ValueError):
            row()
        task["eval"]["reference_answers"] = None
        self.assertEqual(row(), [])
