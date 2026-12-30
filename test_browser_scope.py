"""A local redirect fixture. No network request leaves loopback."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

from playwright.sync_api import BrowserType, Error, sync_playwright

from browser_scope import admin_reset, browser_flags, comparison, navigation_report
import study


class RedirectTest(unittest.TestCase):
    def test_fresh_instance_needs_its_own_storage_and_correct_time(self):
        def utc(s):
            return f"2026-01-01T00:00:{s:02}+00:00"

        def episode(s):
            return dict(
                reset=dict(at_utc=utc(s)),
                wall_s=3,
                reset_s=1,
                steps=[
                    dict(
                        messages_sha256=str(s),
                        state=dict(html="Failed to synchronize data" if s == 3 else ""),
                    )
                ],
            )

        old = dict(
            image="a", running=False, mounts=0, started_utc=utc(0), finished_utc=utc(6)
        )
        new = dict(
            image="a", running=True, mounts=0, created_utc=utc(11), started_utc=utc(12)
        )
        episodes = {1: episode(13), 2: episode(8)}
        original = {1: episode(3)}
        result = admin_reset(dict(original=old, fresh=new), episodes, original)
        self.assertEqual(result["task_ids"], [1])
        view = result["initial_views"][0]
        self.assertTrue(view["original"]["sync_warning"])
        self.assertFalse(view["replacement"]["sync_warning"])
        for edit in [dict(mounts=1), dict(image="b"), dict(created_utc=utc(9))]:
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                admin_reset(
                    dict(original=old, fresh={**new, **edit}), episodes, original
                )

    def test_terminal_address_is_not_another_decision(self):
        error = dict(url="chrome-error://chromewebdata/", html="")
        step = dict(state=error, action="TYPE", execution_error="unavailable")
        run = {
            1: dict(steps=[step], final_state=error, score=0),
            2: dict(
                steps=[step], final_state=dict(url="https://example.invalid/"), score=0
            ),
        }
        report = navigation_report(run, study.URLS.values())
        self.assertEqual(report["non_site_ids"], [1, 2])
        self.assertEqual(report["external_ids"], [2])
        self.assertEqual(report["external_steps"], [])
        self.assertEqual(report["empty_html_ids"], [1, 2])
        self.assertEqual(len(report["empty_html_steps"]), 2)
        self.assertTrue(all(s["execution_error"] for s in report["empty_html_steps"]))

    def test_single_replacement_preserves_both_original_estimates(self):
        sites = study.URLS.values()

        def episode(seconds, address, score):
            return dict(
                steps=[dict(state=dict(url=address), action="CLICK")],
                reset=dict(at_utc=f"2026-01-01T00:00:{seconds:02}+00:00"),
                score=score,
            )

        local = "http://localhost:8083/"
        original = {1: episode(1, "https://example.invalid/docs", 0)}
        revised = {1: episode(9, local, 1), 2: episode(6, local, 1)}
        change = dict(
            replacement_ids=[1],
            activation_utc="2026-01-01T00:00:02+00:00",
            observations=[
                dict(utc="2026-01-01T00:00:03+00:00", task=1, flags=[]),
                dict(
                    utc="2026-01-01T00:00:05+00:00", task=2, flags=browser_flags(sites)
                ),
            ],
        )
        report = comparison(revised, original, sites, change)
        self.assertEqual(
            [(r["successes"], r["n"]) for r in report["estimates"]],
            [(2, 2), (1, 2), (1, 1)],
        )
        revised[1]["score"] = 0
        self.assertEqual(
            comparison(revised, original, sites, change)["estimates"][0]["successes"], 1
        )
        original[1]["steps"][0]["state"]["url"] = local
        with self.assertRaisesRegex(ValueError, "External document scan"):
            comparison(revised, original, sites, change)

    def test_count_affected_episodes_once(self):
        def page(url):
            return dict(state=dict(url=url), action="CLICK")

        inside = page("http://localhost:8083/")
        other = page("https://example.invalid/docs")
        error = page("chrome-error://chromewebdata/")
        run = {
            1: dict(score=1, steps=[inside, error]),
            2: dict(score=0, steps=[inside, other, other]),
        }
        report = navigation_report(run, study.URLS.values())
        self.assertEqual(report["external_ids"], [2])
        self.assertEqual(report["non_site_ids"], [1, 2])
        self.assertEqual(len(report["browser_internal_steps"]), 1)
        self.assertEqual(len(report["external_steps"]), 2)
        self.assertEqual(report["retained_n"], 1)
        self.assertEqual(report["retained_success_pct"], 100)

    def test_browser_scope(self):
        received = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                received.append((self.server.server_port, self.path))
                if self.path in ("/outside", "/inside"):
                    self.send_response(302)
                    host = source if self.path == "/inside" else other
                    self.send_header("Location", host + "/arrived")
                    self.end_headers()
                elif self.path.startswith("/click"):
                    href = other + "/arrived" if "direct" in self.path else "/outside"
                    target = "_blank" if "tab" in self.path else "_self"
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html")
                    self.end_headers()
                    self.wfile.write(
                        f'<html><body><a target="{target}" href="{href}">Open</a></body></html>'.encode()
                    )
                else:
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html")
                    self.end_headers()
                    self.wfile.write(b"ok")

            def log_message(self, *args):
                pass

        a, b = (ThreadingHTTPServer(("127.0.0.1", 0), Handler) for _ in range(2))
        for server in [a, b]:
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            Thread(target=server.serve_forever, daemon=True).start()
        source, other = [f"http://localhost:{server.server_port}" for server in (a, b)]
        with (
            sync_playwright() as p,
            patch.dict(study.URLS, {"FIXTURE": source}, clear=True),
        ):
            for protected in (False, True):
                browser = p.chromium.launch(
                    args=browser_flags([source]) if protected else []
                )
                try:
                    context = browser.new_context()
                    context.route("**/*", study.restrict)
                    page = context.new_page()
                    self.assertEqual(page.goto(source + "/inside").status, 200)
                    self.assertEqual(page.url, source + "/arrived")
                    received.clear()
                    with self.assertRaises(Error):
                        page.goto(other + "/arrived", timeout=5000)
                    self.assertFalse(received)
                    page.close()
                    page = context.new_page()
                    if protected:
                        with self.assertRaises(Error):
                            page.goto(source + "/outside", timeout=5000)
                        self.assertEqual(received, [(a.server_port, "/outside")])
                    else:
                        self.assertEqual(
                            page.goto(source + "/outside", timeout=5000).status, 200
                        )
                        self.assertEqual(
                            received,
                            [(a.server_port, "/outside"), (b.server_port, "/arrived")],
                        )
                finally:
                    browser.close()
        launch = BrowserType.launch

        def scoped(browser, **kwargs):
            return launch(browser, args=browser_flags([source]), **kwargs)

        def response(url, json, **kwargs):
            content = json["messages"][-1]["content"]
            if "Round 0" in content:
                element = re.search(r'id="(\d+)"', content).group(1)
                command = f'do(action="Click", element="{element}")'
            else:
                command = 'exit(message="done")'
            message = {"content": f"<answer>{command}</answer>"}
            from unittest.mock import Mock

            result = Mock()
            result.json.return_value = dict(
                choices=[dict(message=message, finish_reason="stop")], usage={}
            )
            return result

        for path in ("/click", "/click-tab", "/click-tab-direct"):
            task = dict(
                study.tasks[0],
                task_id=-1,
                old_task_id=-1,
                sites=["fixture"],
                intent="Open the link and finish.",
                start_url=source + path,
                require_login=False,
                storage_state=None,
                eval=dict(
                    program_html=[],
                    eval_types=["string_match"],
                    reference_answers={"exact_match": "done"},
                ),
            )
            received.clear()
            with (
                self.subTest(path=path),
                TemporaryDirectory() as directory,
                patch.object(BrowserType, "launch", scoped),
                patch.dict(study.URLS, {"FIXTURE": source}, clear=True),
                patch.object(study.requests, "post", response),
            ):
                result = study.episode(
                    task, source, study.params(42, False), Path(directory), True
                )
                first, last = result["steps"]
                self.assertEqual(
                    (first["action"], last["action"], result["stop"]),
                    ("CLICK", "STOP", "exit"),
                )
                self.assertTrue(all(port == a.server_port for port, _ in received))
                print(
                    json.dumps(
                        dict(
                            fixture=path,
                            second_state=last["state"]["url"].split(":")[0],
                            html=last["state"]["html"][:200],
                            execution_error=bool(first["execution_error"]),
                            termination=result["stop"],
                            outside_requests=sum(
                                port == b.server_port for port, _ in received
                            ),
                        )
                    )
                )
