from unittest import TestCase
from option_values import value_only


class DropdownTests(TestCase):
    def test_label_precedence_and_following_screen(self):
        def state(label="New York", value="12", url="form"):
            return dict(url=url, html=f'<select id="8" data-value="{value}">'
                        f'<option value="12">California</option><option value="43">{label}</option></select>')

        def rows(argument="43", label="New York", error="", after=None):
            step = dict(
                action="SELECT_DROPDOWN_OPTION", element="8", execution_error=error,
                command=f'do(action="Select Dropdown Option", argument="{argument}", element="8")',
                state=state(label), raw={}, parse_error=None,
            )
            episode = dict(task_id=5, intent="", steps=[step], final_state=after or state(), score=1)
            return list(value_only({5: episode}, "on", 42))

        row, = rows()
        self.assertEqual((row["option_label"], row["unchanged"]), ("New York", 1))
        self.assertEqual(rows(after=state(value="43"))[0]["unchanged"], 0)
        self.assertIsNone(rows(after=state(url="other"))[0]["unchanged"])
        self.assertIsNone(rows(after=state(label="Other"))[0]["unchanged"])
        self.assertFalse(rows(argument="new"))
        self.assertFalse(rows(label="Zone 43"))
        self.assertFalse(rows(error="timeout"))
        self.assertFalse(rows(argument="99"))
