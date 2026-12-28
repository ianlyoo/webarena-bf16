"""Build a private Chromium launcher for the local WebArena ports on Linux."""

import argparse
from datetime import datetime, timedelta
from pathlib import Path
import shlex
import socket
from urllib.parse import urlsplit


def navigation_report(run, sites, change=None):
    """Check observed document URLs only. These do not cover background requests."""
    origins = {urlsplit(site).netloc for site in sites}
    before, outside, internal, terminal, blank = [], [], [], [], []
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
            if step["state"].get("html") == "":
                blank.append(
                    dict(
                        task_id=i,
                        decision=n,
                        scheme=url.scheme,
                        action=step["action"],
                        execution_error=bool(step.get("execution_error")),
                    )
                )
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
        # A forced stop can leave a last document that never became a policy input.
        if "final_state" in episode:
            url = urlsplit(episode["final_state"]["url"])
            if url.netloc not in origins:
                terminal.append(
                    dict(
                        task_id=i,
                        scheme=url.scheme,
                        origin=url.netloc,
                        external=url.scheme not in ("chrome-error", "about"),
                    )
                )
    affected = sorted(
        {r["task_id"] for r in outside}
        | {r["task_id"] for r in terminal if r["external"]}
    )
    retained = [e for i, e in run.items() if i not in affected]
    successes = sum(e["score"] for e in retained)
    return dict(
        started_before_change=sorted(before) if change else None,
        non_site_ids=sorted({r["task_id"] for r in outside + internal + terminal}),
        terminal_non_site=terminal,
        empty_html_steps=blank,
        empty_html_ids=sorted({r["task_id"] for r in blank}),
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


def comparison(primary, originals, sites, change):
    """Blind to scores when determining which runs can enter each estimate."""
    replacement_ids = change["replacement_ids"]
    if sorted(originals) != replacement_ids or not originals.keys() <= primary.keys():
        raise ValueError("Missing original or replacement episodes")
    ordered = {**primary, **originals}
    source = navigation_report(ordered, sites, change)
    if source["external_ids"] != replacement_ids:
        raise ValueError("External document scan differs from the replacement set")
    if navigation_report(primary, sites, change)["external_ids"]:
        raise ValueError("Unresolved outside visit")
    before = set(source["started_before_change"])
    if sorted(before.intersection(source["non_site_ids"])) != replacement_ids:
        raise ValueError("Unaccounted non-site address before isolation")
    last, first = (r["task"] for r in change["observations"])
    order = sorted(ordered, key=lambda i: ordered[i]["reset"]["at_utc"])
    if order[len(before) - 1 : len(before) + 1] != [last, first]:
        raise ValueError("Browser change disagrees with episode order")
    if min(primary[i]["reset"]["at_utc"] for i in originals) <= max(
        e["reset"]["at_utc"] for e in ordered.values()
    ):
        raise ValueError("The replacement block must follow the primary pass")
    omitted = {i: e for i, e in primary.items() if i not in originals}
    rows = []
    for label, run in (
        ("isolation", primary),
        ("as_run", ordered),
        ("omitted", omitted),
    ):
        n = len(run)
        hits = sum(e["score"] for e in run.values())
        rows.append(
            dict(
                estimate=label,
                successes=hits,
                n=n,
                success_pct=round(hits * 100 / n, 2),
            )
        )
    return dict(
        estimates=rows,
        as_run_navigation=source,
        replacements=[
            dict(
                task_id=i, original=originals[i]["score"], isolated=primary[i]["score"]
            )
            for i in replacement_ids
        ],
    )


def admin_reset(receipt, primary, originals):
    """Connect the two container snapshots to the recorded browser sessions."""
    old, new = receipt["original"], receipt["fresh"]
    if (
        old["image"] != new["image"]
        or old["running"]
        or not new["running"]
        or old["mounts"] != 0
        or new["mounts"] != 0
    ):
        raise ValueError("Expected a separate administrator instance of the same image")

    def reset(e):
        return datetime.fromisoformat(e["reset"]["at_utc"])

    original = {**primary, **originals}
    end = max(
        reset(e) + timedelta(seconds=e["wall_s"] - e["reset_s"])
        for e in original.values()
    )
    if not (
        datetime.fromisoformat(old["started_utc"])
        < min(reset(e) for e in originals.values())
        <= max(reset(e) for e in originals.values())
        < datetime.fromisoformat(old["finished_utc"])
        < datetime.fromisoformat(new["created_utc"])
        <= datetime.fromisoformat(new["started_utc"])
        < min(reset(primary[i]) for i in originals)
        and end < datetime.fromisoformat(new["created_utc"])
    ):
        raise ValueError("Administrator lifecycle inconsistent with episode order")

    def first_view(e):
        first = e["steps"][0]
        return {
            "messages_sha256": first["messages_sha256"],
            "sync_warning": "Failed to synchronize data" in first["state"]["html"],
        }

    return {
        "image": new["image"],
        "created_utc": new["created_utc"],
        "task_ids": sorted(originals, key=lambda i: reset(primary[i])),
        "initial_views": [
            {
                "task_id": i,
                "original": first_view(originals[i]),
                "replacement": first_view(primary[i]),
            }
            for i in sorted(originals)
        ],
    }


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
    parser.add_argument(
        "--split", action="store_true", help="One launcher per task scope"
    )
    args = parser.parse_args()
    if args.split:
        scopes = {tuple(sorted(t["sites"])) for t in study.tasks.values()}
        for sites in sorted(scopes):
            install(
                args.source,
                args.target / "+".join(sites),
                [study.URLS[s.upper()] for s in sites],
            )
    else:
        install(args.source, args.target, study.URLS.values())
