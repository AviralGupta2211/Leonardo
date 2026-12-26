"""Reconstruct the same full-size estimator with different OIDN and Metal stages."""

import math
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import TemporaryFile
from time import perf_counter

from . import continuation_verify, recon_iv_native, relay_run
from .alloy_run import pack
from .halo_run import digest, write
from .lathe_record import matches, read
from .lathe_schema import require
from .lumen_run import frames

PLANES = {"film": 4, "resolved": 1, "small": 1, "low": 0.25}


def check_stages(receipt):
    continuation_verify.check_costs(receipt)
    for i, entry in enumerate(receipt["writes"], 1):
        require(type(entry["filter_s"]) in (int, float), "Invalid separate filter cost")
        w = entry["worker"]
        matches(w, {"index": i})
        for k in ("quality", "variant"):
            require(type(w[k]) is int and w[k] == receipt[k], "Wrong reconstruction dispatch")
        times = [w[k] for k in ("reduce_s", "resolve_s")]
        require(
            all(
                type(x) in (int, float) and math.isfinite(x) and (x > 0 if w["variant"] else x == 0)
                for x in times
            )
            and sum(times) < w["reconstruction_span_s"],
            "Invalid reconstruction intervals",
        )


def setup(build: Path, finish, scene, name):
    root = build / scene
    code = read(build / "build.json")
    hashes = code["sha256"]
    generated = recon_iv_native.generated((build / "fusion.metal").read_bytes())
    require(
        code["schema"] == "reconstruction-build/1"
        and code["transfer"] == "shared"
        and code["profile"] == 2
        and all(
            (build / k).read_bytes() == v and digest(build / k) == hashes[k]
            for k, v in generated.items()
        )
        and hashes["alloy_accel.h"] == digest(recon_iv_native.HERE / "alloy_accel.h")
        and digest(root / "relay") == hashes["relay"],
        "Unexpected build",
    )
    data, inputs = relay_run.inputs(root, name, finish, build / "reconstruct.metal")
    identity = {
        "project": data["project"],
        "triangles": data["triangles"],
        "scene": scene,
        "name": name,
        "code": inputs,
        "build": digest(build / "build.json"),
    }
    continuation_verify.pinned(identity, code)
    return data, identity


@dataclass(frozen=True)
class Trial:
    tag: str
    quality: int
    variant: int
    scene: str = "hero"
    name: str = "original"
    selected: str = "1,48,96"
    samples: int = 4
    seed: int = 37
    height: int = 1080
    capture: bool = False

    def __post_init__(self):
        require(
            type(self.tag) is str
            and self.tag.isascii()
            and self.tag.replace("-", "").isalnum()
            and self.scene in ("hero", "fill")
            and self.name in ("original", "edit")
            and type(self.selected) is str
            and all(
                type(n) is int
                for n in (self.quality, self.variant, self.samples, self.seed, self.height)
            )
            and self.height in (360, 1080)
            and self.quality in (0, 4, 5, 6)
            and 0 <= self.variant <= 3
            and 1 <= self.samples <= 256
            and 0 <= self.seed < 2**31
            and type(self.capture) is bool,
            "Invalid reconstruction trial",
        )
        frames(self.selected)

    def _setup(self, parent, finish):
        data, ident = setup(parent / "build", finish, self.scene, self.name)
        return data, {
            "schema": "recon-iv/1",
            **asdict(self),
            **ident,
            "frames": frames(self.selected),
            "size": [self.height * 16 // 9, self.height],
            "mode": 2,
            "profile": 2,
        }

    def _raw(self, folder, index):
        result = {}
        for name, multiple in PLANES.items():
            path = folder / f"{name}-{index}.f32"
            if self.capture and (self.variant or name in ("film", "resolved")):
                require(
                    path.is_file()
                    and not path.is_symlink()
                    and path.stat().st_size
                    == (self.height * 16 // 9) * self.height * 12 * multiple,
                    "Wrong capture size",
                )
                result[name] = digest(path)
            else:
                require(not path.exists() and not path.is_symlink(), "Unexpected capture")
        return result

    def _program(self, parent):
        return parent / "build" / "reconstruct.metal"

    def run(self, parent, finish):
        start = perf_counter()
        data, spec = self._setup(parent, finish)
        build = parent / "build"
        root = build / self.scene
        folder = parent / self.tag
        folder.mkdir(mode=0o700)
        command = [
            (root / "relay").absolute(),
            self._program(parent).absolute(),
            str(self.quality),
            str(self.variant),
        ]
        if self.capture:
            command.append(folder.absolute())
        with TemporaryFile() as inp, TemporaryFile() as log:
            pack(
                inp,
                data,
                root / ("export" + self.name) / "tri.bin",
                *spec["size"],
                spec["frames"],
                self.samples,
                spec["mode"],
                self.seed,
            )
            relay_run.append_lut(inp, finish / "agx.png")
            setup_s = perf_counter() - start
            writes, worker = relay_run.render(
                command, inp, log, folder, tuple(spec["size"]), spec["frames"]
            )
        result = {
            **spec,
            "wall_s": perf_counter() - start,
            "worker": worker,
            "setup_s": setup_s,
            "writes": writes,
        }
        check_stages(result)
        require(self._setup(parent, finish) == (data, spec), "Changed input during reconstruction")
        for i, w in enumerate(writes, 1):
            w["raw"] = self._raw(folder, i)
        write(folder / "result.json", result)
        print(self.tag, len(writes), round(result["wall_s"], 4), flush=True)
        return result

    def receipt(self, parent, finish):
        folder = parent / self.tag
        r = read(folder / "result.json")
        _, spec = self._setup(parent, finish)
        matches(r, spec)
        check_stages(r)
        for i, (f, w) in enumerate(zip(spec["frames"], r["writes"], strict=True), 1):
            png = folder / f"frame_{f:04d}.png"
            require(
                type(w["frame"]) is int
                and w["frame"] == f
                and not png.is_symlink()
                and digest(png) == w["sha256"]
                and w["raw"] == self._raw(folder, i),
                "Changed reconstruction evidence",
            )
        return r
