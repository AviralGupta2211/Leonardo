"""Build a local browser and shape-layer handoff from original IRIS artwork.

Only process self-authored background plates, pinned in the production.
No input script or arbitrary layout. Use an empty destination.
"""

import argparse
import io
import json
import stat
import subprocess
import tempfile
from base64 import b64encode
from hashlib import sha256
from pathlib import Path

from PIL import Image

from experiments.iris.delivery import _publish

from . import contract, iris
from .contract import check

HERE = Path(__file__).resolve().parent
TOKEN = "/*__LAYOUT__*/null"
HEADER = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000780000004381002")


def checked(base, change):
    """Execute the trusted template with an offline property recorder."""
    a = subprocess.run(
        ["node", HERE / "batch.cjs"],
        input=json.dumps(
            {"base": contract.validate(base), "change": change}, allow_nan=False
        ).encode(),
        capture_output=True,
        timeout=30,
        check=True,
    )
    check(not a.stderr, "unexpected diagnostic")
    data = json.loads(a.stdout)
    for k in ("target", "observed", "undo"):
        contract.validate(data[k])
    check(data["undo"] == base, "reset changed the source")
    peak = 0.0
    for x, y in zip(data["target"]["layers"], data["observed"]["layers"], strict=True):
        check(
            {k: v for k, v in x.items() if k != "keys"}
            == {k: v for k, v in y.items() if k != "keys"},
            "shape mismatch",
        )
        for u, v in zip(x["keys"], y["keys"], strict=True):
            check(
                u["frame"] == v["frame"]
                and u["position"] == v["position"]
                and u.get("points") == v.get("points"),
                "key mismatch",
            )
            peak = max(peak, abs(u["opacity"] - v["opacity"]))
    check(peak <= 2e-15, "opacity mismatch")
    return data, peak


def plate_data(root):
    root = Path(root)
    check(
        root.absolute() == root.resolve(strict=True) and root.is_dir(), "expected local directory"
    )
    for f in range(277, 361):
        path = root / f"{f:04}.png"
        info = path.lstat()
        check(
            stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 26 < info.st_size <= 24_000_000,
            "not a physical plate",
        )
        data = path.read_bytes()
        check(len(data) == info.st_size and data.startswith(HEADER), "require 1080p RGB16 PNG")
        yield data


def fingerprint(root):
    return sha256(b"".join(sha256(data).digest() for data in plate_data(root))).hexdigest()


def pictures(root, identity):
    if root is None:
        check(identity is None, "expected plates")
        return []
    check(identity and identity == fingerprint(root), "wrong plate identity")
    # Compare the second pass to its own pinned byte set before decoding.
    hashes = [sha256(s).digest() for s in plate_data(root)]
    check(sha256(b"".join(hashes)).hexdigest() == identity, "changed plates")
    result = []
    for data, digest in zip(plate_data(root), hashes, strict=True):
        check(sha256(data).digest() == digest, "changed plate")
        with Image.open(io.BytesIO(data), formats=["PNG"]) as im:
            check(im.mode == "RGB" and im.size == (1920, 1080), "background size")
            buffer = io.BytesIO()
            im.resize((1280, 720), Image.Resampling.LANCZOS).save(
                buffer, "JPEG", quality=91, subsampling=0
            )
        result.append("data:image/jpeg;base64," + b64encode(buffer.getvalue()).decode())
    return result


def js(value):
    return json.dumps(value, separators=(",", ":"), allow_nan=False).replace("<", r"\u003c")


def build_page(base, note, images, jsx):
    contract.validate(base)
    source = "\n".join(
        (HERE / file).read_text() for file in ("direction.js", "stage.js", "desk.js")
    )
    program = source + "\nopenDesk(" + ",".join(js(v) for v in (base, note, images, jsx)) + ");\n"
    check("</script" not in program.lower(), "unsafe script boundary")
    # Inline assets only. Browser code does not use any network APIs.
    fingerprint = b64encode(sha256(program.encode()).digest()).decode()
    page = (HERE / "desk.html").read_text()
    check(page.count("<!--SCRIPT-->") == page.count("SCRIPT_DIGEST") == 1, "unknown page")
    return page.replace("SCRIPT_DIGEST", fingerprint).replace(
        "<!--SCRIPT-->", "<script>" + program + "</script>"
    )


def jsx_text(template, plan):
    check(template.count(TOKEN) == 1, "unknown template")
    return template.replace(TOKEN, contract.literal(plan))


def write(target, change, root=None, identity=None):
    target = Path(target).absolute()
    check(
        target.parent.resolve(strict=True) == target.parent
        and not target.exists()
        and not target.is_symlink(),
        "use a new local output path",
    )
    if root is not None:
        check(not target.is_relative_to(Path(root).resolve()), "output inside production plates")
    base = iris.layout()
    data, peak = checked(base, change)
    images = pictures(root, identity)
    template = (HERE / "shapes.jsx").read_text()
    output = {
        "index.html": build_page(base, data["note"], images, template),
        "IRIS.jsx": jsx_text(template, data["target"]),
        "Motion.json": contract.literal(data["target"]) + "\n",
        "Direction.json": json.dumps(data["note"], indent=2) + "\n",
    }
    record = {
        "title_layers": len(base["layers"]),
        "recorded_samples": 84 * len(base["layers"]),
        "max_opacity_error": peak,
        "timeline": [1, 360],
        "visible_interval": [277, 360],
        "host": "offline property simulation",
        "reset": True,
        "backgrounds": len(images),
        "plate_identity": identity,
        "files": {n: sha256(s.encode()).hexdigest() for n, s in output.items()},
    }
    with tempfile.TemporaryDirectory(dir=target.parent) as work:
        folder = Path(work) / "title"
        folder.mkdir(mode=0o700)
        output["receipt.json"] = json.dumps(record, indent=2, allow_nan=False) + "\n"
        for name, value in output.items():
            with (folder / name).open("xb") as f:
                f.write(value.encode())
        _publish(folder, target)
    return record


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("destination", type=Path)
    p.add_argument("--plates", nargs=2, metavar=("OWNED_DIR", "PIN"))
    p.add_argument("--note", default="{}", type=contract.note)
    args = p.parse_args(argv)
    print(json.dumps(write(args.destination, args.note, *(args.plates or [])), allow_nan=False))


if __name__ == "__main__":
    main()
