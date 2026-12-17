# Offline visual review on Apple Silicon

[local_critic.py](../experiments/local_critic.py) builds a Pillow contact sheet from **three or four frames** or takes a single still. A local vision model reviews it against a short brief. Use this optional experiment to flag details worth inspecting. Read the evidence alongside the sheet and keep the existing timing, shadow and geometry checks. A successful exit means a structured response was received.

## Run a review

The prepared runtime on the test Mac lives outside the checkout. Run these commands from the Leonardo root. Use the existing Python 3.11+ environment with Pillow 10.3+.

```sh
R="$HOME/Documents/Codex/2026-12-17/und/outputs/Leonardo-models"
FRAMES="$HOME/Documents/Codex/2026-12-17/und/outputs/Solstice/final/frames"
.venv/bin/python experiments/local_critic.py "$FRAMES" --runtime "$R" \
  --brief 'A gold sunburst with a teal center over a pale engraved dial. Keep the tips in frame.' \
  --out "$R/my-review"
```

Set `FRAMES` to a new render's `frames` directory and replace the brief. Pick a fresh directory for `--out` or omit that option for JSON on stdout only. The single-image form accepts an ordinary file path.

```sh
.venv/bin/python experiments/local_critic.py evidence/07-solstice/frame_0049.png \
  --runtime "$R" --brief 'A centered gold and teal ornament casting a distinct shadow.'
```

- For a directory, use one sequence with unique trailing frame numbers. PNG, JPEG and WebP stills are supported. Hidden files, unnumbered images and subdirectories are ignored. Paths are sorted numerically. Gaps are allowed. Only sampled files are decoded.
- Four evenly spaced samples include both endpoints. For frames 1–96, A–D are 1, 33, 64 and 96 in row order. `--samples 3` gives 1, 49 and 96 from top to bottom. A directory with three frames uses all three. For fewer, supply one file.
- Each tile fits inside 512 × 512 pixels without cropping. Labels sit above the tiles. A single still fits inside 1024 × 1024 without labels. Transparency is composited over dark gray. Color profiles and source metadata are omitted.
- Use `--brief-file shot.txt` in place of `--brief` to keep the brief out of shell history. Supply up to 1,500 UTF-8 bytes. The local report includes the brief and sampled filenames.
- CPU inference uses six threads. `--metal` permits automatic offload when Metal is accessible. If the runner cannot create a Metal command queue, omit the flag. The pinned CLI uses a 4,096-token context, a 384-token generation limit, temperature zero and seed 42. Results can vary by backend.

The report includes the panel map, sheet SHA-256, runner and model names, requested device, elapsed inference time, and an advisory `critique`. Read `evidence` and `reason` before `fit` (`matches`, `partial`, `mismatch` or `uncertain`). Check `suggestion` and `uncertainty` against the actual pixels. `--out` keeps `sheet.png` and `critique.json` together. Invalid input, a missing runtime, a runner failure, a 240-second timeout or invalid model JSON gives an error on stderr and a nonzero exit.

## What the Solstice test established

On an M3 Pro with macOS 14.6.1, the existing x86_64 Python environment handled Pillow and launched the native arm64 runner as a separate process. The smoke tests used the existing [Solstice images](../evidence/07-solstice/README.md). Only the sampled pixels and the review prompt reached the model. The example briefs were written for this test.

**Use the critique as a suggestion for human review.** On frame 49 the model rated a dark-surface request `matches` while describing the background as light in its own uncertainty field. It also reported eight surrounding ornaments where the scene has twelve sectors. It can echo the brief or invent details. The sheet loses detail, can miss brief defects between samples and cannot prove motion, flicker-free playback, timing or shadow invariance. There is no calibrated score or automated acceptance decision.

The final four-panel review of frames 1, 33, 64 and 96 returned `partial` for a sunburst brief in 124.4 seconds. The identical sheet with a sailboat brief returned `mismatch` in 73.3 seconds. Frame 49 alone took 21.2 seconds. These three runs used automatic device selection with network access denied. Times are individual observations under varying load. The local records are under `$R/smoke`.

In earlier prompt trials, CPU mode completed a four-frame review and the three-frame path worked with automatic offload. On an identical sheet an unrelated sailboat brief received `partial` despite the missing subject, then `mismatch` after the judging instructions changed. One CPU run hit the 240-second timeout under load. Run one review at a time when memory is available, especially on a Mac sharing memory with a renderer.

An early run produced incomplete JSON. The final adapter uses [llama.cpp's schema constraints](https://github.com/ggml-org/llama.cpp/blob/master/grammars/README.md) to request a single sentence per text field. It rejects malformed or incomplete responses. This controls format only.

## Sources and local setup

The installed [llama.cpp b13404 Apple Silicon release](https://github.com/ggml-org/llama.cpp/releases/tag/b13404) uses the [MIT license](https://github.com/ggml-org/llama.cpp/blob/master/LICENSE). The archive includes LICENSE. The [official Qwen GGUF model card](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct-GGUF) and [base model](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct) specify Apache-2.0. The Q8_0 language weights and F16 vision projector together occupy 2,653,822,272 bytes. These third-party files stay outside Git.

The [multimodal guide](https://github.com/ggml-org/llama.cpp/blob/master/docs/multimodal.md) and Qwen's model card describe the local model and projector pairing. The [release API](https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/b13404), [language file](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct-GGUF/blob/main/Qwen3VL-2B-Instruct-Q8_0.gguf) and [projector file](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct-GGUF/blob/main/mmproj-Qwen3VL-2B-Instruct-F16.gguf) supply the SHA-256 values below.

**Fresh install only.** Skip this on the prepared Mac. Set `R` to the path of a new, trusted directory under an existing writable parent outside any checkout. The following subshell downloads only public release assets and verifies all three before extraction. A checksum mismatch aborts the subshell.

```sh
(
  set -eu
  mkdir "$R"
  cd "$R"
  archive=llama-b13404-bin-macos-arm64.tar.gz
  base=https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct-GGUF/resolve/52d6c8ffea26cc873ac5ad116f8631268d7eb503
  curl -q -fsSL --proto '=https' --max-filesize 17717527 \
    "https://github.com/ggml-org/llama.cpp/releases/download/b13404/$archive" -o "$archive"
  curl -q -fsSL --proto '=https' --max-filesize 1834427424 \
    "$base/Qwen3VL-2B-Instruct-Q8_0.gguf" -o Qwen3VL-2B-Instruct-Q8_0.gguf
  curl -q -fsSL --proto '=https' --max-filesize 819394848 \
    "$base/mmproj-Qwen3VL-2B-Instruct-F16.gguf" -o mmproj-Qwen3VL-2B-Instruct-F16.gguf
  cat > SHA256SUMS <<'EOF'
a1737683d5c1de28174965b10c622b41b15913a836877e4f0d8d1ae037d51687  llama-b13404-bin-macos-arm64.tar.gz
1e8db19207c8ce0733ddd78c2eff8a9e22c27c82f4443df94c25792ed8fe04f2  Qwen3VL-2B-Instruct-Q8_0.gguf
c3d5afbef5287953acd57b4043d2269456e5761a4eaccb3b71b062996970aea5  mmproj-Qwen3VL-2B-Instruct-F16.gguf
EOF
  LC_ALL=C shasum -a 256 -c SHA256SUMS
  LC_ALL=C tar -xzf "$archive" llama-b13404/llama-mtmd-cli llama-b13404/LICENSE 'llama-b13404/*.dylib'
)
```

The adapter checks the extracted runner's SHA-256 and both GGUF sizes at launch. Full weight and library integrity relies on the verified downloads and a trusted installation directory. To recheck those downloads locally, use `(cd "$R" && LC_ALL=C shasum -a 256 -c SHA256SUMS)`. The archive checksum covers the packaged libraries.

After setup the only model invocation is a local [offline CLI](https://github.com/ggml-org/llama.cpp/blob/master/tools/cli/README.md) subprocess. It gets an explicit model pair, a clean environment and a private temporary directory under `$R` for the prompt, sheet and working files. It receives no source paths, render reports or scene metadata in the prompt. The adapter has no downloader, external API, upload or server. Offline mode is an application setting. OS-level network restrictions can remain enabled.

## Host tests

```sh
.venv/bin/python -m pytest -q tests/test_local_critic.py
.venv/bin/ruff check experiments/local_critic.py tests/test_local_critic.py
```

The tests use synthetic Pillow images and a stubbed subprocess. They run without model assets or Blender.
