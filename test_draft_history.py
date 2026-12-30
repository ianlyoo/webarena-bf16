from unittest import TestCase

from draft_history import drafts, refund_inputs
from replay import INTRO, digest


def state(message, notice=False, url="/contact/"):
    return dict(
        url=url,
        html=(
            '<button type="submit"><span id="8">Submit</span></button>'
            f'<textarea data-value="{message}"></textarea>'
            + ("Thanks for contacting us" if notice else "")
        ),
    )


class DraftTests(TestCase):
    def test_history_keeps_reply_but_replaces_previous_html(self):
        task = {"eval": {"program_html": [{"required_contents": {"fuzzy_match": ["001", "9.95"]}}]}}
        intro = dict(role="system", content=INTRO)
        prefix = "Task Instruction: Draft\n\nRound 0\n\n"
        first = dict(role="user", content=prefix + "001 9.95")
        reply = dict(role="assistant", content="order 001")
        prior = dict(role="user", content=prefix + "** Simplified html **")
        form = '<textarea id="7"></textarea>'
        second = dict(role="user", content="Round 1\n\n" + form)
        steps = [
            dict(action="CLICK", state={"html": "001 9.95"}, raw=reply,
                 messages_sha256=digest([intro, first])),
            dict(action="TYPE", element="7", state={"html": form, "url": "/contact/"},
                 raw={"content": "001"}, messages_sha256=digest([intro, prior, reply, second])),
        ]
        episode = dict(task_id=123, intent="Draft", page_evidence=["001"], score=0, steps=steps)
        order, price = refund_inputs(episode, "on", 42, task)
        self.assertEqual((order["html_at"], price["html_at"]), ("1", "1"))
        self.assertEqual((order["in_edit_input_at"], price["in_edit_input_at"]), ("2", ""))
        self.assertEqual((order["in_graded_text"], price["in_graded_text"]), (1, 0))
        steps[1]["execution_error"] = "failed"
        self.assertTrue(all(r["edit_at"] == "" for r in refund_inputs(episode, "on", 42, task)))
        steps[0]["state"]["html"] = "changed"
        with self.assertRaisesRegex(ValueError, "Input mismatch"):
            list(refund_inputs(episode, "on", 42, task))

    def test_confirmation_requires_new_message_reset_and_notice(self):
        def run(before, after, error=""):
            task = dict(
                task_id=1, intent="Draft a note via Contact Us", score=1, stop="exit",
                steps=[dict(state=before, action="CLICK", element="8", execution_error=error)],
                final_state=after,
            )
            row, = drafts({1: task, 2: dict(intent="Submit via Contact Us")}, "on", 42)
            return (row["submit_clicks"], row["confirmed_at"], row["final_message_chars"])

        success = state("", True, "/contact/index/")
        self.assertEqual(run(state("draft"), success), (1, "1", 0))
        self.assertEqual(run(state("draft"), success, "failed"), (0, "", 0))
        self.assertEqual(run(state("draft", True), success), (1, "", 0))
        self.assertEqual(run(state("draft"), state("draft", True)), (1, "", 5))
        self.assertEqual(run(state(""), success), (1, "", 0))
        self.assertEqual(run(state("draft"), state("")), (1, "", 0))
        self.assertEqual(run(state("draft"), state("", True, "/other")), (1, "", ""))
