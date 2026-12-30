import json
import tempfile
import unittest
from pathlib import Path

from serve import checkpoint_dtypes


class Precision(unittest.TestCase):
    def test_serving_memory_and_context(self):
        from serve import ARGS

        for flag, value in (
            ("--gpu-memory-utilization", "0.90"),
            ("--max-model-len", "32768"),
            ("--max-num-seqs", "4"),
            ("--dtype", "bfloat16"),
            ("--kv-cache-dtype", "bfloat16"),
        ):
            self.assertEqual(ARGS[ARGS.index(flag) + 1], value)

    def test_live_server_evidence(self):
        from serve import ARGS, ENGINE, MODEL, REVISION
        from server_record import extract, validate

        start = {
            "model": MODEL,
            "revision": REVISION,
            "engine": ENGINE,
            "args": ARGS,
            "dtype": "bfloat16",
            "device": "Test GPU",
            "nvidia_smi": "Test GPU, 600.01, 23034",
            "started_utc": "2026-01-01T00:00:00+00:00",
            "torch": "test",
            "cuda": "test",
            "stored_parameters": {"BF16": 9653100528, "F32": 3840},
            "template_sha256": "a4aee8afcf2e0711942cf848899be66016f8d14a889ff9ede07bca099c28f715",
        }
        line = (
            f"model='{MODEL}', revision={REVISION}, tokenizer_revision={REVISION}, "
            "dtype=torch.bfloat16, max_seq_len=32768, quantization=None, "
            "kv_cache_dtype=bfloat16, download_dir='omit-me', "
        )
        boot = "MODELS " + json.dumps({"data": [{"id": MODEL, "max_model_len": 32768}]})
        log = json.dumps(start) + "\n" + line
        record = extract(log, boot)
        self.assertNotIn("omit-me", json.dumps(record))
        snapshot = f"/cache/models--{MODEL.replace('/', '--')}/snapshots/{REVISION}"
        offline = log.replace(f"model={MODEL!r}", f"model={snapshot!r}")
        self.assertEqual(extract(offline, boot), record)
        for wrong in (
            snapshot + "0",
            snapshot.replace("models--Qwen--", "models--Other--"),
        ):
            with self.assertRaises(ValueError):
                extract(offline.replace(snapshot, wrong), boot)
        self.assertEqual(validate(record)["device"], "Test GPU")
        import hashlib

        from verify import hardware_table

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.json"
            path.write_text(json.dumps(record))
            key = hashlib.sha256(path.read_bytes()).hexdigest()
            runs = {"primary": {45: {"server_sha256": key}}}
            self.assertIn(
                f"primary,45,{key},Test GPU,600.01,23034",
                hardware_table(runs, Path(folder)),
            )
            path.write_text(json.dumps(record, indent=2))
            with self.assertRaisesRegex(ValueError, "changed server"):
                hardware_table(runs, Path(folder))
        for old, new in (
            ("dtype=torch.bfloat16", "dtype=torch.float16"),
            ("kv_cache_dtype=bfloat16", "kv_cache_dtype=fp8"),
            ("quantization=None", "quantization=awq"),
            ("max_seq_len=32768", "max_seq_len=16384"),
        ):
            with self.assertRaises(ValueError):
                extract(log.replace(old, new), boot)
        with self.assertRaises(ValueError):
            extract(log, boot.replace("32768", "4096"))
        record["launcher"]["revision"] = "wrong"
        with self.assertRaises(ValueError):
            validate(record)

    def test_shard_header_policy(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            index = {"weight_map": {"w": "a", "x": "a"}}
            (path / "model.safetensors.index.json").write_text(json.dumps(index))
            for dtype in ("BF16", "F16", "U8"):
                header = json.dumps(
                    {
                        "w": {"dtype": dtype, "shape": [9653100528]},
                        "x": {"dtype": "F32", "shape": [3840]},
                    }
                ).encode()
                (path / "a").write_bytes(len(header).to_bytes(8, "little") + header)
                if dtype == "BF16":
                    self.assertEqual(checkpoint_dtypes(path)["BF16"], 9653100528)
                else:
                    with self.assertRaises(ValueError):
                        checkpoint_dtypes(path)
