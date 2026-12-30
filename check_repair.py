"""Exercise the patched action path against a synthetic local endpoint."""

from pathlib import Path
import json
import threading
from tempfile import TemporaryDirectory
from http.server import ThreadingHTTPServer
from smoke import Fixture
from study import episode, tasks, URLS, params, prompt, parse
from replay import replay, INTRO

STEPS = [
    ('do(action="Right Click", element="{id}")', "RIGHT_CLICK"),
    ('do(action="Wait")', "WAIT"),
    ("go_backward()", "GO_BACK"),
    ("go_forward()", "GO_FORWARD"),
    ('do(action="Switch Tab", argument="1")', "PAGE_FOCUS"),
    ('do(action="Switch Page", argument=0)', "PAGE_FOCUS"),
    ('exit(message="Orchid"', "STOP"),
]


class Endpoint(Fixture):
    def do_GET(self):
        if self.path == "/second":
            self.send_body(b"<html><body><button>Lily</button></body></html>", "text/html")
            return
        self.send_body(
            b"""<html><body><button oncontextmenu="event.preventDefault();
            location.href='/next'">Orchid</button></body></html>""",
            "text/html",
        )

    def do_POST(self):
        import re

        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert body["messages"][0]["content"] == INTRO
        assert body.get("max_tokens") is None
        obs = body["messages"][-1]["content"]
        k = int(re.search(r"Round (\d+)", obs)[1])
        command = STEPS[k][0].format(id=re.search(r'id="(\d+)"', obs)[1])
        msg = dict(role="assistant", content="<answer>" + command + "</answer>")
        reply = dict(choices=[dict(message=msg, finish_reason="stop")], usage={})
        self.send_body(json.dumps(reply).encode(), "application/json")


def exercise():
    for cmd, expected in [
        ("exit()", "STOP"),
        ('exit("x")', "STOP"),
        ('exit(message="x"', "STOP"),
        ('exit(message="x', "NONE"),
        ('exit(bad="x"', "NONE"),
        ("exit(", "NONE"),
        ("go_backward()", "GO_BACK"),
        ("go_forward()", "GO_FORWARD"),
        ('do(action="Switch Tab")', "NONE"),
        ('do(action="Switch Tab",argument=-1)', "NONE"),
        ('do("Switch Tab","2")', "PAGE_FOCUS"),
        ('do(action="Type",argument="x")', "NONE"),
    ]:
        action, _, _ = parse(prompt(), cmd)
        assert action["action_type"].name == expected, cmd
    with (
        ThreadingHTTPServer(("127.0.0.1", 0), Endpoint) as server,
        TemporaryDirectory() as tmp,
    ):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}"
        URLS["FIXTURE"] = url
        cfg = dict(
            tasks[0],
            task_id=-1,
            old_task_id=-1,
            sites=["fixture"],
            intent="Name the flower.",
            start_url=f"{url}/ |AND| {url}/second",
            require_login=False,
            storage_state=None,
            eval={
                "program_html": [],
                "eval_types": ["string_match"],
                "reference_answers": {"exact_match": "Orchid"},
            },
        )
        trace = episode(cfg, url + "/v1", params(42, True), Path(tmp), True)
        server.shutdown()
    replay(trace)
    assert trace["kind"] == "fixture" and trace["score"] == 1
    assert trace["reset"]["pages"] == 2
    assert [s["action"] for s in trace["steps"]] == [a for _, a in STEPS]
    assert not any(s.get("execution_error") for s in trace["steps"])
    assert [s["state"]["url"][len(url) :] for s in trace["steps"]] == [
        "/",
        "/next",
        "/next",
        "/",
        "/next",
        "/second",
        "/next",
    ]
    views = [s["state"]["html"] for s in trace["steps"][-3:]]
    assert ["Orchid" in view for view in views] == [True, False, True]
    assert ["Lily" in view for view in views] == [False, True, False]
    print("Synthetic only. Prompt, navigation, parser and unmodified grader passed.")


if __name__ == "__main__":
    exercise()
