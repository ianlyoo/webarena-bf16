"""Launch the pinned, text-only BF16 server. Run on one BF16-capable NVIDIA GPU."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

MODEL = "Qwen/Qwen3.5-9B"
REVISION = "c202236235762e1c871ad0ccb60c8ee5ba337b9a"
ENGINE = "0.36.0"
ARGS = [
    "serve",
    MODEL,
    "--revision",
    REVISION,
    "--tokenizer-revision",
    REVISION,
    "--dtype",
    "bfloat16",
    "--kv-cache-dtype",
    "bfloat16",
    "--mamba-cache-dtype",
    "bfloat16",
    "--mamba-ssm-cache-dtype",
    "float32",
    "--language-model-only",
    "--tensor-parallel-size",
    "1",
    "--generation-config",
    "vllm",
    "--reasoning-parser",
    "qwen3",
    "--max-model-len",
    "32768",
    "--max-num-seqs",
    "4",
    "--gpu-memory-utilization",
    "0.85",
    "--seed",
    "42",
    "--host",
    "127.0.0.1",
    "--port",
    "8000",
]

if __name__ == "__main__":
    import torch, vllm
    from huggingface_hub import snapshot_download

    if vllm.__version__.split("+")[0] != ENGINE or not torch.cuda.is_bf16_supported(
        including_emulation=False
    ):
        raise RuntimeError("The pinned engine and native BF16 are required")
    subprocess.run(["nvidia-smi"], check=True)
    snapshot = Path(snapshot_download(MODEL, revision=REVISION))
    config = json.loads((snapshot / "config.json").read_text())
    if config["text_config"]["dtype"] != "bfloat16" or "quantization_config" in config:
        raise RuntimeError("Unexpected checkpoint precision")
    print(
        json.dumps(
            dict(
                model=MODEL,
                revision=REVISION,
                engine=vllm.__version__,
                torch=torch.__version__,
                cuda=torch.version.cuda,
                device=torch.cuda.get_device_name(0),
                dtype="bfloat16",
                template_sha256=hashlib.sha256(
                    (snapshot / "chat_template.jinja").read_bytes()
                ).hexdigest(),
                args=ARGS,
            )
        ),
        flush=True,
    )
    os.environ["HF_HUB_OFFLINE"] = "1"
    binary = Path(sys.executable).with_name("vllm")
    os.execv(binary, [str(binary), *ARGS])
