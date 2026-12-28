"""Compare two trusted, packed, script-free takeoff owners without rendering.

Blender --background --factory-startup --disable-autoexec --python-exit-code 1 \
    -P experiments/liftoff/continuity.py -- BASE_SCENE BASE_SHA TAKE_SCENE TAKE_SHA NEW_JSON

Use absolute physical paths and independently supplied SHA256 pins. The CLI
writes a private diagnostic. Check its "pass" even if Blender exits normally.
Outside the edit and at both join times equality is exact. In the edit only
thorax motion, leg turns, inherited motion, departure focus and f-number,
and the shutter may differ. With the optional final argument --flag, verify
one specified backlight curve too. Keep optics fixed within half a frame of a join.
The movement floors and bridge limit are shot-specific diagnostic choices.
This measures sampled source continuity. It cannot certify all mesh/material
content, motion between probes, matching pixels, editorial or audio continuity.
"""

import hashlib
import json
import math
import os
import struct
import sys
from dataclasses import dataclass
from pathlib import Path
from time import monotonic

import numpy as np

FRAMES = range(1, 241)
BEGIN, END = 168, 204
CUTS = {
    1: "01   /   Shelter",
    49: "02   /   Camouflage",
    105: "03   /   Blue",
    169: "04   /   Departure",
}
ROOT = "Thorax   /   departure"
BODY = "Thorax • Velvet and tegulae"
BLADE = "Perch | Lanceolate blade"
RUNOFF = "Runoff   /   last water"
LEGS = ("Mid.L", "Mid.R", "Hind.L", "Hind.R")
JOINTS = tuple(f"{leg} • {part}" for leg in LEGS for part in ("Femur", "Tibia", "Tarsus"))
RIGID = (BODY, *JOINTS, *(f"{leg} • Coxa" for leg in LEGS))
# Blender stores the render shutter in single precision. Compare the stored
# value exactly, including where a newly keyed shutter extrapolates.
ORIGINAL = struct.unpack("f", struct.pack("f", 0.42))[0]
BRIDGE_RATE = 64
BRIDGE_LIMIT = 0.1  # mm/frame of added vertex velocity within half a frame of each join
BODY_MM = 0.5
LEG_DEG = 1.0
MIN_CENTRES = 3


def probes(frame, shutter):
    """Compare at common times, even when the two exposure widths differ."""
    if not 0 < shutter < 1:
        raise ValueError("Expected a positive sub-frame shutter")
    edges = {frame + sign * w / 2 for sign in (-1, 1) for w in (ORIGINAL, shutter)}
    times = {float(frame), *edges}
    # Give both bounding midpoints to the join so consecutive differences
    # span the whole collar. Elsewhere measure each midpoint just once.
    if frame > 1 and frame - 1 not in (BEGIN, END):
        times.add(frame - 0.5)
    if frame in (BEGIN, END):
        half = BRIDGE_RATE // 2
        times.update(frame + i / BRIDGE_RATE for i in range(-half, half + 1))
    elif BEGIN < frame < END:
        times.update(frame + i / 8 for i in range(-3, 4))
    return sorted(times), edges


@dataclass
class Sample:
    # Plain copies only. A second open invalidates all previous Blender IDs.
    fixed: dict
    moving: dict
    focus_mm: float
    f_number: float
    shutter: float


def _different(a, b):
    return sorted(k for k in a.keys() | b.keys() if k not in a or k not in b or a[k] != b[k])


def _angle(a, b):
    """Shortest local turn in degrees, ignoring quaternion sign and scale."""
    a, b = np.asarray(a), np.asarray(b)
    if not (np.isfinite([a, b]).all() and np.linalg.norm(a) and np.linalg.norm(b)):
        raise ValueError("Invalid joint quaternion")
    a, b = a / np.linalg.norm(a), b / np.linalg.norm(b)
    x, y = np.linalg.norm(a - b), np.linalg.norm(a + b)
    return math.degrees(4 * math.atan2(min(x, y), max(x, y)))


def _surface(delta, points):
    """Maximum displacement of a corresponding rigid vertex for affine deltas.

    Applied to successive differences of deltas this measures the *vector*
    step in the change, including reversals with unchanged magnitude.
    """
    worst = (0.0, None)
    for name, d in zip(RIGID, delta, strict=True):
        if d.any():
            offsets = points[name] @ d[:, :3].T + d[:, 3]
            mm = 1000 * math.sqrt(float(np.einsum("ij,ij->i", offsets, offsets).max()))
            if mm > worst[0]:
                worst = (mm, name)
    return worst


def _camera_errors(a, b, peaks):
    """The three world basis vectors include optical aim and roll."""
    for name in CUTS.values():
        u, v = a.fixed["world/" + name], b.fixed["world/" + name]
        mm = 1000 * math.dist(u[3::4], v[3::4])
        axis = max(math.dist(u[k::4], v[k::4]) for k in range(3))
        lens = abs(a.fixed["lens/" + name] - b.fixed["lens/" + name])
        if not all(map(math.isfinite, (mm, axis, lens))):
            raise ValueError(f"Nonfinite camera comparison on {name}")
        peaks["position_mm"] = max(peaks["position_mm"], mm)
        peaks["axis_distance"] = max(peaks["axis_distance"], axis)
        peaks["lens_mm"] = max(peaks["lens_mm"], lens)


SHAFT = "energy/Rift   /   leave the shadow"


def flagged_power(t):
    """Independent reference in watts. One-eighth-frame linear key spacing."""

    def knot(x):
        u = min(1.0, max(0.0, (x - 191) / 4)) if x <= 196 else min(1.0, max(0.0, (200 - x) / 4))
        return 8.7 * (1 - 0.88 * (3 * u * u - 2 * u**3))

    lower = math.floor(8 * t) / 8
    return knot(lower) + (8 * (t - lower)) * (knot(lower + 0.125) - knot(lower))


def _compare(t, a, b, points, previous, *, flag=False):
    """All comparisons are at identical source time, independent of active shot."""
    failures = _different(a.fixed, b.fixed)
    watts = 0.0
    if flag and 191 < t < 200:
        before, after = a.fixed.get(SHAFT), b.fixed.get(SHAFT)
        if (
            before is not None
            and after is not None
            and abs(before - 8.7) < 1e-5
            and abs(after - flagged_power(t)) < 0.00005
        ):
            watts = after - before
            if SHAFT in failures:
                failures.remove(SHAFT)
        elif SHAFT not in failures:
            failures.append(SHAFT)
    changed = _different(a.moving, b.moving)
    if a.shutter != ORIGINAL:
        failures.append("base shutter")
    df = b.focus_mm - a.focus_mm
    dn = b.f_number - a.f_number
    ds = b.shutter - a.shutter
    if not all(
        math.isfinite(v) and v > 0 for s in (a, b) for v in (s.focus_mm, s.f_number, s.shutter)
    ):
        raise ValueError(f"Invalid exposure at {t}")
    bridge = min(abs(t - BEGIN), abs(t - END)) <= 0.5
    if not BEGIN < t < END:
        failures.extend(changed)
    if bridge or not BEGIN < t < END:
        for key, value in (("focus", df), ("aperture", dn), ("shutter", ds)):
            if value:
                failures.append(key)
    delta = np.array([b.moving["world/" + n] for n in RIGID]) - np.array(
        [a.moving["world/" + n] for n in RIGID]
    )
    delta = delta.reshape(len(RIGID), 3, 4)
    if not np.isfinite(delta).all():
        raise ValueError(f"Nonfinite pose at {t}")
    travel, part = _surface(delta, points)
    row = {
        "time": t,
        "changed": bool(changed or df or dn or ds or watts or failures),
        "backlight_delta_w": watts,
        "pose_changed": bool(changed),
        "body_mm": float(np.linalg.norm(delta[0, :, 3])) * 1000,
        "vertex_mm": travel,
        "part": part,
        "focus_mm_delta": df,
        "f_number_delta": dn,
        "shutter_delta": ds,
        "failures": failures,
    }
    if bridge and previous is not None:
        t0, d0 = previous
        speed, name = _surface((delta - d0) / (t - t0), points)
        row.update(bridge_from=t0, bridge_mm_per_frame=speed, bridge_part=name)
        if speed > BRIDGE_LIMIT:
            failures.append("bridge velocity")
    return row, (t, delta)


def judge(pairs, points, settings_errors=(), *, flag=False):
    """Consume one frame at a time. Missing probes must never earn a pass."""
    rows, changed, edge_only, failed, body = [], [], [], [], []
    cameras = dict.fromkeys(("position_mm", "axis_distance", "lens_mm"), 0.0)
    fields = ("pose_changed", "focus_mm_delta", "f_number_delta", "shutter_delta")
    if flag:
        fields += ("backlight_delta_w",)
    affected = {key: [] for key in fields}
    leg_turns = dict.fromkeys(LEGS, 0.0)
    for frame, (base, take) in zip(FRAMES, pairs, strict=True):
        if frame not in take:
            raise ValueError(f"Missing centre at {frame}")
        width = take[frame].shutter
        times, edges = probes(frame, width)
        if set(times) != base.keys() or set(times) != take.keys():
            raise ValueError(f"Missing or unexpected samples at {frame}")
        samples, previous = [], None
        for t in times:
            _camera_errors(base[t], take[t], cameras)
            row, previous = _compare(t, base[t], take[t], points, previous, flag=flag)
            samples.append(row)
            if t == frame and BEGIN < frame < END:
                if row["body_mm"] >= BODY_MM:
                    body.append(frame)
                for name in JOINTS:
                    key = "rotation/" + name
                    turn = _angle(base[t].moving[key], take[t].moving[key])
                    leg = name.split(" ")[0]
                    leg_turns[leg] = max(leg_turns[leg], turn)
        exposure = [s for s in samples if s["time"] in edges or s["time"] == frame]
        if any(s["changed"] for s in exposure):
            changed.append(frame)
            if not any(s["changed"] and s["time"] == frame for s in exposure):
                edge_only.append(frame)
        for key in fields:
            if any(s[key] for s in exposure):
                affected[key].append(frame)
        if any(s["failures"] for s in samples):
            failed.append(frame)
        rows.append(
            {"frame": frame, "take_shutter": width, "edges": sorted(edges), "samples": samples}
        )

    samples = [s for r in rows for s in r["samples"]]
    exterior = [r for r in rows if not BEGIN <= r["frame"] <= END]
    outside = [s for r in exterior for s in r["samples"]]
    bridges = [s for s in samples if "bridge_mm_per_frame" in s]
    substantive = len(body) >= MIN_CENTRES and min(leg_turns.values()) >= LEG_DEG
    summary = {
        "samples": len(samples),
        "reuse_intervals": [[1, BEGIN - 1], [END + 1, 240]],
        "exterior": {
            "frames": len(exterior),
            "samples": len(outside),
            "equal": not settings_errors and not any(s["changed"] for s in outside),
            "peak_vertex_mm": max(s["vertex_mm"] for s in outside),
        },
        "camera_max_errors": cameras,
        "camera_cuts": CUTS,
        "edit_interval": [BEGIN, END],
        "base_shutter": ORIGINAL,
        "expected_flag": flag,
        "changed_centres_or_edges": changed,
        "edge_only_frames": edge_only,
        "changes_at_centres_or_edges": affected,
        "failed_frames": failed,
        "settings_errors": sorted(settings_errors),
        "peak_bridge": max(bridges, key=lambda s: s["bridge_mm_per_frame"]),
        "joins": {
            f: {
                "equal_at_join": not any(s["changed"] for s in samples if s["time"] == f),
                "peak_mm_per_frame": max(
                    s["bridge_mm_per_frame"] for s in bridges if abs(s["time"] - f) <= 0.5
                ),
            }
            for f in (BEGIN, END)
        },
        "bridge_limit_mm_per_frame": BRIDGE_LIMIT,
        "bridge_substeps": BRIDGE_RATE,
        "peak_body": max(samples, key=lambda s: s["body_mm"]),
        "peak_vertex": max(samples, key=lambda s: s["vertex_mm"]),
        "substantive": substantive,
        "body_centres": body,
        "min_body_mm": BODY_MM,
        "min_centres": MIN_CENTRES,
        "peak_local_turn_deg": leg_turns,
        "min_turn_per_leg_deg": LEG_DEG,
    }
    return {
        "pass": substantive and not failed and not settings_errors,
        "summary": summary,
        "frames": rows,
    }


def _matrix(m):
    return tuple(x for row in m for x in row)


def _properties(owner, exclude=()):
    """Copy public scalar and vector settings. Never follow RNA pointers."""
    result = {}
    for p in owner.bl_rna.properties:
        key = p.identifier
        if key in exclude or p.type in ("POINTER", "COLLECTION") or p.is_readonly:
            continue
        value = getattr(owner, key)
        if getattr(p, "is_array", False):
            value = tuple(value)
        result[key] = value
    return result


def _bindings(owner):
    """Inventory only the bound slot. Values come from evaluated IDs below."""
    anim = owner.animation_data
    if not anim:
        return ()
    if anim.drivers or anim.nla_tracks:
        raise ValueError(f"Unexpected drivers or NLA on {owner.name}")
    if not anim.action:
        return ()
    layers = anim.action.layers
    if len(layers) != 1 or len(layers[0].strips) != 1 or not anim.action_slot:
        raise ValueError(f"Expected one bound keyframe strip on {owner.name}")
    bag = layers[0].strips[0].channelbag(anim.action_slot)
    return tuple(sorted((c.data_path, c.array_index, c.mute) for c in bag.fcurves))


def _settings(scene):
    r = scene.render
    position = getattr(r, "motion_blur_position", None) or scene.cycles.motion_blur_position
    if (
        (scene.frame_start, scene.frame_end, r.fps, r.fps_base) != (1, 240, 24, 1)
        or scene.unit_settings.scale_length != 1
        or r.engine != "CYCLES"
        or r.frame_map_old != r.frame_map_new
        or not r.use_motion_blur
        or position != "CENTER"
        or getattr(scene.cycles, "rolling_shutter_type", "NONE") != "NONE"
    ):
        raise ValueError("Expected the original 24 fps clock and centred global shutter")
    if _bindings(scene) not in ((), (("render.motion_blur_shutter", 0, False),)):
        raise ValueError("Unexpected scene animation")
    markers = sorted((m.frame, m.camera.name) for m in scene.timeline_markers)
    if markers != list(CUTS.items()):
        raise ValueError("Unexpected camera cuts")
    settings = {"cuts": markers, "world": scene.world.name, "frame_step": scene.frame_step}
    for label, owner in (
        ("render", r),
        ("cycles", scene.cycles),
        ("image", r.image_settings),
        ("view", scene.view_settings),
        ("display", scene.display_settings),
    ):
        for key, value in _properties(owner, {"motion_blur_shutter"}).items():
            settings[f"{label}.{key}"] = value
    curve = getattr(r, "motion_blur_shutter_curve", None)
    if curve:
        settings["shutter curve"] = [
            [(tuple(p.location), p.handle_type) for p in c.points] for c in curve.curves
        ]
    for layer in scene.view_layers:
        settings["layer/" + layer.name] = _properties(layer), _properties(layer.cycles)
    for o in scene.objects:
        name = o.name
        if o.modifiers or o.constraints or o.type not in ("EMPTY", "MESH", "LIGHT", "CAMERA"):
            raise ValueError(f"Unexpected rig on {name}")
        shape = getattr(o.data, "shape_keys", None)
        settings["object/" + name] = (
            o.type,
            o.parent.name if o.parent else None,
            _matrix(o.matrix_parent_inverse),
            o.rotation_mode,
            o.data.name if o.data else None,
            _properties(o.cycles),
            _bindings(o),
            _bindings(o.data) if o.data else (),
            _bindings(shape) if shape else (),
        )
        if o.type == "CAMERA":
            dof = o.data.dof
            if dof.focus_object or not dof.use_dof or o.data.type != "PERSP":
                raise ValueError("Expected perspective cameras with numeric focus")
            settings["camera/" + name] = (
                _properties(o.data, {"lens"}),
                _properties(dof, {"focus_distance", "aperture_fstop"}),
            )
        elif o.type == "LIGHT":
            settings["light/" + name] = _properties(o.data, {"energy"})
        if name in RIGID and (o.type != "MESH" or shape or o.hide_render or not o.visible_camera):
            raise ValueError(f"Expected visible rigid mesh on {name}")
    if not {ROOT, BLADE, RUNOFF, *RIGID, *CUTS.values()}.issubset(scene.objects.keys()):
        raise ValueError("Missing named actors")
    return settings


def _coordinates(vertices):
    """Copy mesh-local positions in vertex order before Blender advances."""
    xyz = np.empty((len(vertices), 3), dtype=np.float32)
    vertices.foreach_get("co", xyz.ravel())
    if not len(vertices) or not np.isfinite(xyz).all():
        raise ValueError("Invalid evaluated vertices")
    return xyz


def _sample(scene, graph, points, subjects):
    """Read the complete local pose and world matrix of every shot object.

    Descendants may inherit the edited pose. Their own motion is still locked.
    Evaluate every camera, including inactive cameras used for shot handles.
    """
    fixed = {"active camera": scene.camera.name}
    moving = {}
    for raw in scene.objects:
        o = raw.evaluated_get(graph)
        name = o.name
        world = _matrix(o.matrix_world)[:12]
        if not o.is_evaluated or not all(map(math.isfinite, world)):
            raise ValueError(f"Missing or invalid evaluated pose on {name}")
        (moving if name in subjects else fixed)["world/" + name] = world
        fixed["state/" + name] = (
            tuple(o.scale),
            tuple(o.delta_scale),
            tuple(o.delta_location),
            tuple(o.delta_rotation_euler),
            tuple(o.delta_rotation_quaternion),
            o.hide_render,
            o.visible_camera,
            o.visible_diffuse,
            o.visible_glossy,
            o.visible_transmission,
            o.visible_shadow,
            o.visible_volume_scatter,
        )
        (moving if name == ROOT else fixed)["location/" + name] = tuple(o.location)
        rotation = o.rotation_quaternion if o.rotation_mode == "QUATERNION" else o.rotation_euler
        (moving if name == ROOT or name in JOINTS else fixed)["rotation/" + name] = tuple(rotation)
        if o.type == "CAMERA":
            lens = o.data
            fixed["lens/" + name] = lens.lens
            focus, aperture = 1000 * lens.dof.focus_distance, lens.dof.aperture_fstop
            if not lens.is_evaluated or not all(
                math.isfinite(v) and v > 0 for v in (focus, aperture, lens.lens)
            ):
                raise ValueError(f"Invalid evaluated optics on {name}")
            if name == CUTS[169]:
                departure = (focus, aperture)
            else:
                fixed["optics/" + name] = (focus, aperture)
        elif o.type == "LIGHT":
            fixed["energy/" + name] = o.data.energy
        shape = getattr(raw.data, "shape_keys", None)
        if shape:
            keys = shape.evaluated_get(graph).key_blocks
            fixed["weights/" + name] = tuple((k.name, k.value) for k in keys)
        if shape or name in RIGID or name.startswith("Perch | ") or name == RUNOFF:
            # A stationary origin alone would miss a changed water surface.
            xyz = _coordinates(o.data.vertices)
            fixed["vertices/" + name] = hashlib.sha256(xyz).digest()
            if name in RIGID:
                points.setdefault(name, xyz)
    return Sample(fixed, moving, *departure, scene.render.motion_blur_shutter)


def _frame(bpy, frame, points, subjects, width=None):
    scene = bpy.context.scene

    def at(t):
        whole = math.floor(t)
        scene.frame_set(whole, subframe=t - whole)
        # Allow one float32 spacing at the far end of this 240-frame clock.
        if not math.isclose(scene.frame_current_final, t, rel_tol=0, abs_tol=2**-16):
            raise ValueError(f"Unexpected evaluation time at {t}")
        return _sample(scene, bpy.context.evaluated_depsgraph_get(), points, subjects)

    centre = at(frame)
    times, _ = probes(frame, centre.shutter if width is None else width)
    return {t: centre if t == frame else at(t) for t in times}


def _open(bpy, path):
    if not bpy.app.background or bpy.context.preferences.filepaths.use_scripts_auto_execute:
        raise ValueError("Run background Blender with --disable-autoexec")
    result = bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
    if (
        result != {"FINISHED"}
        or not Path(bpy.data.filepath).samefile(path)
        or bpy.data.libraries
        or bpy.data.texts
        or len(bpy.data.scenes) != 1
        or any(
            i.source not in ("GENERATED", "VIEWER") and not i.packed_file for i in bpy.data.images
        )
    ):
        raise ValueError("Expected a standalone packed owner without scripts")
    scene = bpy.context.scene
    scene.frame_set(1)
    settings = _settings(scene)
    return settings, {ROOT, *(o.name for o in scene.objects[ROOT].children_recursive)}


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _verify(pins):
    for path, expected in pins:
        if not path.is_absolute() or path.resolve() != path or not path.is_file():
            raise ValueError("Expected an absolute physical file")
        if _digest(path) != expected:
            raise ValueError(f"SHA256 mismatch on {path.name}")


def main(args):
    flagged = len(args) == 6 and args[-1] == "--flag"
    original, base_sha, variant, take_sha, target = args[:-1] if flagged else args
    base, take, out = map(Path, (original, variant, target))
    if base.suffix != ".blend" or take.suffix != ".blend":
        raise ValueError("Expected two .blend owners")
    if (
        not out.is_absolute()
        or out.resolve() != out
        or out.suffix != ".json"
        or not out.parent.is_dir()
        or os.path.lexists(out)
    ):
        raise ValueError("Expected a fresh absolute .json path")
    started = monotonic()
    witness = Path(__file__).resolve()
    pins = [(base, base_sha), (take, take_sha), (witness, _digest(witness))]
    _verify(pins)

    import bpy

    # The original shutter is fixed by the shoot contract and checked on
    # every probe. Observe the take first, then stream the base at both widths.
    points = {}
    take_settings, subjects = _open(bpy, take)
    snapshots = {f: _frame(bpy, f, points, subjects) for f in FRAMES}
    meshes = sorted(
        k.removeprefix("vertices/") for k in snapshots[1][1].fixed if k.startswith("vertices/")
    )
    _verify(pins[:1])
    base_settings, subjects = _open(bpy, base)

    def pairs():
        for f in FRAMES:
            candidate = snapshots.pop(f)
            yield _frame(bpy, f, points, subjects, candidate[f].shutter), candidate

    report = judge(pairs(), points, _different(base_settings, take_settings), flag=flagged)
    _verify(pins)
    report["summary"].update(
        base_sha256=base_sha,
        take_sha256=take_sha,
        witness_sha256=pins[-1][1],
        blender=bpy.app.version_string,
        seconds=monotonic() - started,
        objects=len(bpy.context.scene.objects),
        local_vertex_checks=meshes,
        rigid_parts=RIGID,
        settings_compared=len(base_settings),
        rigid_vertices=sum(map(len, points.values())),
    )
    payload = json.dumps(report, allow_nan=False, separators=(",", ":"))
    with open(
        out, "x", encoding="utf-8", opener=lambda p, flags: os.open(p, flags, 0o600)
    ) as stream:
        stream.write(payload + "\n")
    print("CONTINUITY", report["pass"], len(report["frames"]), "frames", flush=True)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1 :])
