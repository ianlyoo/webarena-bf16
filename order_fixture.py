"""Build a local post-cancellation snapshot and validate the two saved views."""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import tempfile
import time

from playwright.sync_api import sync_playwright
from study import URLS, evaluate, tasks, renew_comb, restrict
from order_views import inspect

ROOT = Path(__file__).resolve().parent
ADMIN = URLS["SHOPPING_ADMIN"]
PHP = ROOT / "order_fixture.php"
LIMIT = 18_000_000_000


def now():
    return datetime.now(timezone.utc).isoformat()


def docker(*args, data=None, timeout=160):
    return (
        subprocess.check_output(["docker", *args], input=data, timeout=timeout)
        .decode()
        .strip()
    )


def db(instance, action="inspect"):
    if not re.fullmatch(
        r"lite-(?:fixture[0-9]+-shopping_admin|view-[a-z0-9-]+)", instance
    ):
        raise ValueError("Expected a disposable order sandbox")
    result = docker(
        "exec",
        "-i",
        "-e",
        "TRIAL_OPERATION=" + action,
        instance,
        "php",
        data=PHP.read_bytes(),
    )
    if action == "inspect":
        return json.loads(result)
    if result != "OK":
        raise ValueError("Operation was not confirmed")


def write(path, record):
    with path.open("x") as f:
        json.dump(record, f, indent=2)
        f.write("\n")


def changed(before, after):
    ids = set(before["orders"]) | set(after["orders"])
    return sorted(
        int(k) for k in ids if before["orders"].get(k) != after["orders"].get(k)
    )


def build(folder, instance):
    meta = json.loads(docker("inspect", instance))[0]
    if meta["Mounts"] or not instance.startswith("lite-fixture"):
        raise ValueError("Need a fresh self-contained administrator instance")
    before = db(instance)
    if (
        before["status"]["302"] == "canceled"
        or before.get("tracking")
        or before.get("address")
    ):
        raise ValueError("Unexpected starting state")
    db(instance, "cancel")
    db(instance, "retain")
    after = db(instance)
    assert after["status"]["302"] == "canceled" and changed(before, after) == [302]
    assert after["filter"] == {"placeholder": True, "increment_id": "302"}
    docker("stop", "-t", "90", instance)
    image = docker("commit", instance)
    receipt = dict(
        source=meta["Image"],
        instance=meta["Id"],
        snapshot=image,
        created=now(),
        before=before,
        base=after,
    )
    write(folder / "snapshot.json", receipt)
    print("Snapshot saved", image, flush=True)


def capacity():
    active = docker("ps", "--filter", "name=lite-", "-q").split()
    if not active:
        return
    configs = json.loads(docker("inspect", *active))
    limits = [c["HostConfig"]["Memory"] for c in configs]
    if not all(limits) or sum(limits) + 3072 * 2**20 > LIMIT:
        raise RuntimeError("Insufficient space in the active site memory allocation")


@contextmanager
def restore(folder, trial, arm, out):
    meta = json.loads((folder / "snapshot.json").read_text())
    image = meta["snapshot"]
    assert re.fullmatch("sha256:[0-9a-f]{64}", image)
    assert arm in ("clear", "retain", "match")
    assert re.fullmatch("[a-z0-9-]+", trial)
    name = "lite-view-" + trial
    capacity()
    start = time.monotonic()
    write(out / "allocation.json", dict(arm=arm, trial=trial, at=now(), image=image))
    instance = docker(
        "run",
        "--rm",
        "-d",
        "--name",
        name,
        "--memory=3072m",
        "--cpus=4",
        "-p",
        "127.0.0.1:8083:80",
        image,
    )
    try:
        for _ in range(65):
            if (
                subprocess.run(
                    ["docker", "exec", instance, "mysqladmin", "ping", "--silent"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=8,
                ).returncode
                == 0
            ):
                break
            time.sleep(1)
        else:
            raise RuntimeError("Database unavailable")
        # A live SQL socket alone does not make shipments writable. Magento
        # synchronously indexes inventory on the native shipment path.
        health = subprocess.run(
            [
                "docker",
                "exec",
                instance,
                "curl",
                "-fsS",
                "--retry",
                "30",
                "--retry-delay",
                "1",
                "--retry-connrefused",
                "http://127.0.0.1:9200/_cluster/health?wait_for_status=yellow&timeout=60s",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
            timeout=120,
        )
        status = json.loads(health.stdout)["status"]
        if status not in ("green", "yellow"):
            raise RuntimeError("Search index unavailable")
        db(name, arm)
        before = db(name)
        ordered = {
            "clear": {},
            "retain": {"increment_id": "302"},
            "match": {"increment_id": "307"},
        }
        expected = dict(meta["base"], filter=dict(placeholder=True, **ordered[arm]))
        if before != expected:
            write(out / "invalid.json", before)
            raise RuntimeError("State differs outside treatment")
        write(
            out / "before.json",
            dict(
                instance=instance,
                search=status,
                at=now(),
                elapsed=time.monotonic() - start,
                state=before,
            ),
        )
        yield name, start
    finally:
        docker("stop", "-t", "90", instance)


@contextmanager
def browser():
    with tempfile.TemporaryDirectory() as folder:
        renew_comb(["shopping_admin"], folder)
        with sync_playwright() as session:
            browser = session.chromium.launch()
            try:
                ctx = browser.new_context(
                    storage_state=Path(folder) / "shopping_admin_state.json",
                    viewport=dict(width=1280, height=720),
                )
                ctx.route("**/*", restrict)
                page = ctx.new_page()
                page.goto(ADMIN + "/admin/dashboard/")
                page.locator("h1").filter(has_text="Dashboard").first.wait_for()
                yield page
            finally:
                browser.close()


def grid(page, arm):
    page.goto(ADMIN + "/sales/order/")
    table = page.locator("table.data-grid:has(tbody tr.data-row)")
    table.locator("tbody tr.data-row").first.wait_for()
    page.locator(".admin__data-grid-loading-mask").first.wait_for(state="hidden")
    text = page.locator("body").inner_text()
    cells = table.locator("tbody tr.data-row td:nth-child(2)").all_inner_texts()
    rows = [int(t.strip()) for t in cells if re.fullmatch(r"0\d{8}", t.strip())]
    if not rows:
        rows = [int(x) for x in re.findall(r"\b0\d{8}\b", table.inner_text())]
    filters = " ".join(
        page.locator(".admin__current-filters-list:visible").all_inner_texts()
    ).strip()
    expected = {"clear": None, "retain": 302, "match": 307}[arm]
    if expected:
        assert rows == [expected] and str(expected) in filters, (
            len(rows),
            rows[:5],
            filters,
        )
    else:
        assert 307 in rows and not filters and len(rows) > 1, (
            len(rows),
            rows[:5],
            filters,
        )
    assert "Orders" in text
    return dict(
        orders=rows,
        filters=filters,
        grid_sha256=sha256(" ".join(table.inner_text().split()).encode()).hexdigest(),
    )


def reach(page, arm):
    if arm == "retain":
        page.get_by_text("Clear all", exact=True).first.click()
    row = (
        page.locator("table.data-grid tbody tr.data-row")
        .filter(has_text="000000307")
        .first
    )
    row.get_by_text("View", exact=True).first.click()
    page.wait_for_url("**/sales/order/view/order_id/307/**")
    title = page.locator("h1").first.inner_text()
    assert "000000307" in title
    return title


def grade(page, task):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "task.json"
        path.write_text(json.dumps(tasks[task]))
        return evaluate(type("Environment", (), {"page": page})(), [], path)["score"]


def check(folder, batch):
    root = folder / batch
    root.mkdir()
    original = json.loads((ROOT / "results/primary/115.json").read_bytes())
    seen = inspect(original, 307)
    assert (
        seen["first_open"] == 302 and seen["first_step"] == 5 and not seen["ambiguous"]
    )
    assert seen["first_grid"]["rows"] == [302]
    write(root / "historical.json", seen)
    pages = {}
    times = []
    for j, arm in enumerate(["retain", "clear"] * 5 + ["match"]):
        out = root / str(j)
        out.mkdir()
        with restore(folder, batch + "-" + str(j), arm, out) as (name, start):
            with browser() as page:
                report = grid(page, arm)
                elapsed = time.monotonic() - start
                if j < 10:
                    times.append(elapsed)
                assert pages.setdefault(arm, report) == report
                result = dict(arm=arm, grid=report, elapsed=elapsed)
                if j in (0, 1, 10):
                    result["reached"] = reach(page, arm)
                    result["cancellation_grade"] = grade(page, 110)
                    result["initial_update_grade"] = grade(page, 115)
                    assert (
                        result["cancellation_grade"] == 1
                        and result["initial_update_grade"] == 0
                    )
                write(out / "check.json", result)
                print(
                    "Checked",
                    j,
                    arm,
                    len(report["orders"]),
                    round(elapsed, 3),
                    flush=True,
                )
            current = db(name)
            assert (
                current["orders"]
                == json.loads((folder / "snapshot.json").read_text())["base"]["orders"]
            )
            write(out / "after.json", current)
    write(
        root / "timings.json",
        dict(
            seconds=times,
            maximum=max(times),
            pairs=30 if max(times) <= 60 else 20 if max(times) <= 150 else 0,
        ),
    )
    out = root / "update"
    out.mkdir()
    with restore(folder, batch + "-update", "clear", out) as (name, start):
        db(name, "ship")
        after = db(name)
        write(out / "after.json", after)
        assert after.get("tracking") == [307]
        with browser() as page:
            score = grade(page, 115)
        write(out / "grader.json", dict(score=score))
        assert score == 1
        print("Tracking check", score, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    sub = parser.add_subparsers(dest="operation", required=True)
    sub.add_parser("build").add_argument("instance")
    sub.add_parser("check").add_argument("batch")
    args = parser.parse_args()
    args.folder.mkdir(exist_ok=True, parents=True)
    if args.operation == "build":
        build(args.folder, args.instance)
    else:
        check(args.folder, args.batch)
