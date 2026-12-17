"""Single-turn offline DeepSeek adapter. Only the final action crosses the process boundary."""

import hashlib
import json
import resource
import subprocess
import tempfile
import time
from pathlib import Path

MODEL = "DeepSeek-R1-Distill-Qwen-7B-Q4_K_M.gguf"
MODEL_SHA = "731ece8d06dc7eda6f6572997feb9ee1258db0784827e642909d9b565641937b"
BINARY = "llama-b13404/llama-completion"
BINARY_SHA = "929f0038292c156ef823e9d8df2e5d43e46d018b819cb0ae4c0bfe411e5f201c"


def file_sha(path: Path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def verify(root: Path):
    for name, expected in ((BINARY, BINARY_SHA), (MODEL, MODEL_SHA)):
        if file_sha(root / name) != expected:
            raise ValueError(f"Digest mismatch for {name}")


def complete(
    root: Path, prompt: str, options: list[str], *, metal=True, timeout=180, examples=False
):
    if not prompt.isascii() or len(prompt) > 4096 or "<" in prompt or ">" in prompt:
        raise ValueError("Expected a plain bounded controller prompt")
    if not options or any(not s.isalnum() or not s.isascii() for s in options):
        raise ValueError("Expected action labels")
    root = root.resolve()
    grammar = "root ::= " + " | ".join(json.dumps(s) for s in options)
    text = "<｜User｜>" + prompt + "<｜Assistant｜><think>\n\n</think>\n\n"
    if examples:
        text = (
            "<｜User｜>Classify camera errors in pixels using the examples. "
            "Emit 1 for a fault and 0 for normal motion.<｜Assistant｜><think>\n\n</think>\n\n"
            + prompt
        )
    with tempfile.TemporaryDirectory(prefix="leonardo-deep-") as tmp:
        Path(tmp, "input.txt").write_text(text, encoding="utf-8")
        args = [
            str(root / BINARY),
            "--offline",
            "--verbosity",
            "4",
            "--no-escape",
            "--no-warmup",
            "-m",
            str(root / MODEL),
            "--file",
            "input.txt",
            "--no-display-prompt",
            "--no-conversation",
            "--color",
            "off",
            "--ctx-size",
            "2048",
            "--temp",
            "0",
            "--seed",
            "42",
            "--predict",
            "12",
            "--threads",
            "6",
            "--grammar",
            grammar,
            "--fit",
            "off",
            "--gpu-layers",
            "99" if metal else "0",
        ]
        if not metal:
            args += ["--device", "none"]
        start = time.monotonic()
        result = subprocess.run(
            args,
            cwd=tmp,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=timeout,
            check=False,
            env={
                "PATH": "/usr/bin:/bin",
                "HOME": tmp,
                "TMPDIR": tmp,
                "HF_HUB_OFFLINE": "1",
                "XDG_CACHE_HOME": tmp,
                "LC_ALL": "C",
            },
        )
        elapsed = time.monotonic() - start
    if result.returncode:
        raise RuntimeError(f"llama-completion exited {result.returncode}: {result.stderr[-400:]}")
    # b13404 appends this literal end marker to stdout when generation reaches EOS.
    answer = result.stdout.strip().removesuffix(" [end of text]").strip()
    if answer not in options:
        raise ValueError("Invalid or incomplete DeepSeek action: " + repr(answer[:64]))
    return {
        "response": answer,
        "seconds": elapsed,
        "peak_rss": resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
        "log_sha256": hashlib.sha256(result.stderr.encode()).hexdigest(),
        "metal_reported": any(
            "offloaded 29/29 layers to GPU" in line for line in result.stderr.splitlines()
        ),
    }
