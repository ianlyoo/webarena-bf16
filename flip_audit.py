"""Supply mixed, unlabelled evidence for independent assessment of changed scores."""

from hashlib import sha256

from blind import packet_bytes


def changed_pairs(baseline, thinking):
    if set(baseline) != set(range(165)) or baseline.keys() != thinking.keys():
        raise ValueError("Incomplete comparison")
    for i, off in baseline.items():
        on = thinking[i]
        s = off["settings"]["seed"]
        if (
            [e["task_id"] for e in (off, on)] != [i, i]
            or s != on["settings"]["seed"]
            or [
                e["settings"]["chat_template_kwargs"]["enable_thinking"]
                for e in (off, on)
            ]
            != [False, True]
            or not {off["score"], on["score"]} <= {0, 1}
        ):
            raise ValueError("Check pairing, settings and grades")
        if off["score"] == on["score"]:
            continue
        for arm, e in [("off", off), ("on", on)]:
            body = packet_bytes(e)
            digest = sha256(body).hexdigest()
            key = sha256(f"{s}/{i}/{arm}/{digest}".encode()).hexdigest()[:16]
            yield (
                dict(
                    case=key,
                    lite_id=i,
                    seed=s,
                    arm=arm,
                    digest=digest,
                    steps=len(e["steps"]),
                ),
                body,
            )


def export(folder, pairs):
    records = sorted(pairs, key=lambda pair: pair[0]["case"])
    if len({r["case"] for r, _ in records}) != len(records):
        raise ValueError("Duplicate case")
    folder.mkdir(parents=True, exist_ok=False)
    for row, data in records:
        (folder / (row["case"] + ".json")).write_bytes(data)
    return [r for r, _ in records]


def check_vote(packet, vote):
    """Check the evidentiary link and coding. A quote alone cannot validate a judgement."""
    from grader_audit import citation

    aliases = {
        "supported": "supported",
        "refuted": "contradicted",
        "uncertain": "indeterminate",
        "contradicted": "contradicted",
        "indeterminate": "indeterminate",
    }
    if (
        vote["task_id"] != packet["task_id"]
        or vote["label"] not in aliases
        or type(vote["score"]) is not int
        or vote["score"] != int(vote["label"] == "supported")
        or not vote["reason"].strip()
        or not vote["excerpt"].strip()
        or len(vote["excerpt"]) > 120
        or type(vote["decision"]) is not int
        or type(vote["index"]) is not int
    ):
        raise ValueError("Invalid trace judgement")
    source = citation(packet, vote)
    if not isinstance(source, str) or vote["excerpt"] not in source:
        raise ValueError("Quote missing from cited field")
    return aliases[vote["label"]]


def check_ballot(packets, votes):
    import json

    cases = {r["case"]: (r, body) for r, body in packets}
    if (
        len(cases) != len(packets)
        or len(cases) != len(votes)
        or set(cases) != {r["case"] for r in votes}
    ):
        raise ValueError("Each unlabelled case needs one vote per reader")
    result = {}
    for vote in votes:
        key = vote["case"]
        record, body = cases[key]
        if record["digest"] != sha256(body).hexdigest():
            raise ValueError("Packet digest mismatch")
        result[key] = check_vote(json.loads(body), vote)
    return result


def assess(baseline, thinking, directory):
    import json

    from fixture_evidence import read

    packets = sorted(changed_pairs(baseline, thinking), key=lambda p: p[0]["case"])
    if [r for r, _ in packets] != read(directory / "packets.json"):
        raise ValueError("The changed-score sample or packet content differs")
    readers = [
        check_ballot(packets, read(directory / f"{role}.json")["votes"])
        for role in ("first", "second")
    ]
    settled = read(directory / "resolutions.json")
    differences = {key for key, value in readers[0].items() if value != readers[1][key]}
    if differences != set(settled):
        raise ValueError("Unresolved or extra reader disagreement")
    for record, body in packets:
        key = record["case"]
        i = record["lite_id"]
        left, right = [r[key] for r in readers]
        label = left
        if key in differences:
            label = check_vote(json.loads(body), settled[key])
        credit = (baseline if record["arm"] == "off" else thinking)[i]["score"]
        yield dict(
            **record,
            direction="gain" if thinking[i]["score"] else "loss",
            credit=credit,
            first=left,
            second=right,
            settled=label,
            both_supported=int(left == right == "supported"),
        )
