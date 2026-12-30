from unittest import TestCase

from address_history import address_row


class PageEvidence(TestCase):
    def test_form_route_and_graded_page_are_separate(self):
        address = "12 Center, East, MA, 00001"
        page = (
            '<div class="order-shipping-address"><address>'
            f'{address}<br>4 North Road<br>West, MA, 00002</address></div>'
        )
        order = "http://example.org/sales/order/view/order_id/"
        rule = dict(url=order + "299", locator="",
                    required_contents={"must_include": ["12 Center", "East", "00001"]})
        task = {"eval": {"program_html": [rule]}}
        form = (
            f'<div><label>Company</label><input data-value="{address}"></div>'
            '<button id="23">Save Order Address</button>'
        )
        save = dict(action="CLICK", element="23", state=dict(url="/edit", html=form))
        final = dict(url=order+"241/", html="You updated the order address.")
        episode = dict(task_id=125, intent="Modify the address of order #299 to "+address,
                       steps=[save], final_state=final, page_evidence=[page], score=1)
        row = address_row(episode, "off", 42, task)
        self.assertEqual((row["confirmation_orders"], row["target"]), ("241", 299))
        self.assertEqual((row["company_at"], row["save_at"]), ("1", "1"))
        self.assertEqual((row["billing_line"], row["shipping_line"]), (0, 1))
        save["state"]["html"] = form.replace("Company", "Street")
        self.assertEqual(address_row(episode, "off", 42, task)["company_at"], "")
        save["execution_error"] = "failed"
        self.assertEqual(address_row(episode, "off", 42, task)["confirmation_orders"], "")
        episode["score"] = 0
        with self.assertRaisesRegex(ValueError, "inclusion"):
            address_row(episode, "off", 42, task)
