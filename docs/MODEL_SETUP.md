# Offline model setup for Leonardo II

Use an Apple silicon Mac with macOS 14 or later, Metal and a native arm64 `python3` with `venv` and pip. Run this once **from the checkout root** while online. It uses public downloads and creates a fresh `~/Leonardo-models` outside Git. Stop on any error or checksum mismatch.

```sh
sh <<'SETUP'
set -eu
export LC_ALL=C
umask 077
lock="$PWD/docs/model-kimi-arm64.lock"
root="$HOME/Leonardo-models"
mkdir "$root"
mkdir -p "$root/DeepSeek" "$root/Kimi/model" "$root/Kimi/metadata"
fetch() {
    curl -q -fL --proto '=https' --retry 3 -o "$2" "$1"
}

# Kimi-VL-A3B-Thinking 4-bit and Moonshot's original vocabulary
cd "$root/Kimi"
mlx=https://huggingface.co/mlx-community/Kimi-VL-A3B-Thinking-4bit/resolve/c4f541be1b20f835366dab8304f37ef6a8a65e7b
moonshot=https://huggingface.co/moonshotai/Kimi-VL-A3B-Thinking/resolve/7d99e220af610d8624fcba22b2c076c7ed528f14
for file in model-00001-of-00002.safetensors model-00002-of-00002.safetensors tokenizer.json
do
    fetch "$mlx/$file" "model/$file"
done
fetch "$moonshot/tiktoken.model" metadata/tiktoken.model
shasum -a 256 -c <<'SHA'
9fa24384962d98e76557bbb00193e2ac40aa6456f617cbd79730eb63787c40a4  model/model-00001-of-00002.safetensors
63ce34dfdd6f4ca593e196cfffe6336c304984d7c870112c9df86b6f3b719433  model/model-00002-of-00002.safetensors
c34fa50073df60c8365acdc1de380bba0cbfc4b7e18b9541e11158a4c2de124c  model/tokenizer.json
b6c497a7469b33ced9c38afb1ad6e47f03f5e5dc05f15930799210ec050c5103  metadata/tiktoken.model
SHA

# Bootstrap CPython 3.11.14 and install only hash-pinned wheels
python3 -I -m venv bootstrap
bootstrap/bin/python -I -m pip --isolated --disable-pip-version-check install \
    --only-binary=:all: --require-hashes -r /dev/stdin <<'UV'
uv==0.9.26 --hash=sha256:1b012e6c4dfe767f818cbb6f47d02c207c9b0c82fee69a5de6d26ffb26a3ef3c
UV
bootstrap/bin/uv python install 3.11.14 --no-bin --install-dir "$PWD/python"
python/cpython-3.11.14-macos-aarch64-none/bin/python3.11 -I -m venv .venv
.venv/bin/python -I -m pip --isolated --disable-pip-version-check install \
    --only-binary=:all: --require-hashes -r "$lock"
.venv/bin/python -I -m pip --isolated --disable-pip-version-check check

# DeepSeek-R1-Distill-Qwen-7B and the full llama.cpp release
cd "$root/DeepSeek"
archive=llama-b13404-bin-macos-arm64.tar.gz
fetch "https://github.com/ggml-org/llama.cpp/releases/download/b13404/$archive" "$archive"
fetch https://huggingface.co/bartowski/DeepSeek-R1-Distill-Qwen-7B-GGUF/resolve/361004151d4f4f6b446dc5e6d46fbf4422a80d5f/DeepSeek-R1-Distill-Qwen-7B-Q4_K_M.gguf DeepSeek-R1-Distill-Qwen-7B-Q4_K_M.gguf
shasum -a 256 -c <<'SHA'
a1737683d5c1de28174965b10c622b41b15913a836877e4f0d8d1ae037d51687  llama-b13404-bin-macos-arm64.tar.gz
731ece8d06dc7eda6f6572997feb9ee1258db0784827e642909d9b565641937b  DeepSeek-R1-Distill-Qwen-7B-Q4_K_M.gguf
SHA
tar -xzf "$archive"
shasum -a 256 -c <<'SHA'
929f0038292c156ef823e9d8df2e5d43e46d018b819cb0ae4c0bfe411e5f201c  llama-b13404/llama-completion
SHA
test -x llama-b13404/llama-completion
SETUP
```

Keep the extracted libraries beside `llama-completion` and both runtime directories under the same writable parent for `active-model.lock`. The controller hashes all four Kimi files on every call, then feeds JSON over stdin to the checkout's worker. No `MODEL.sha256` or upstream Python code is required.

Disable network access and follow [MODEL_TRIALS.md](MODEL_TRIALS.md). Pass `"$HOME/Leonardo-models/Kimi"` or `"$HOME/Leonardo-models/DeepSeek"` as the corresponding runtime directory.
