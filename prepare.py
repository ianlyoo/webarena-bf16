"""Build a text-only import of WebAgent-R1/Eval at an immutable revision."""

import ast
import subprocess
from pathlib import Path

REV = "354f5c18d4931941165ca3399b5a64e816b3295f"
ORIGIN = "https://github.com/weizhepei/WebAgent-R1.git"
ROOT = Path(__file__).resolve().parent
DEST = ROOT / ".cache" / "eval"
SOURCE = ROOT / ".cache" / "source"


def build(source=SOURCE):
    if not (source / ".git").exists():
        source.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "init", "-q", source], check=True)
    if subprocess.run(
        ["git", "-C", source, "cat-file", "-e", REV], stderr=subprocess.DEVNULL
    ).returncode:
        subprocess.run(
            ["git", "-C", source, "fetch", "--depth=1", ORIGIN, REV], check=True
        )
    base = REV + ":WebAgent-R1/Eval"

    def read(name):
        return subprocess.check_output(
            ["git", "-C", source, "show", base + "/" + name]
        ).decode()

    def write(name, text):
        path = DEST / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(text)

    files = subprocess.check_output(
        ["git", "-C", source, "ls-tree", "-r", "--name-only", base], text=True
    )
    for name in files.splitlines():
        if name.startswith(("browser_env/", "evaluation_harness/")) and name.endswith(
            (".py", ".js", ".json")
        ):
            code = read(name)
            if name == "evaluation_harness/evaluators.py":
                # The Lite split never uses ROUGE or image similarity.
                code = code.replace(
                    "import evaluate  # type: ignore[import]", ""
                ).replace("from evaluation_harness import image_utils", "")
                # Keep the evidence used to grade programmatic tasks before the browser closes.
                code = code.replace(
                    "            # If the selected element is None",
                    "            self.evidence.append(selected_element)\n            # If the selected element is None",
                )
            if name == "evaluation_harness/helper_functions.py":
                start = code.index("from llms.providers.openai_utils import")
                code = code[:start] + code[code.index("import logging", start) :]
                code = code.replace('os.environ["OPENAI_API_KEY"]', "None")
            if name == "browser_env/html_tools/fetch.py":
                code = code.replace('path="debug_info/screenshot_raw.png"', "").replace(
                    'path="debug_info/marked.png"', ""
                )
                code = code.replace("    save_debug_info(packet)", "")
                # A page with no root has no observable elements. Avoid a
                # second navigation or repeating the action that produced it.
                code = code.replace("document.documentElement.outerHTML",
                                    "document.documentElement?.outerHTML")
                code = code.replace("    page.evaluate(prepare_script)",
                    '    if packet["raw_html"] is None:\n        return None\n    page.evaluate(prepare_script)')
                code = code.replace('    raw_html = packet["modified_html"]',
                    '    if packet is None or packet["modified_html"] is None:\n        return {"html": ""}\n    raw_html = packet["modified_html"]')

                code = code.replace(
                    '    if not os.path.exists("debug_info"):\n        os.makedirs("debug_info")',
                    "",
                )
            if name == "browser_env/envs.py":
                code = code.replace(
                    "        if self.save_trace_enabled:",
                    "        self.context.route('**/*', self.site_route)\n        if self.save_trace_enabled:",
                    1,
                )
            write(name, code)
    for name in (
        "LICENSE",
        "agent/prompts/jsons/p_webrl_chat_think.json",
        "config_files/wa/test_webarena_lite.raw.json",
    ):
        write(name, read(name))
    # Retain the actual prompt, action extraction and stop logic without the unused ML providers.
    body = [
        "from __future__ import annotations",
        "import json, re",
        "from pathlib import Path",
        "from browser_env import ActionTypes, is_equivalent",
    ]
    for file in ("agent/prompts/prompt_constructor.py", "run.py"):
        text = read(file)
        for node in ast.parse(text).body:
            if getattr(node, "name", None) in (
                "PromptConstructor",
                "WebRLChatPromptConstructor",
                "early_stop",
            ):
                body.append(
                    ast.get_source_segment(text, node).replace(
                        "json.load(open(self.instruction_path))",
                        "json.loads(self.instruction_path.read_text())",
                    )
                )
    write("released.py", "\n\n".join(body) + "\n")
    print("Prepared WebAgent-R1", REV)


if __name__ == "__main__":
    build()
