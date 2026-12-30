"""Render the primary outcome distribution and the counts used to draw it."""

import csv
import io
import math
from collections import Counter

STOPS = {
    "exit": "Model exit",
    "Same action for 5 times": "Repetition",
    "Failed to parse actions for 5 times": "Parse errors",
    "Reach max steps 30": "Step limit",
}


def outcomes(primary):
    counts = Counter()
    for e in primary.values():
        n = len(e["steps"])
        if e["stop"] not in STOPS or not 1 <= n <= 30 or e["score"] not in (0, 1):
            raise ValueError("Unexpected final decision or grade")
        counts[n, e["stop"], e["score"]] += 1
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["decisions", "termination", "passed", "failed"])
    bars = []
    totals = Counter()
    for n in range(1, 31):
        row = Counter()
        for reason in STOPS:
            passed, failed = counts[n, reason, 1], counts[n, reason, 0]
            writer.writerow([n, reason, passed, failed])
            for score, count in [(1, passed), (0, failed)]:
                row[score] += count
                totals[reason, score] += count
        bars.append((row[1], row[0]))
    return output.getvalue(), figure(bars, totals)


def figure(bars, totals):
    height = max(5, math.ceil(max(map(sum, bars)) / 5) * 5)
    unit = 200 / height
    ink, teal, grey, rule = "#152b3d", "#096b70", "#b3c4ca", "#dbe4e6"
    lines = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1100" height="352" viewBox="0 0 1100 352" role="img">',
        "<title>Primary outcomes by episode length and stopping rule</title>",
        "<desc>Each bar counts episodes by number of policy decisions. The table separates passes and failures by stopping rule.</desc>",
        '<rect width="1100" height="352" fill="white"/>',
        f'<g fill="{ink}" font-family="Arial, Helvetica, sans-serif" font-size="22">',
        '<text x="10" y="30" font-size="25" font-weight="bold">Episodes</text>',
    ]
    for x, color, label in [(394, teal, "Passed"), (538, grey, "Failed")]:
        lines.append(
            f'<rect x="{x}" y="13" width="18" height="18" fill="{color}"/><text x="{x + 29}" y="30">{label}</text>'
        )
    for tick in range(0, height + 1, 5):
        y = 260 - tick * unit
        lines.append(
            f'<text x="37" y="{y + 7:.1f}" text-anchor="end">{tick}</text><path d="M48 {y:.1f}h600" stroke="{rule}"/>'
        )
    for n, (passed, failed) in enumerate(bars, 1):
        x = 48 + (n - 1) * 20
        base = 260
        for value, fill in [(passed, teal), (failed, grey)]:
            if value:
                base -= value * unit
                lines.append(
                    f'<rect x="{x + 2}" y="{base:.1f}" width="16" height="{value * unit:.1f}" fill="{fill}"/>'
                )
        if n == 1 or n % 5 == 0:
            lines.append(f'<text x="{x + 10}" y="292" text-anchor="middle">{n}</text>')
    lines += [
        '<text x="348" y="334" text-anchor="middle">Decisions per episode</text>',
        f'<path d="M679 9V336" stroke="{rule}" stroke-width="2"/>',
    ]

    def row(y, label, a, b, bold=False):
        weight = "bold" if bold else "normal"
        lines.append(
            f'<g font-weight="{weight}"><text x="704" y="{y}">{label}</text><text x="976" y="{y}" fill="{teal}" text-anchor="end">{a}</text><text x="1085" y="{y}" text-anchor="end">{b}</text></g>'
        )

    row(31, "Stop reason", "Passed", "Failed", True)
    for j, (reason, label) in enumerate(STOPS.items()):
        row(92 + 51 * j, label, totals[reason, 1], totals[reason, 0])
    for y in [53, 271]:
        lines.append(f'<path d="M704 {y}H1085" stroke="{rule}" stroke-width="2"/>')
    row(318, "All tasks", sum(p for p, _ in bars), sum(f for _, f in bars), True)
    lines.append("</g></svg>")
    return "\n".join(lines) + "\n"
