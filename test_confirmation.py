import unittest
from confirmation import trials
from paired_power import power


class ConfirmationTests(unittest.TestCase):
    def test_dashboard_title_and_text(self):
        from confirmation_records import dashboard

        row = '<tr title="/sales/order/view/order_id/299/"><td>Customer</td></tr>'
        item = '<tr title="/catalog/product/edit/id/21/"><td>Book</td></tr>'
        a = dashboard(row + item, 299)
        b = dashboard(row + item.replace("Book", "Pen"), 299)
        self.assertEqual((a["target_rows"], a["ids_in_target_rows"], a["number_in_text"]), (1, 0, 0))
        self.assertEqual(a["product_rows"], 1)
        self.assertNotEqual(a["html_sha256"], b["html_sha256"])
        self.assertEqual(a["without_products_sha256"], b["without_products_sha256"])
        c = dashboard(row.replace("<td>Customer", '<td id="1">000000299') + item, 299)
        self.assertEqual((c["ids_in_target_rows"], c["number_in_text"]), (1, 1))
        self.assertNotEqual(a["without_products_sha256"], c["without_products_sha256"])
        self.assertEqual(dashboard(row.replace("299", "2991"), 299)["target_rows"], 0)

    def test_design(self):
        self.assertLess(power(53, 0.20, 0.02), 0.80)
        self.assertAlmostEqual(power(54, 0.20, 0.02), 0.8070958181895267)
        rows = list(trials())
        self.assertEqual(len(set(r["trial"] for r in rows)), 216)
        for k, (one, two) in enumerate(zip(rows[::2], rows[1::2])):
            self.assertEqual({one["arm"], two["arm"]}, {"retain", "clear"})
            self.assertEqual(one["seed"], two["seed"])
            self.assertEqual(one["seed"], 2101 + (k // 54) * 100 + k % 54)
            self.assertEqual((one["thinking"], two["thinking"]), (k >= 54, k >= 54))
