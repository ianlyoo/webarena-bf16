"""Check every blinded citation against the snapshot that the reader received."""

from collections import Counter
import csv
from hashlib import sha256
from io import StringIO
import json

from blind import packet_bytes


def author_reading(counts, passes, agreement):
    """Check anonymous totals against the two readers' joint label counts."""
    labels = {"supported", "contradicted", "indeterminate"}
    pair_key = "author_contradictions_by_reader_pair"
    bounds = {"both_" + k: agreement[k] for k in labels}
    bounds["split"] = passes - sum(bounds.values())
    expected = {"credited_labels": labels, "contrast_labels": labels, pair_key: set(bounds)}
    if set(counts) != set(expected):
        raise ValueError("Unexpected reading groups")
    for name, row in counts.items():
        if set(row) != expected[name] or any(type(v) is not int or v < 0 for v in row.values()):
            raise ValueError("Invalid aggregate reading counts")
    credited = sum(counts["credited_labels"].values())
    contrasts = sum(counts["contrast_labels"].values())
    if credited != passes or contrasts != 10:
        raise ValueError("Reading totals differ from the planned packet")
    pairs = counts[pair_key]
    if sum(pairs.values()) != counts["credited_labels"]["contradicted"] or any(
        n > bounds[k] for k, n in pairs.items()
    ):
        raise ValueError("Inconsistent reader overlap")
    return dict(
        confirmed=credited + contrasts,
        credited_read=credited,
        contrast_read=contrasts,
        **counts,
    )


def selection(episodes):
    failures = sorted(
        (i for i, e in episodes.items() if not e["score"]),
        key=lambda i: sha256(f"review-v2-{i}".encode()).digest(),
    )
    return sorted([i for i in episodes if i not in failures] + failures[:30])


def citation(packet, vote):
    n = vote["decision"]
    if not 1 <= n <= len(packet["actions"]):
        raise ValueError("Decision outside trajectory")
    action = packet["actions"][n - 1]
    source = vote["source"]
    if source == "command":
        return action["command"]
    if source in ("html", "url"):
        return action["state"][source]
    if n != len(packet["actions"]):
        raise ValueError("Premature citation of terminal evidence")
    if source in ("final_html", "final_url"):
        return packet["final_state"][source[6:]]
    if source == "page" and 0 <= vote["index"] < len(packet["page_evidence"]):
        return packet["page_evidence"][vote["index"]]
    raise ValueError("Unknown evidence source")


def audit(episodes, root):
    ids = selection(episodes)
    votes = json.loads((root / "votes.json").read_text())["votes"]
    packets = json.loads((root / "packets.json").read_text())
    review = json.loads((root / "adjudication.json").read_text())
    if any([v["task_id"] for v in rows] != ids for rows in (votes, packets)):
        raise ValueError("Sample or order changed")
    second = json.loads((root / "second.json").read_text())["votes"]
    review2 = json.loads((root / "disagreements.json").read_text())
    if sorted(v["task_id"] for v in second) != ids:
        raise ValueError("Second sample changed")
    other = {v["task_id"]: v for v in second}
    outcomes = ("supported", "contradicted", "indeterminate")
    names = {
        "supported": "supported",
        "refuted": "contradicted",
        "uncertain": "indeterminate",
    }
    agreement = [Counter(), Counter()]
    counts2 = [Counter(), Counter()]
    differences = []
    counts = [Counter(), Counter()]
    splits = set()
    rows = []
    for vote, receipt in zip(votes, packets):
        i = vote["task_id"]
        episode = episodes[i]
        blob = packet_bytes(episode)
        label = names[vote["label"]]
        v = other[i]
        if (
            v["label"] not in outcomes
            or type(v["score"]) is not int
            or v["score"] != int(v["label"] == "supported")
            or not v["reason"].strip()
            or not 0 < len(v["excerpt"]) <= 120
            or v["excerpt"] not in citation(json.loads(blob), v)
        ):
            raise ValueError(f"Invalid second citation for {i}")
        if (
            receipt["digest"] != sha256(blob).hexdigest()
            or receipt["steps"] != len(episode["steps"])
            or label not in outcomes
            or type(vote["score"]) is not int
            or vote["score"] != int(label == "supported")
            or not vote["reason"].strip()
            or not 0 < len(vote["excerpt"]) <= 120
            or vote["excerpt"] not in citation(json.loads(blob), vote)
        ):
            raise ValueError(f"Invalid blind evidence for {i}")
        credit = episode["score"]
        counts[credit][label] += 1
        counts2[credit][v["label"]] += 1
        if label == v["label"]:
            agreement[credit][label] += 1
        else:
            differences.append(i)
        columns = {f"second_{k}": val for k, val in v.items() if k != "task_id"}
        columns["discussion"] = review2["decisions"].get(str(i), "")
        vote = dict(vote, label=label, **columns)
        if credit != vote["score"]:
            splits.add(str(i))
        rows.append(
            dict(
                **vote,
                harness=credit,
                adjudication=review["decisions"]
                .get(str(i), "")
                .replace("Refuted", "Contradicted")
                .replace("Uncertain", "Indeterminate"),
            )
        )
    if splits != set(review["decisions"]) or not all(review["decisions"].values()):
        raise ValueError("Revisit reader disagreements")
    fail, passed = counts
    total = sum(passed.values())
    failures = len(episodes) - total
    sampled = sum(fail.values())

    if set(map(str, differences)) != set(review2["decisions"]) or not all(
        review2["decisions"].values()
    ):
        raise ValueError("Resolve and preserve both labels on disputed items")
    if (review["reader"], review2["reader"]) != ("gpt-6.3-astra", "gemini-4-neon-high"):
        raise ValueError("Check reader independence")

    def grouped(counters):
        return {
            key: {k: counter[k] for k in outcomes}
            for key, counter in zip(("fail", "pass"), counters)
        }

    summary = dict(
        reader=review["reader"],
        second_reader=review2["reader"],
        n=len(ids),
        passes=total,
        failures=failures,
        sampled_failures=sampled,
        decisions=sum(p["steps"] for p in packets),
        by_grade=grouped(counts),
        second_by_grade=grouped(counts2),
        concordant=grouped(agreement),
        concordant_n=len(ids) - len(differences),
        reader_differences=differences,
        disagreement_ids=sorted(map(int, splits)),
    )
    author = author_reading(
        json.loads((root / "author-counts.json").read_bytes()), total, summary["concordant"]["pass"]
    )
    buffer = StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return {
        "author-reading.json": json.dumps(author, indent=2) + "\n",
        "reader-audit.csv": buffer.getvalue(),
        "reader-audit.json": json.dumps(summary, indent=2) + "\n",
    }


def findings(a, related, primary, budget, author):
    yes = a["by_grade"]["pass"]
    other = a["second_by_grade"]["pass"]
    if related["tasks"] != int(primary["n"]) or related["model"] != "Qwen3.5-9B":
        raise ValueError("Revisit model and benchmark comparison")
    return f"""### What a pass establishes

Two model readers (`{a["reader"]}` and `{a["second_reader"]}`) saw the same masked packets, with task rubrics, every credited discovery trajectory and a hash sample of {a["sampled_failures"]} of {a["failures"]} failures. Neither served as a scoring judge. Among {a["passes"]} passes the first reader marked {yes["supported"]} supported, {yes["contradicted"]} contradicted and {yes["indeterminate"]} indeterminate. The second marked {other["supported"]}, {other["contradicted"]} and {other["indeterminate"]} respectively. Both contradicted {a["concordant"]["pass"]["contradicted"]} passes. These readings describe the evidence behind each credited episode.

The readers agreed on {a["concordant_n"]} of {a["n"]} labels. The [audit table](tables/reader-audit.csv) preserves both reasons and the cited fields for every case, including disagreements on Lite {", ".join(map(str, a["reader_differences"]))}. Among sampled failures both supported {a["concordant"]["fail"]["supported"]}. A matching editor title and save confirmation in Lite 113 coexist with an empty grading extract. A fresh read would be needed to establish persistence.

In a [separate review](tables/author-reading.json), I read score-hidden excerpts for {author["confirmed"]} episodes, including all {author["credited_read"]} credited episodes and {author["contrast_read"]} contrasts.

### A protocol comparison

[Gan et al.]({related["url"]}) report {related["unmodified"]}/{related["tasks"]} without structured memory and {related["structured_memory"]}/{related["tasks"]} with it for {related["model"]} on {related["suite"]}. They changed the prompt and state representation, used {related["rollouts_per_task_per_condition"]} rollout per task and condition with a {related["steps"]}-step cap, and kept the automatic Qwen grades. Our discovery run gave {primary["successes"]}/{primary["n"]} with a {budget}-decision cap, viewport HTML, earlier pages replaced by placeholders and a separate semantic voting protocol. The protocols differ in both the inputs and the grading procedure."""
