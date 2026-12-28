"""Keep the launcher, device query, engine settings and admitted model length together."""

import argparse
import json
import re
from datetime import datetime, timedelta
from pathlib import Path

from serve import ARGS, ENGINE, MODEL, REVISION

TEMPLATE = "a4aee8afcf2e0711942cf848899be66016f8d14a889ff9ede07bca099c28f715"
LENGTH = int(ARGS[ARGS.index("--max-model-len") + 1])
EXPECTED = [
    f"model={MODEL!r}",
    f"revision={REVISION}",
    f"tokenizer_revision={REVISION}",
    "dtype=torch.bfloat16",
    f"max_seq_len={LENGTH}",
    "quantization=None",
    "kv_cache_dtype=bfloat16",
]


def validate(record):
    start = record["launcher"]
    if (
        start["model"] != MODEL
        or start["revision"] != REVISION
        or start["args"] != ARGS
        or start["template_sha256"] != TEMPLATE
        or start["engine"].split("+")[0] != ENGINE
        or start["dtype"] != "bfloat16"
        or start["stored_parameters"] != {"BF16": 9653100528, "F32": 3840}
        or record["resolved_fields"] != EXPECTED
        or record["served_model"] != {"id": MODEL, "max_model_len": LENGTH}
    ):
        raise ValueError("Launch, resolved precision or admitted model mismatch")
    name, driver, memory = start["nvidia_smi"].split(", ")
    if not (
        name
        and driver
        and int(memory) > 0
        and start["device"]
        and start["torch"]
        and start["cuda"]
        and datetime.fromisoformat(start["started_utc"]).utcoffset() == timedelta(0)
    ):
        raise ValueError("Missing hardware or startup evidence")
    return {
        "device": name,
        "driver": driver,
        "memory_mib": int(memory),
        "torch": start["torch"],
        "cuda": start["cuda"],
        "engine": start["engine"],
        "started_utc": start["started_utc"],
    }


def extract(log, boot):
    lines = re.sub(r"\x1b\[[0-9;]*m", "", log).splitlines()
    (start,) = (
        json.loads(s) for s in lines if s.startswith("{") and '"nvidia_smi"' in s
    )
    # Preserve only the exact resolved fields. Other log fields can contain paths.
    engine = next(
        (s for s in lines if "kv_cache_dtype=" in s and "max_seq_len=" in s), ""
    )
    # In offline mode vLLM resolves the repository to the local HF snapshot.
    # Match the full repository and revision before discarding the cache prefix.
    snapshot = f"models--{MODEL.replace('/', '--')}/snapshots/{REVISION}"
    engine = re.sub(
        r"(?<!\w)model='/[^'\n]*/" + re.escape(snapshot) + r"'(?=,|$)",
        lambda _: EXPECTED[0],
        engine,
    )
    fields = [
        field
        for field in EXPECTED
        if re.search(r"(?<!\w)" + re.escape(field) + r"(?=,|$)", engine)
    ]
    (models,) = (
        json.loads(s[7:]) for s in boot.splitlines() if s.startswith("MODELS ")
    )
    model = models["data"][0]
    record = {
        "launcher": start,
        "resolved_fields": fields,
        "served_model": {k: model.get(k) for k in ("id", "max_model_len")},
    }
    validate(record)
    return record


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("server_log", type=Path)
    parser.add_argument("models_log", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    record = extract(
        args.server_log.read_text(errors="replace"),
        args.models_log.read_text(errors="replace"),
    )
    args.output.write_text(json.dumps(record, indent=2) + "\n")
    print(json.dumps(validate(record)))
