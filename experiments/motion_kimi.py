"""Single-image forward pass for the pinned MLX Kimi-VL export, under motion_trial's lock."""

import base64
import json
import math
import resource
import sys
import time
from functools import lru_cache
from pathlib import Path

START = time.perf_counter()


def local_only(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto", "socket.bind"}:
        raise PermissionError("Offline inference")


GIB = 1 << 30
W = {}
LM = "language_model.model."
PARAMS = (".weight", ".scales", ".biases")


def linear(x, name):
    w = W[name + ".weight"]
    if w.dtype == mx.uint32:
        y = mx.quantized_matmul(x, w, W[name + ".scales"], W[name + ".biases"])
    else:
        y = x @ w.T
    if name + ".bias" in W:
        y = y + W[name + ".bias"]
    return y


def norm(x, name, eps=1e-5):
    return mx.fast.layer_norm(x, W[name + ".weight"], W[name + ".bias"], eps)


def bicubic_axis(n):
    # PyTorch bicubic convention, half-pixel centers and replicated edges.
    pos = (np.arange(n) + 0.5) * 64 / n - 0.5
    ix = np.floor(pos).astype(int)[:, None] + np.arange(-1, 3)
    d = np.abs(pos[:, None] - ix)
    kernel = np.where(d <= 1, 1.25 * d**3 - 2.25 * d**2 + 1, -0.75 * d**3 + 3.75 * d**2 - 6 * d + 3)
    table = np.zeros((n, 64), np.float32)
    np.add.at(table, (np.arange(n)[:, None], ix.clip(0, 63)), kernel)
    return mx.array(table)


def pixels(path):
    with Image.open(path, formats=["PNG"]) as image:
        if image.width * image.height > 16_777_216 or image.is_animated:
            raise ValueError("Use a single PNG of at most 16 megapixels")
        image = image.convert("RGB")
        # Fit contact sheets without cropping. Full 2x2 merge groups only.
        scale = min(
            1.0, 1344 / max(image.size), math.sqrt(280 * 420 / (image.width * image.height))
        )
        w, h = [max(1, round(n * scale)) for n in image.size]
        if image.size != (w, h):
            image = image.resize((w, h), Image.Resampling.BICUBIC)
        canvas = Image.new("RGB", (28 * math.ceil(w / 28), 28 * math.ceil(h / 28)), "black")
        canvas.paste(image, (0, 0))
        data = np.asarray(canvas, np.float32) / 127.5 - 1.0
        return mx.array(data[None], dtype=mx.float16), canvas.height // 14, canvas.width // 14


@lru_cache(maxsize=2)
def vision(path):
    data, h, w = pixels(path)
    p = "vision_tower.patch_embed."
    x = mx.conv2d(data, W[p + "proj.weight"], stride=14).reshape(h * w, 1152) + W[p + "proj.bias"]
    pos = W[p + "pos_emb.weight"].astype(mx.float32)
    pos = (bicubic_axis(h) @ pos.reshape(64, -1)).reshape(h, 64, 1152)
    pos = bicubic_axis(w) @ pos
    x = x + pos.reshape(h * w, 1152).astype(x.dtype)
    ygrid, xgrid = np.indices((h, w))
    grid = np.stack([xgrid, ygrid], -1).reshape(h * w, 1, 2)
    theta = grid * (10000.0 ** (-np.arange(18) / 18.0))[None, :, None]
    theta = theta.reshape(h * w, 1, 36)
    c, s = mx.array(np.cos(theta), mx.float32), mx.array(np.sin(theta), mx.float32)

    def rotate(a):
        u, v = a[..., ::2].astype(mx.float32), a[..., 1::2].astype(mx.float32)
        return mx.stack([u * c - v * s, u * s + v * c], -1).reshape(a.shape).astype(a.dtype)

    def heads(a):
        return a.transpose(1, 0, 2)[None]

    for layer in range(27):
        p = f"vision_tower.blocks.{layer}."
        a = linear(norm(x, p + "norm0"), p + "attn.wqkv").reshape(h * w, 3, 16, 72)
        q, k, v = heads(rotate(a[:, 0])), heads(rotate(a[:, 1])), heads(a[:, 2])
        att = mx.fast.scaled_dot_product_attention(q, k, v, scale=72**-0.5)
        x = x + linear(att[0].transpose(1, 0, 2).reshape(h * w, 1152), p + "attn.wo")
        x = x + linear(nn.gelu_approx(linear(norm(x, p + "norm1"), p + "mlp.fc0")), p + "mlp.fc1")
        if layer % 4 == 3:
            mx.eval(x)
    x = norm(x, "vision_tower.final_layernorm")
    p = "multi_modal_projector."
    x = norm(x, p + "pre_norm", 1e-5).reshape(h // 2, 2, w // 2, 2, 1152)
    x = x.transpose(0, 2, 1, 3, 4).reshape(-1, 4608)
    return linear(nn.gelu(linear(x, p + "linear_1")), p + "linear_2")


def embed(ids):
    ix = mx.array(ids)
    return mx.dequantize(*(W[LM + "embed_tokens" + k][ix] for k in PARAMS))


def rms(x, name, eps=1e-5):
    return mx.fast.rms_norm(x, W[name + ".weight"], eps)


def dense(x, p):
    return linear(nn.silu(linear(x, p + "gate_proj")) * linear(x, p + "up_proj"), p + "down_proj")


def experts(x, p):
    # Cast both inputs before the dot product so routing never uses fp16 logits.
    router = x.astype(mx.float32) @ W[p + "gate.weight"].astype(mx.float32).T
    scores = mx.sigmoid(router)
    corrected = scores + W[p + "gate.e_score_correction_bias"]
    ids = mx.argpartition(-corrected, kth=5, axis=-1)[:, :6]
    weights = mx.take_along_axis(scores, ids, axis=1)
    weights = weights / (mx.sum(weights, axis=1, keepdims=True) + 1e-20)
    weights = weights * 2.446
    # Group adjacent rows by expert for prompt processing.
    rhs = ids.reshape(-1)
    rows = mx.arange(rhs.size, dtype=mx.uint32)
    grouped = x.shape[0] >= 12
    if grouped:
        rows = mx.argsort(rhs)
        rhs = rhs[rows]

    def select(a, name, lhs=None):
        args = [W[p + "switch_mlp." + name + k] for k in PARAMS]
        return mx.gather_qmm(a, *args, lhs_indices=lhs, rhs_indices=rhs, sorted_indices=grouped)

    inp = x[:, None, :]
    lhs = rows // 6
    gate = mx.clip(nn.silu(select(inp, "gate_proj", lhs)), -100, 100)
    y = select(gate * select(inp, "up_proj", lhs), "down_proj")
    if grouped:
        y = y[mx.argsort(rows)]
    mix = mx.sum(y.reshape(-1, 6, 2048) * weights[:, :, None], axis=1)
    return mix.astype(x.dtype) + dense(x, p + "shared_experts.")


def block(x, lengths, i):
    n = x.shape[0]

    def rotate(a, start):
        return mx.fast.rope(a, 64, traditional=True, base=800000.0, scale=1.0, offset=start)

    if lengths:
        if sum(lengths) != n or min(lengths) <= 0:
            raise ValueError("Invalid group shape")
        # Each branch sees only its own history and the common image.
        cuts = np.cumsum(lengths).tolist()

    def rope(a):
        if not lengths:
            return rotate(a, 0)
        parts = mx.split(a, cuts[:-1], axis=2)
        return mx.concatenate(
            [rotate(p, 0 if j == 0 else lengths[0]) for j, p in enumerate(parts)], axis=2
        )

    def attend(q, k, v):
        return mx.fast.scaled_dot_product_attention(q, k, v, scale=192**-0.5, mask=mask)

    mask = "causal" if n > 1 else None
    layer = LM + f"layers.{i}."
    p = layer + "self_attn."
    a = rms(x, layer + "input_layernorm")
    q = linear(a, p + "q_proj").reshape(n, 16, 192).transpose(1, 0, 2)[None]
    q = mx.concatenate([q[..., :128], rope(q[..., 128:])], axis=-1)
    compressed = linear(a, p + "kv_a_proj_with_mqa")
    latent = rms(compressed[:, :512], p + "kv_a_layernorm", 1e-6)
    kv = linear(latent, p + "kv_b_proj").reshape(n, 16, 256).transpose(1, 0, 2)[None]
    pos = rope(compressed[None, None, :, 512:])
    k = mx.concatenate([kv[..., :128], mx.broadcast_to(pos, (1, 16, n, 64))], -1)
    v = kv[..., 128:]
    if lengths:
        qs, ks, vs = (mx.split(t, cuts[:-1], axis=2) for t in (q, k, v))
        outs = [attend(qs[0], ks[0], vs[0])]
        for j in range(1, len(lengths)):
            outs.append(
                attend(
                    qs[j],
                    mx.concatenate([ks[0], ks[j]], axis=2),
                    mx.concatenate([vs[0], vs[j]], axis=2),
                )
            )
        out = mx.concatenate(outs, axis=2)
    else:
        out = attend(q, k, v)
    x = x + linear(out[0].transpose(1, 0, 2).reshape(n, -1), p + "o_proj")
    z = rms(x, layer + "post_attention_layernorm")
    x = x + (experts if i else dense)(z, layer + "mlp.")
    return x


def tokenizer():
    # Parse static data only. The original tokenizer and MLX JSON share all mergeable ranks.
    with open("metadata/tiktoken.model", "rb") as f:
        ranks = {base64.b64decode(b): int(i) for b, i in (line.split() for line in f)}
    data = json.loads(Path("model/tokenizer.json").read_bytes())
    pattern = data["pre_tokenizer"]["pretokenizers"][0]["pattern"]["Regex"]
    return tiktoken.Encoding(
        "kimi-local", pat_str=pattern, mergeable_ranks=ranks, special_tokens={}
    )


def prompt_tokens(tokenizer, prompt, choices):
    encode = tokenizer.encode_ordinary
    # Original Kimi chat_template with Moonshot's special IDs, split at the image embedding.
    pre = [163594] + encode("system") + [163601] + encode("You are a helpful assistant")
    pre += [163586, 163587] + encode("user") + [163601, 163602] + encode("image") + [163603]
    if choices:
        prompt += (
            "\nReply with just one label from " + json.dumps(choices, ensure_ascii=False) + "."
        )
    else:
        prompt += "\nGive only the short final answer, without explanation."
    post = [163604] + encode(prompt) + [163586, 163588] + encode("assistant") + [163601]
    post += encode("◁think▷\n\n◁/think▷\n\n")
    return pre, post


def finite_argmax(candidates):
    if not mx.all(mx.isfinite(candidates)).item():
        raise FloatingPointError("Nonfinite Kimi logits. Refusing to select an answer.")
    return mx.argmax(candidates).item()


def grouped(rows, tokenizer):
    """One image, independent single-token decisions, shared vision and projections."""
    if not 1 <= len(rows) <= 5 or len({r["image"] for r in rows}) != 1:
        raise ValueError("Expected up to five questions for one image")
    prefixes = []
    suffixes = []
    options = []
    for row in rows:
        pre, post = prompt_tokens(tokenizer, row["prompt"], row["options"])
        prefixes.append(pre)
        suffixes.append(post)
        ids = [tokenizer.encode_ordinary(name) for name in row["options"]]
        if not all(len(seq) == 1 for seq in ids):
            raise ValueError("Grouped inference requires single-token labels")
        options.append([seq[0] for seq in ids])
    if any(p != prefixes[0] for p in prefixes):
        raise ValueError("Unmatched prefix")
    visual = vision(rows[0]["image"])
    mx.eval(visual)
    prefix = mx.concatenate([embed(prefixes[0]), visual], axis=0)
    inputs = mx.concatenate([prefix, *[embed(ids) for ids in suffixes]], axis=0)
    if len(inputs) > 800:
        raise ValueError("Batch too large")
    lengths = [len(prefix), *[len(ids) for ids in suffixes]]
    mx.eval(inputs)
    return inputs, lengths, options


def release(*prefixes):
    for key in list(W):
        if key.startswith(prefixes):
            del W[key]


def panel(groups, tokenizer):
    """Stream one layer across every group before releasing its parameters."""
    activations, shapes, choices = [], [], []
    for rows in groups:
        x, lengths, ids = grouped(rows, tokenizer)
        activations.append(x)
        shapes.append(lengths)
        choices.extend(ids)
    vision.cache_clear()
    release("vision_tower.", "multi_modal_projector.", LM + "embed_tokens.")
    print(
        json.dumps(
            {
                "input_s": time.perf_counter() - START,
                "groups": len(groups),
                "tokens": sum(map(len, activations)),
            }
        ),
        file=sys.stderr,
        flush=True,
    )
    for i in range(27):
        for j, lengths in enumerate(shapes):
            activations[j] = block(activations[j], lengths if len(lengths) > 2 else None, i)
            mx.eval(activations[j])
        release(LM + f"layers.{i}.")
    selected = [
        xs[mx.array([int(t) - 1 for t in np.cumsum(lengths)[1:]])]
        for xs, lengths in zip(activations, shapes, strict=True)
    ]
    logits = linear(rms(mx.concatenate(selected, axis=0), LM + "norm"), "language_model.lm_head")
    mx.eval(logits)
    output = []
    rows = [row for group in groups for row in group]
    for row, ids, values in zip(rows, choices, logits, strict=True):
        pos = finite_argmax(values[mx.array(ids)])
        output.append({"id": row["id"], "response": row["options"][pos]})
    return output


def load():
    for f in ["model-00001-of-00002.safetensors", "model-00002-of-00002.safetensors"]:
        W.update(mx.load("model/" + f))
    if len(W) != 1280:
        raise RuntimeError("Unexpected tensor count")
    return tokenizer()


def main():
    global mx, nn, np, Image, tiktoken
    if not Path("../active-model.lock").is_dir():
        raise RuntimeError("Use motion_trial to dispatch a single model")
    sys.addaudithook(local_only)
    import mlx.core as mx
    import numpy as np
    import tiktoken
    from mlx import nn
    from PIL import Image

    mx.set_memory_limit(12 * GIB)
    mx.set_cache_limit(192 << 20)
    mx.set_default_device(mx.gpu)
    rows = json.load(sys.stdin)
    tokenizer_obj = load()
    print(
        json.dumps(
            {
                "load_s": round(time.perf_counter() - START, 3),
                "device": mx.metal.device_info().get("device_name", "Apple Metal"),
            }
        ),
        file=sys.stderr,
        flush=True,
    )
    from itertools import groupby

    groups = [list(g) for _, g in groupby(rows, key=lambda r: r["image"])]
    if not 1 <= len(groups) <= 24:
        raise ValueError("Expected 1 to 24 groups")
    output = panel(groups, tokenizer_obj)
    mx.synchronize()
    print(
        json.dumps(
            {
                "device_type": "gpu" if mx.default_device().type == mx.gpu else "cpu",
                "worker_s": round(time.perf_counter() - START, 3),
                "mlx_peak_GiB": round(mx.get_peak_memory() / GIB, 3),
                "rss_peak_GiB": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / GIB, 3),
            }
        ),
        file=sys.stderr,
        flush=True,
    )
    json.dump(output, sys.stdout, ensure_ascii=False)


if __name__ == "__main__":
    main()
