"""Run a synthetic two-turn episode. No model weights, benchmark answers or benchmark outcomes."""

import argparse
import json
import re
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from study import episode, params, tasks, URLS
from verify import check_reset
from replay import replay


class Fixture(BaseHTTPRequestHandler):
    def send_body(self, data, mime):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.send_body(
            b"""<html><body><button onclick="this.innerText='Orchid'">Reveal</button></body></html>""",
            "text/html",
        )

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        obs = request["messages"][-1]["content"]
        if "Orchid" in obs:
            command = 'exit(message="Orchid")'
        elif "Round 0" in obs:
            target = re.search(r'id="(\d+)"', obs)
            assert target, obs
            command = 'do(action="Click", element="' + target.group(1) + '")'
        else:
            raise ValueError(obs)
        msg = dict(role="assistant", content="<answer>" + command + "</answer>")
        self.send_body(
            json.dumps(
                dict(choices=[dict(message=msg, finish_reason="stop")], usage={})
            ).encode(),
            "application/json",
        )


def smoke(endpoint):
    with ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}"
        URLS["FIXTURE"] = url
        task = dict(
            tasks[0],
            task_id=-1,
            old_task_id=-1,
            sites=["fixture"],
            intent="Reveal the word.",
            start_url=url,
            require_login=False,
            storage_state=None,
            eval={
                "program_html": [],
                "eval_types": ["string_match"],
                "reference_answers": {"exact_match": "Orchid"},
            },
        )
        with tempfile.TemporaryDirectory() as tmp:
            r = episode(
                task, endpoint or url + "/v1", params(42, False), Path(tmp), True
            )
        check_reset(r)
        replay(r)
        assert (
            r["score"] == 1
            and r["steps"][0]["action"] == "CLICK"
            and r["stop"] == "exit"
        )
        print(
            json.dumps(
                dict(
                    kind=r["kind"],
                    reset=r["reset"],
                    actions=[s["action"] for s in r["steps"]],
                    reset_s=r["reset_s"],
                    click_s=r["steps"][0]["browser_s"],
                    request_s=[s["request_s"] for s in r["steps"]],
                    wall_s=r["wall_s"],
                )
            )
        )
        server.shutdown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--endpoint")
    parser.add_argument("--serve", type=int)
    args = parser.parse_args()
    if args.serve:
        ThreadingHTTPServer(("127.0.0.1", args.serve), Fixture).serve_forever()
    else:
        smoke(args.endpoint)
