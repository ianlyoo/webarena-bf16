"""A refused input has a digest, but contributes no policy action or tokens."""

from unittest import TestCase

from replay import CONTEXT_STOP, INTRO, check_context, context_error, digest
from verify import stopping_rule


class Refusal(TestCase):
    def test_http_error(self):
        for code, message in [
            (500, "context limit 32768 tokens, input 32769"),
            (400, "context limit 32768 tokens, input 79"),
            (400, "invalid template"),
        ]:
            with self.assertRaises(ValueError):
                context_error(code, message, "a" * 64)

    def test_unserved_request(self):
        first = {"role": "user", "content": "Task Instruction: find\n\nRound 0\n\n"}
        system = {"role": "system", "content": INTRO}
        response = {"role": "assistant", "content": "click"}
        steps = [
            dict(
                action="CLICK",
                raw=response,
                state={"html": "one"},
                messages_sha256=digest([system, dict(first, content=first["content"] + "one")]),
            )
        ]
        start = dict(first, content=first["content"] + "** Simplified html **")
        final = {"role": "user", "content": "Round 1\n\ntwo"}
        record = context_error(
            400, "context length 32768 tokens, input 32769 tokens",
            digest([system, start, response, final])
        )
        e = dict(
            task_id=0, steps=steps, context_error=record, intent="find", stop=CONTEXT_STOP,
            runner_notice="Early stop: " + CONTEXT_STOP, model_answer="",
            final_state={"html": "two"},
        )
        self.assertEqual(stopping_rule(steps, context=check_context(e)), CONTEXT_STOP)
        with self.assertRaises(ValueError):
            stopping_rule(steps)
        with self.assertRaises(ValueError):
            check_context(dict(e, final_state={"html": "replacement"}))
        with self.assertRaises(ValueError):
            check_context(dict(e, model_answer="done"))
