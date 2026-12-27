"""Read-only checks on the live sandbox, independent of the model trajectory."""

import argparse
import tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright
from study import URLS, tasks, renew_comb, restrict


def check(site):
    with tempfile.TemporaryDirectory() as tmp:
        renew_comb([site], tmp)
        with sync_playwright() as runner:
            browser = runner.chromium.launch()
            ctx = browser.new_context(storage_state=Path(tmp) / f"{site}_state.json")
            ctx.route("**/*", restrict)
            page = ctx.new_page()
            if site == "shopping":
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
        "site", choices=["shopping", "gitlab", "shopping_admin", "reddit"]
    )
    check(parser.parse_args().site)
