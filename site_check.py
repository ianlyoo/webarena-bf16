"""Read-only checks on the live sandbox, independent of the model trajectory."""

import argparse
import tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright
from study import URLS, tasks, renew_comb, restrict


def check(site):
    with tempfile.TemporaryDirectory() as tmp:
        state = None
        if site != "wikipedia":
            renew_comb([site], tmp)
            state = Path(tmp) / f"{site}_state.json"
        with sync_playwright() as runner:
            browser = runner.chromium.launch()
            ctx = browser.new_context(storage_state=state)
            ctx.route("**/*", restrict)
            page = ctx.new_page()
            if site == "wikipedia":
                url = URLS["WIKIPEDIA"]
                response = page.goto(url)
                assert response.ok, response.status
                article = url.split("/A/")[0] + "/A/Carnegie_Mellon_University"
                response = page.goto(article)
                assert response.ok and "Carnegie Mellon" in page.title()
                assert "Pittsburgh" in page.locator("body").inner_text()
                print(
                    "Archived Wikipedia landing page and university article accessible"
                )
                for task_id, title, part in (
                    (102, "United_Airlines_Flight_93", 0),
                    (155, "TD_Garden", 1),
                ):
                    response = page.goto(url.split("/A/")[0] + "/A/" + title)
                    assert response.ok, (task_id, response.status)
                    reference = tasks[task_id]["eval"]["program_html"][part][
                        "required_contents"
                    ]
                    text = page.locator("body").inner_text()
                    assert all(token in text for token in reference["must_include"]), (
                        task_id
                    )
                    print(f"ID {task_id}: article contains reference location terms")
            elif site == "shopping":
                page.goto(URLS["SHOPPING"] + "/sales/order/history/")
                rows = page.locator("table#my-orders-table tbody tr")
                rows.first.wait_for()
                orders = [r.inner_text() for r in rows.all()]
                complete = next(r for r in orders if "Complete" in r)
                assert all(
                    x in complete
                    for x in tasks[46]["eval"]["reference_answers"]["must_include"]
                )
                print("ID 46: most recent complete order matches total")
                page.goto(tasks[4]["start_url"])
                assert "samsung" in page.title().lower()
                print("ID 4: product page resolves")
            elif site == "gitlab":
                for i in (9, 25):
                    url = tasks[i]["eval"]["reference_url"]
                    response = page.goto(url)
                    assert response.ok, (i, response.status)
                    assert page.url == url, (i, "unexpected redirect")
                assert (
                    "ffmpeg-python" in page.title().lower()
                    and "404" not in page.title()
                )
                page.get_by_text("question", exact=True).first.wait_for()
                print("IDs 9, 25: authenticated tasks page and issue filter accessible")
                for i, term in ((44, "better"), (45, "homepage")):
                    rubric = tasks[i]["eval"]
                    repo, iid = rubric["reference_url"].split("/-/issues/")
                    project = repo.removeprefix(URLS["GITLAB"] + "/").replace(
                        "/", "%2F"
                    )
                    data = ctx.request.get(
                        f"{URLS['GITLAB']}/api/v4/projects/{project}/issues/{iid}"
                    )
                    assert data.ok, (i, data.status)
                    issue = data.json()
                    assert term in issue["title"].lower()
                    reference = rubric["reference_answers"]["fuzzy_match"][0]
                    assert issue["state"] in ("opened", "closed")
                    assert ("closed" in reference) == (issue["state"] == "closed")
                    print(f"ID {i}: issue title and {issue['state']} state match")
            elif site == "shopping_admin":
                page.goto(URLS["SHOPPING_ADMIN"])
                page.get_by_text("Dashboard", exact=True).first.wait_for()
                print("Admin dashboard accessible")
                top = page.locator("#topSearchGrid_table tbody tr td:first-child")
                dashboard = top.all_inner_texts()[:3]
                report = page.locator(
                    'a[href*="/search/term/report/"]'
                ).first.get_attribute("href")
                invoice = page.locator(
                    'a[href*="/sales/invoice/"]'
                ).first.get_attribute("href")
                page.goto(report)
                rows = (
                    page.locator("table")
                    .first.locator("tbody tr")
                    .evaluate_all(
                        "rows=>rows.map(row=>[...row.cells].map(c=>c.innerText.trim()))"
                    )
                )
                ranked = sorted(
                    [
                        (r[1], int(r[-1]), int(r[-2]))
                        for r in rows
                        if len(r) == 5 and r[0].isdigit()
                    ],
                    key=lambda row: -row[1],
                )
                expected = tasks[8]["eval"]["reference_answers"]["must_include"]
                assert [r[0] for r in ranked[:3]] == expected, ranked
                assert dashboard == [r[0] for r in ranked if r[2] > 0][:3], dashboard
                print("ID 8: report (term, hits, results)", ranked[:4])
                print("ID 8: dashboard top three", dashboard)
                page.goto(invoice)
                row = page.locator("table tbody tr[data-repeat-index]").filter(
                    has=page.get_by_text("000000002", exact=True)
                )
                row.first.wait_for()
                assert row.count() == 1
                assert all(
                    value in row.inner_text()
                    for value in tasks[21]["eval"]["reference_answers"]["must_include"]
                )
                print("ID 21: invoice 000000002 matches the reference total")
            elif site == "reddit":
                response = page.goto(URLS["REDDIT"] + "/f/books")
                assert response.ok, (14, response.status)
                assert "books" in page.title().lower()
                print("ID 14: books forum accessible")
                permalink = tasks[98]["eval"]["program_html"][0]["url"]
                response = page.goto(permalink)
                assert response.ok and page.url == permalink, (98, response.status)
                assert "adults reading" in page.title().lower()
                print("ID 98: reference thread matches the archived permalink")
            ctx.close()
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "site", choices=["shopping", "gitlab", "shopping_admin", "reddit", "wikipedia"]
    )
    check(parser.parse_args().site)
