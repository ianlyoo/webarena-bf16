"""Build a private Chromium launcher for the local WebArena ports on Linux."""

import argparse
from datetime import datetime
from pathlib import Path
import shlex
import socket
from urllib.parse import urlsplit


def navigation_report(run, sites, change=None):
    """Check observed document URLs only. These do not cover background requests."""
    origins = {urlsplit(site).netloc for site in sites}
    before, outside, internal = [], [], []
    if change:
        first, second = change["observations"]
        activation = datetime.fromisoformat(change["activation_utc"])
        if first["flags"] or second["flags"] != browser_flags(sites):
            raise ValueError("Unexpected browser flags")
        if (
            not activation
            < datetime.fromisoformat(first["utc"])
            < datetime.fromisoformat(second["utc"])
        ):
            raise ValueError("Inconsistent browser observations")
    for i, episode in run.items():
        if change and datetime.fromisoformat(episode["reset"]["at_utc"]) < activation:
            before.append(i)
        for n, step in enumerate(episode["steps"], 1):
            url = urlsplit(step["state"]["url"])
            if url.netloc not in origins:
                target = (
                    internal if url.scheme in ("chrome-error", "about") else outside
                )
                target.append(
                    dict(
                        task_id=i,
                        decision=n,
                        scheme=url.scheme,
                        origin=url.netloc,
                        action=step["action"],
                    )
                )
    affected = sorted({r["task_id"] for r in outside})
    retained = [e for i, e in run.items() if i not in affected]
    successes = sum(e["score"] for e in retained)
    return dict(
        started_before_change=sorted(before) if change else None,
        non_site_ids=sorted({r["task_id"] for r in outside + internal}),
        browser_internal_steps=internal,
        external_steps=outside,
        external_ids=affected,
        external_successes=sum(run[i]["score"] for i in affected),
        retained_n=len(retained),
        retained_successes=successes,
        retained_success_pct=round(100 * successes / len(retained), 2)
        if retained
        else None,
    )


def browser_flags(sites):
    ports = set()
    for url in sites:
        host = urlsplit(url)
        if host.hostname != "localhost" or host.scheme != "http" or not host.port:
            raise ValueError("Only local benchmark sites are eligible")
        ports.add(host.port)
    if not ports:
        raise ValueError("Missing site ports")
    direct = ";".join(f"localhost:{port}" for port in sorted(ports))
    return [
        "--proxy-server=http://127.0.0.1:1",
        f"--proxy-bypass-list=<-loopback>;{direct}",
    ]


def install(source, target, sites):
    # Playwright resolves the headless executable relative to its browser cache.
    # A separate path leaves both the installed binary and the runner untouched.
    with socket.socket() as sock:
        if sock.connect_ex(("127.0.0.1", 1)) == 0:
            raise ValueError("The local reject port must have no listener")
    (executable,) = source.glob(
        "chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell"
    )
    flags = browser_flags(sites)
    target.mkdir(parents=True, exist_ok=False)
    wrapper = target / executable.relative_to(source)
    wrapper.parent.mkdir(parents=True)
    wrapper.write_text(
        "#!/bin/sh\nexec " + shlex.join([str(executable.resolve()), *flags]) + ' "$@"\n'
    )
    wrapper.chmod(0o755)
    print(*flags)


if __name__ == "__main__":
    import study

    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    install(args.source, args.target, study.URLS.values())
