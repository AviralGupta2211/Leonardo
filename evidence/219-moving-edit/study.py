"""Give both scenes one direction after the other, and hold every film against one made from nothing.

    python evidence/219-moving-edit/study.py output/study                 both scenes, 960 x 410
    python evidence/219-moving-edit/study.py output/study --height 822     as large as the timed film

The films are lossless here, so that each picture can be compared as it was before coding for delivery. What was
made comes from the tools, what had to be made from the clean films alone. Then faults are planted, one by one, in the
way such tools go wrong. The judge must refuse every one of them and accept the film that is repaired from
the same inputs. Writes result.json and exits with 1 if anything is not as it should be.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager
from fractions import Fraction
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build
import layers
import media
import parts
import polish
import recut
import reuse
import scene
from judge import judge

JOBS = os.cpu_count() or 1
COVERED = "mechanism"


def directions(base: dict) -> list[tuple[str, dict, int, float]]:
    """Name, changes to the scene, frames that the cut moves, and dB on the strike. In the order they are given."""
    contact, middle = base["part"]["contact"], base["hand"]["middle"]
    other = {"at": middle, "teeth": base["part"]["teeth"] + 7, "spokes": base["part"]["spokes"] - 1}
    return [("first film", {}, 0, 0.0), ("cut +3", {}, 3, 0.0), ("contact +3", {"part__contact": contact + 3}, 0, 0.0),
            ("another wheel behind the hand", {"swap": other}, 0, 0.0),
            ("another wheel for the whole shot", {"part__teeth": other["teeth"]}, 0, 0.0),
            ("a colder lamp", {"lamp__warm": [base["lamp"]["warm"][0], base["lamp"]["warm"][1] - 0.6]}, 0, 0.0),
            ("a quieter strike", {}, 0, -4.0), ("undo", {}, 0, 0.0)]


def direct(folder: Path, by: int, gain: float) -> None:
    """The part of a direction that is in the cut and the mix."""
    path = folder / "plan.json"
    plan = json.loads(path.read_text("utf-8"))
    plan = recut.roll(plan, 1, by) if by else plan
    plan["sound"][2]["gain"] += gain
    recut.write(plan, path)


def clean(folder: Path, given: dict, size: tuple, by: int = 0, gain: float = 0.0, crf: int = 0) -> tuple[Path, Path]:
    """From nothing, with the plain drawing and the plain finishing of polish.py: no list, no parts, nothing kept."""
    build.build(folder / "shot", given, size, crf, JOBS)
    direct(folder / "shot", by, gain)
    polish.polish(folder / "shot/plan.json", folder / "shot", folder / "film", jobs=JOBS, wav=True)
    return folder / "film/film.mp4", folder / "film/sound.wav"


class Desk:
    """One folder in which one film after the other is made with all that was kept."""

    def __init__(self, folder: Path, size: tuple, crf: int = 0) -> None:
        self.folder, self.size, self.crf = folder, size, crf
        self.film = folder / "film/film.mp4", folder / "film/sound.wav"

    def make(self, given: dict, by: int = 0, gain: float = 0.0) -> dict:
        began = time.perf_counter()
        self.did = build.build_kept(self.folder / "shot", given, self.folder / "layers", self.size, self.crf, JOBS,
                                    refresh=True)
        direct(self.folder / "shot", by, gain)
        report = parts.make(self.folder / "shot/plan.json", self.folder / "shot", self.folder / "film", jobs=JOBS, wav=True)
        return {**report["reuse"], "seconds": round(time.perf_counter() - began, 2)}

    def holds(self, view: str = "close") -> list[str]:
        return [h for _, h in json.loads((self.folder / f"shot/{view}.json").read_text("utf-8"))["frames"]]

    def pictures(self, numbers: list[int]) -> list[np.ndarray]:
        """Pictures of the close take by their number in the film, before the finish and any coding."""
        first = build.TAKES["close"][0]
        take, _ = parts.open_take(self.folder / "shot/close.json", 24, reuse.Store(self.folder / "film/kept"))
        return list(take.read([n - first for n in numbers]))


def drawn(given: dict, t: int, size: tuple) -> dict[str, tuple[layers.Layer, np.ndarray]]:
    return {x.name: (x, x.draw(x.values())) for x in scene.layers(given, "close", t, size)}


def protected(before: dict, after: dict, size: tuple, old: dict[int, np.ndarray], new: dict[int, np.ndarray],
              moved: set[str]) -> dict:
    """Pictures around and behind the hand, before coding. What may not change: the hand, its shadow, every pixel
    that the hand covers, and every pixel outside the boxes of the layers in `moved`."""
    out = {"pictures": len(old), "pixels": 0, "changed": 0, "hand_or_its_shadow_changed": 0}
    for t in old:
        a, b = drawn(before, t, size), drawn(after, t, size)
        safe = np.ones(old[t].shape[:2], bool)
        for name in moved:
            left, top, right, bottom = b[name][0].box
            safe[top:bottom, left:right] = False
        if "hand" in a:
            safe |= a["hand"][1][..., 3] == 255
            out["hand_or_its_shadow_changed"] += sum(not np.array_equal(a[k][1], b[k][1]) for k in ("hand", "hand shadow"))
        out["pixels"] += int(safe.sum())
        out["changed"] += int((old[t] != new[t]).any(2)[safe].sum())
    return out


def edits(folder: Path, base: dict, size: tuple, only: set[str] | None = None) -> dict:
    """Every direction with all that was kept, and from nothing."""
    desk, frames, first = Desk(folder / "desk", size), scene.FRAMES, build.TAKES["close"][0]
    middle, half = base["hand"]["middle"], base["hand"]["half"]
    around = [t for t in range(middle - half, middle + half + 1) if t < frames]
    out, films, start = {}, {}, None
    for name, changes, by, gain in directions(base):
        if only and name not in only:
            continue
        given = scene.recipe(base, **changes)
        same = json.dumps([changes, by, gain])
        if same not in films:
            films[same] = clean(folder / f"clean-{len(films)}", given, size, by, gain)
        made = desk.make(given, by, gain)
        cue = given["part"]["contact"] * 2000
        verdict = judge(films[same], desk.film, frames, cue)
        hidden = [t for t, row in desk.did["close"].items() if row.get(COVERED) == "hidden"]
        entry = {"right": verdict["right"], "faults": verdict["faults"], "strike": verdict["strike"],
                 "pictures_made": made["pictures"]["made"], "pictures_coded": made["coded_again"],
                 "sounds_made": made["sound"]["made"], "covered": reuse.spans(hidden),
                 "layers_drawn": {k: sum(row.get(k) == "made" for view in desk.did.values() for row in view.values())
                                  for k in ("panel", "contact shadow", "reflection", "mechanism", "hand shadow", "hand")}}
        if start is None:
            start, whole, holds = films[same], dict(zip(around, desk.pictures(around), strict=True)), desk.holds()
        else:
            # What the edit really changes, from the two clean films alone.
            changed = judge(start, films[same], frames, cue)["different_pictures"]
            entry["pictures_that_differ_from_the_first_film"] = reuse.spans(changed)
            now = desk.holds()
            entry["changed_while_covered"] = reuse.spans([t for t in hidden if now[t - first] != holds[t - first]])
            if "swap" in changes or "part__teeth" in changes:
                moved = {"mechanism", "contact shadow", "reflection"}
                entry["protected"] = protected(base, given, size, whole,
                                               dict(zip(around, desk.pictures(around), strict=True)), moved)
                visible = [t for t in range(middle - half, middle + half) if t not in hidden]
                entry["last_visible_and_first_visible"] = [max(t for t in visible if t < middle),
                                                           min(t for t in visible if t > middle)]
                entry["changed_there"] = [now[t - first] != holds[t - first]
                                          for t in entry["last_visible_and_first_visible"]]
        out[name] = entry
        print(f"{folder.name}: {name}: right={entry['right']} made={entry['pictures_made']} {entry['faults']}", flush=True)
    return out


# ------------------------------------------------------------------------------------------------
# Faults
# ------------------------------------------------------------------------------------------------
@contextmanager
def swapped(where, name: str, value):
    old = getattr(where, name)
    setattr(where, name, value)
    try:
        yield
    finally:
        setattr(where, name, old)


def forgetful(*keys: str, layer: str = ""):
    """A store that leaves something out of the names, the mistake that makes a stale picture pass for a new one."""
    name = reuse.Store.name

    def short(self, kind, given):
        given = copy.deepcopy(given)
        if kind == "layer" and given["layer"] == layer:
            for key in keys:
                given["now"].pop(key, None)
        elif kind == "moment" and layer:
            # Both names come from the same numbers, so the mistake is in both. In one alone it would do nothing.
            for called, _, now in given["layers"]:
                if called == layer:
                    for key in keys:
                        now.pop(key, None)
        elif not layer:
            for key in keys:
                given.pop(key, None)
        return name(self, kind, given)
    return short


def trusting(self, name: str):
    """Reading from the store without a look at the seal."""
    self.used.add(name)
    try:
        _, head, body = (self.folder / name[:2] / name).read_bytes().split(b"\n", 2)
    except OSError:
        return None, {}, "new"
    told = json.loads(head)
    data = reuse.unpack(body, told["shape"]) if told.get("packed") else \
        np.frombuffer(body, told["dtype"]).reshape(told["shape"])
    return data, told["record"], "kept"


def plan_of(one: Desk) -> parts.Room:
    """What the tool would look for in a folder, without making anything."""
    path = one.folder / "shot/plan.json"
    plan, pieces, size, fps, crf = polish.settings(path, JOBS)
    room = parts.Room(plan, pieces, one.folder / "shot", one.folder / "film", size, fps, crf)
    room.open(JOBS)
    return room


def remux(source: tuple[Path, Path], target: Path, *options: str, silent: bool = False) -> tuple[Path, Path]:
    target.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(source[0]), *options, str(target / "film.mp4")], check=True)
    if silent:
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(source[1]), "-af", "volume=0", "-c:a", "pcm_s24le",
                        str(target / "sound.wav")], check=True)
    else:
        shutil.copy(source[1], target / "sound.wav")
    return target / "film.mp4", target / "sound.wav"


def faults(folder: Path, base: dict, size: tuple) -> dict:
    """Plant them, let the judge look, then make the film again from the same inputs without the fault."""
    frames, out = scene.FRAMES, {}
    middle, cue = base["hand"]["middle"], base["part"]["contact"] * 2000
    good = clean(folder / "good", base, size)
    swap = scene.recipe(base, swap={"at": middle, "teeth": base["part"]["teeth"] + 7})
    good_swap = clean(folder / "good-swap", swap, size)
    shutil_from = folder / "desk"
    Desk(shutil_from, size).make(base)

    def look(name: str, reference, film, repaired) -> None:
        bad = judge(reference, film, frames, cue)
        kept = {k: reuse.spans(bad[k]) for k in ("different_pictures",)}
        after = judge(reference, repaired(), frames, cue)
        out[name] = {"refused": not bad["right"], "refused_by": "judge", "faults": bad["faults"][:4], **kept, "right_after_repair": after["right"]}
        print(f"{folder.name}: {name}: refused={not bad['right']} repaired={after['right']}", flush=True)

    def desk(name: str) -> Desk:
        shutil.copytree(shutil_from, folder / name)
        return Desk(folder / name, size)

    def again(one: Desk, given: dict):
        def run():
            one.make(given)
            return one.film
        return run

    # The old camera stays although the film asks for another one.
    one = desk("stale-camera")
    plan = json.loads((one.folder / "shot/plan.json").read_text("utf-8"))
    plan["cameras"]["close"]["seed"] += 1
    with swapped(reuse.Store, "name", forgetful("camera")):
        recut.write(plan, one.folder / "shot/plan.json")
        parts.make(one.folder / "shot/plan.json", one.folder / "shot", one.folder / "film", jobs=JOBS, wav=True)
        recut.write({**plan, "cameras": {**plan["cameras"], "close": {**plan["cameras"]["close"], "seed": 1002}}},
                    one.folder / "shot/plan.json")
        parts.make(one.folder / "shot/plan.json", one.folder / "shot", one.folder / "film", jobs=JOBS, wav=True)
    # Under the short names the first seed won, and the film in the folder should have the second.
    look("stale camera", good, one.film, again(one, base))

    # The hand lets a little of the wheel through.
    one, hand = desk("leak"), scene.draw_hand

    def thin(now):
        data = hand(now).copy()
        data[..., 3] = data[..., 3] // 255 * 250 + data[..., 3] % 255
        return data
    with swapped(scene, "draw_hand", thin), swapped(build, "CODE", build.CODE + "leak"):
        one.make(base)
    look("leaking foreground", good, one.film, again(one, base))

    # The wheel is another one after the hand has passed, its shadow is still the old one.
    one = desk("stale-shadow")
    with swapped(reuse.Store, "name", forgetful("teeth", layer="contact shadow")):
        one.make(base)
        one.make(swap)
    look("stale shadow", good_swap, one.film, again(one, swap))

    # The strike comes one sample late, and one picture late.
    for name, late in (("cue one sample late", 1 / 48_000), ("cue one picture late", 1 / 24)):
        one = desk(name.replace(" ", "-"))
        plan = json.loads((one.folder / "shot/plan.json").read_text("utf-8"))
        plan["sound"][2]["at"] += late
        recut.write(plan, one.folder / "shot/plan.json")
        parts.make(one.folder / "shot/plan.json", one.folder / "shot", one.folder / "film", jobs=JOBS, wav=True)
        look(name, good, one.film, again(one, base))

    # A picture in the store is another one, under its old seal. Without the seal it would get into the film.
    one = desk("altered-picture")
    shutil.rmtree(one.folder / "film/parts")
    room = plan_of(one)
    name = room.plan_parts()[0].names[10]
    file = one.folder / "film/kept" / name[:2] / name
    seal, head, body = file.read_bytes().split(b"\n", 2)
    picture = reuse.unpack(body, json.loads(head)["shape"]).copy()
    picture[:16, :16] ^= 255
    bad = b"\n".join((seal, head, reuse.pack(picture)))
    file.write_bytes(bad)
    with swapped(reuse.Store, "get", trusting):
        parts.make(one.folder / "shot/plan.json", one.folder / "shot", one.folder / "film", jobs=JOBS, wav=True)
    file.write_bytes(bad)
    shutil.rmtree(one.folder / "film/parts")
    look("an altered picture in the store", good, one.film, again(one, base))

    # Bits flipped all over what is kept. Every one has to be noticed. What the next film needs is made again,
    # and the rest stays as it is until something asks for it.
    one = desk("damage")
    room = plan_of(one)
    planned = {p.key: p for p in room.plan_parts()}
    hurt = [*sorted((one.folder / "film/parts").glob("*.mp4"))[:2], *sorted((one.folder / "film/kept").glob("??/*"))[::9],
            *sorted((one.folder / "layers").glob("??/*"))[::9]]
    was = {file: file.read_bytes() for file in hurt}
    for file, raw in was.items():
        raw = bytearray(raw)
        raw[len(raw) // 2] ^= 4
        file.write_bytes(raw)
    noticed = sum(room.ready(planned[f.stem]) is None if f.suffix else
                  reuse.Store(f.parents[1]).get(f.name)[2] == "damaged" for f in hurt)
    one.make(base)
    out["damaged entries"] = {"refused": noticed == len(hurt), "refused_by": "seals", "damaged": len(hurt), "noticed": noticed,
                              "as_before_after_one_run": sum(f.is_file() and f.read_bytes() == raw for f, raw in was.items()),
                              "right_after_repair": judge(good, one.film, frames, cue)["right"]}

    # If nobody had looked at the seal of a part, the last check of the film stops it, and the old film stays.
    one = desk("damaged-part")
    files = sorted((one.folder / "film/parts").glob("*.mp4"))
    files[0].write_bytes(files[1].read_bytes())
    told = [json.loads(f.with_suffix(".json").read_text()) for f in files[:2]]
    before = one.film[0].read_bytes()
    with swapped(parts.Room, "ready", lambda self, part: next(
            (t["pictures"] for t in told if t["part"] == part.key), None) or json.loads(
            (self.folder / f"{part.key}.json").read_text())["pictures"]):
        try:
            parts.make(one.folder / "shot/plan.json", one.folder / "shot", one.folder / "film", jobs=JOBS, wav=True)
            stopped = ""
        except media.ToolError as error:
            stopped = str(error)
    out["a part in the place of another"] = {
        "refused": "differ from the selected parts" in stopped and one.film[0].read_bytes() == before,
        "refused_by": "the last check of the tool", "faults": [stopped],
        "right_after_repair": judge(good, again(one, base)(), frames, cue)["right"]}

    # Faults of the finished file. In most of them nothing is wrong with any picture or sample by itself.
    def by_ffmpeg(*options: str, silent: bool = False):
        def spoil(one: Desk) -> None:
            for source, target in zip(remux(one.film, one.folder / "spoiled", *options, silent=silent), one.film, strict=True):
                shutil.move(source, target)
        return spoil

    late, gap, slip = (by_ffmpeg("-c", "copy", "-bsf:a", f) for f in (
        "noise=drop=lt(pts\\,0),setts=ts=TS+2000", "setts=ts=TS+if(gte(N\\,16)\\,2000\\,0)",
        "setts=ts=TS+if(gte(N\\,16)\\,1\\,0)"))
    mute = by_ffmpeg("-c:v", "copy", "-af", "volume=0", silent=True)
    for name, spoil in {
            "pictures half a frame late": by_ffmpeg("-c", "copy", "-bsf:v", "setts=ts=TS+if(gte(N\\,70)\\,DURATION/2\\,0)"),
            "one picture two fifths late": by_ffmpeg("-c", "copy", "-bsf:v", "setts=pts=PTS+if(eq(N\\,48)\\,400\\,0)"),
            "no sound": by_ffmpeg("-map", "0:v", "-c", "copy"),
            "no pictures": by_ffmpeg("-map", "0:a", "-c", "copy"),
            "one picture missing": by_ffmpeg("-c", "copy", "-frames:v", str(frames - 1)),
            "sound that starts one picture late": late,
            "a gap of one picture in the sound": gap,
            "a gap of one sample in the sound": slip,
    }.items():
        one = desk(name.replace(" ", "-"))
        spoil(one)
        # The last check of the tool should not let such a file out either. The folder ends with the repaired film.
        try:
            parts.check(one.film[0], frames, size, Fraction(build.FPS), frames * 48_000 // build.FPS)
            stopped = False
        except media.ToolError:
            stopped = True
        look(name, good, one.film, again(one, base))
        out[name]["tool_refuses_too"] = stopped

    # The same fault in both films. The reference is then made from nothing again as well.
    for name, spoil in (("the same silent film twice", mute), ("the same late sound twice", gap)):
        one, other = desk(name.replace(" ", "-")), Desk(folder / f"reference {name}", size)
        shutil.copytree(good[0].parents[1], other.folder)
        spoil(one)
        spoil(other)
        both = judge(other.film, one.film, frames, cue)
        shutil.rmtree(other.folder)
        if spoil is mute:
            # Preserve the planted, externally changed WAV. The editor may not overwrite it.
            one.film[1].replace(one.folder / "muted.wav")
        one.make(base)
        after = judge(clean(other.folder, base, size), one.film, frames, cue)
        out[name] = {"refused": any(f.startswith("reference: ") for f in both["faults"]) and not both["right"],
                     "refused_by": "judge", "faults": both["faults"], "right_after_repair": after["right"]}
    return out


def wheel_reference(base: dict, size: tuple) -> tuple[list[int], dict[str, str]]:
    """Read opacity from a fresh hand. Let only the shadow and reflection change behind it."""
    middle, half = base["hand"]["middle"], base["hand"]["half"]
    wheels = {name: scene.recipe(base, **changes) for name, changes, _, _ in directions(base)
              if "swap" in changes or "part__teeth" in changes}
    covered, indirect = [], {name: [] for name in wheels}

    def without_wheel(given, t):
        return layers.stack(size, [(layer, layer.draw(layer.values())) for layer in scene.layers(given, "close", t, size)
                                   if layer.name != COVERED])

    def opaque(alpha, layer):
        x0, y0, x1, y1 = layer.box
        return (alpha[y0:y1, x0:x1] == 255).all()

    for t in range(middle - half, min(middle + half + 1, scene.FRAMES)):
        shot = {layer.name: layer for layer in scene.layers(base, "close", t, size)}
        hand = shot["hand"]
        alpha = hand.draw(hand.values())[..., 3]
        if not opaque(alpha, shot[COVERED]):
            continue
        covered.append(t)
        if opaque(alpha, shot["contact shadow"]) and opaque(alpha, shot["reflection"]):
            continue
        # A shadow or a reflection can extend beyond the covered mechanism.
        before = without_wheel(base, t)
        for name, given in wheels.items():
            if not np.array_equal(before, without_wheel(given, t)):
                indirect[name].append(t)
    return covered, {name: reuse.spans(times) for name, times in indirect.items()}


def edits_pass(rows: dict, base: dict, size: tuple) -> bool:
    """Film equality alone cannot prove that a requested change spared the foreground."""
    if set(rows) != {name for name, *_ in directions(base)} or not all(
            row.get("right") is True and row.get("faults") == [] for row in rows.values()):
        return False
    middle, half = base["hand"]["middle"], base["hand"]["half"]
    pictures = min(scene.FRAMES, middle + half + 1) - (middle - half)
    covered, indirect = wheel_reference(base, size)
    if (middle not in covered or covered != list(range(covered[0], covered[-1] + 1))
            or any(row.get("covered") != reuse.spans(covered) for row in rows.values())):
        return False
    visible = [covered[0] - 1, covered[-1] + 1]
    for name, expected in (("another wheel behind the hand", [False, True]),
                           ("another wheel for the whole shot", [True, True])):
        row = rows[name]
        protected = row.get("protected", {})
        if not (row.get("changed_while_covered") == indirect[name] and row.get("changed_there") == expected
                and row.get("last_visible_and_first_visible") == visible
                and protected.get("pictures") == pictures and protected.get("pixels", 0) > 0
                and protected.get("changed") == protected.get("hand_or_its_shadow_changed") == 0):
            return False
    return True


def faults_pass(rows: dict) -> bool:
    """The independent judge and the editor must both reject the eight broken deliveries."""
    delivery = {"pictures half a frame late", "one picture two fifths late", "no sound", "no pictures",
                "one picture missing", "sound that starts one picture late", "a gap of one picture in the sound",
                "a gap of one sample in the sound"}
    other = {"stale camera", "leaking foreground", "stale shadow", "cue one sample late", "cue one picture late",
             "an altered picture in the store", "damaged entries", "a part in the place of another",
             "the same silent film twice", "the same late sound twice"}
    hurt = rows.get("damaged entries", {})
    return (set(rows) == delivery | other
            and all(r.get("refused") is True and r.get("right_after_repair") is True for r in rows.values())
            and all(rows[name].get("tool_refuses_too") is True for name in delivery)
            and hurt.get("noticed") == hurt.get("damaged", 0) > 0)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument("out", type=Path)
    parser.add_argument("--height", type=int, default=410)
    parser.add_argument("--scene", choices=("first", "withheld"), help="only one of the two")
    parser.add_argument("--what", choices=("edits", "faults"), help="only one of the two")
    args = parser.parse_args()
    if args.out.exists():
        parser.error(f"{args.out} exists: choose a new folder")
    size = (round(args.height * 1920 / 822 / 2) * 2, args.height)
    result = {"size": size, "lossless": True}
    checks = []
    for name, base in (("first", scene.RECIPE), ("withheld", scene.WITHHELD)):
        if args.scene in (None, name):
            result[name] = {}
            if args.what in (None, "edits"):
                result[name]["edits"] = edits(args.out / name / "edits", base, size)
                checks.append(edits_pass(result[name]["edits"], base, size))
            if args.what in (None, "faults"):
                result[name]["faults"] = faults(args.out / name / "faults", base, size)
                checks.append(faults_pass(result[name]["faults"]))
    good = bool(checks) and all(checks)
    result["all_as_it_should_be"] = good
    (args.out / "result.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
