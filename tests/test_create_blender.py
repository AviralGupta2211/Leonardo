"""Real Blender checks. Set LEONARDO_BPY_PYTHON to a Python 3.11 that has bpy 4.5."""

import json
import os

import pytest

from leonardo.create.loop import Job, run_take

pytestmark = pytest.mark.skipif(
    not os.environ.get("LEONARDO_BPY_PYTHON"), reason="needs LEONARDO_BPY_PYTHON"
)

SCENE = """
def build(kit):
    red = kit.material("Red", "red")
    wood = kit.material("Wood", "tan", pattern="wood")
    kit.ground(kit.material("Floor paint", "gray"), name="Floor")
    table = kit.group("Table")
    kit.box("Top", (2, 1.2, 0.1), wood, at=(0, 0, 0.75), bevel=0.01, parent=table)
    for i, (x, y) in enumerate(((-0.9, -0.5), (0.9, -0.5), (-0.9, 0.5), (0.9, 0.5))):
        kit.box(f"Leg {i + 1}", (0.08, 0.08, 0.72), wood, at=(x, y, 0.36), parent=table)
    ball = kit.sphere("Ball", 0.15, red, at=(0, 0, 1.6))
    kit.rigid(ball, "falls", "SPHERE", bounce=0.6)
    kit.rigid(kit.scene.objects["Top"], "fixed", "BOX", bounce=0.6)
    lamp = kit.light("Lamp", (1, -2, 3), (0, 0, 0.8), 1, 60)
    kit.value(lamp.data, "energy", 0, 60)
    kit.value(lamp.data, "energy", 1, 160)
    kit.studio_lights((0, 0, 0.8), 1.4)
    kit.world()
    kit.camera([(0, (2.2, -3.6, 1.7), (0, 0, 0.8)), (1, (1.6, -3.4, 1.6), (0, 0, 0.8))], lens=40)
    # EDIT
"""
CHECKS = {
    "seen": {"check": "visible", "object": "Ball", "when": "always"},
    "red": {"check": "color", "object": "Ball", "name": "red"},
    "legs": {"check": "exists", "object": "Leg *", "count": 4},
    "falls": {"check": "moves", "object": "Ball", "min_sizes": 1, "direction": "down"},
    "table": {"check": "still", "object": "Table"},
    "lands": {"check": "touches", "a": "Ball", "b": "Table", "when": "some"},
    "starts apart": {"check": "apart", "a": "Ball", "b": "Table", "when": "start"},
    "above": {"check": "relation", "a": "Ball", "b": "Table", "is": "above", "when": "always"},
    "whole": {"check": "framed", "object": "Ball", "when": "always"},
    "solver": {"check": "simulated", "object": "Ball", "solver": "rigid_body"},
    "bigger": {"check": "larger", "a": "Table", "b": "Ball", "min_ratio": 3},
    "lamp": {"check": "changes", "object": "Lamp", "what": "light"},
    "camera": {"check": "camera", "motion": "moves"},
}
FAULTS = {
    "seen": 'kit.box("Wall", (6, 0.1, 4), wood, at=(0, -1.5, 2))',
    "red": 'ball.data.materials[0] = kit.material("Wrong", "green")',
    "legs": 'kit.scene.objects["Leg 4"].hide_render = True; kit.scene.objects["Leg 4"].name = "X"',
    "falls": 'ball.rigid_body.enabled = False',
    "table": 'kit.key(table, 0, at=(0, 0, 0)); kit.key(table, 1, at=(0.4, 0, 0))',
    "lands": 'ball.location.x = 3',
    "starts apart": 'ball.location.z = 0.94',
    "above": 'ball.location.x = 3',
    "whole": 'kit.scene.camera.data.shift_x = 0.6',
    "solver": 'ball.rigid_body.type = "PASSIVE"',
    "bigger": 'ball.scale = (4, 4, 4)',
    "lamp": 'lamp.data.animation_data_clear()',
    "camera": 'kit.scene.camera.animation_data_clear()',
}  # fmt: skip


def take(tmp_path, source, checks, airborne=("Ball",)):
    job = Job("test", seconds=1, probe_width=64, probe_height=36, probe_samples=1)
    needs = {
        "subject": "Ball" if "Ball" in source else "Hero",
        "checks": list(checks),
        "review": [],
        "airborne": list(airborne),
    }
    return run_take(tmp_path, job, 1, source, needs)


def outcome(report):
    assert report["stage"] == "complete", (report.get("error"), report["stage"])
    return {json.dumps({k: v for k, v in c.items() if k not in ("passed", "observed")}): c["passed"]
            for c in report["checks"]}  # fmt: skip


def test_clean_scene_passes_every_check(tmp_path):
    report = take(tmp_path, SCENE, CHECKS.values())
    assert [c for c in report["checks"] if not c["passed"]] == []
    assert report["passed"] and (tmp_path / "take-1/scene.blend").is_file()


@pytest.mark.parametrize("name", FAULTS)
def test_each_planted_fault_is_caught(tmp_path, name):
    report = take(tmp_path, SCENE.replace("# EDIT", FAULTS[name]), [CHECKS[name]])
    assert outcome(report)[json.dumps(CHECKS[name])] is False


def test_a_close_up_counts_as_visible(tmp_path):
    near = "kit.camera([(0, (0.3, -0.45, 1.02), (0.3, 0, 0.8))], lens=50)"
    check = {"check": "visible", "object": "Table", "when": "start"}
    report = take(tmp_path, SCENE.replace("# EDIT", near), [check])
    row = next(c for c in report["checks"] if c["check"] == "visible")
    assert row["passed"] and row["observed"]["value"]["in_frame"] < 0.2


def test_a_cropped_part_is_reported_even_when_every_check_passes(tmp_path):
    part = {"check": "color", "object": "Leg *", "name": "tan"}
    seen = {"check": "visible", "object": "Table", "when": "always"}
    low = "kit.camera([(0, (2.2, -3.6, 1.7), (0, 0, 1.2))], lens=50)"
    report = take(tmp_path, SCENE.replace("# EDIT", low), [part, seen])
    assert report["passed"]
    crops = {c["object"]: c for c in report["crops"]}
    assert set(crops) == {"Leg *", "Table"} and "bottom" in crops["Leg *"]["cut_by"]
    whole = {**seen, "check": "framed"}
    (tmp_path / "again").mkdir()
    ruled = take(tmp_path / "again", SCENE.replace("# EDIT", low), [part, whole])
    assert not ruled["passed"] and [c["object"] for c in ruled["crops"]] == ["Leg *"]


def test_floating_and_bare_parts_are_reported(tmp_path):
    extra = 'kit.box("Lost", (0.2, 0.2, 0.2), at=(0.5, 0, 1.3))'
    report = take(tmp_path, SCENE.replace("# EDIT", extra), [])
    rows = {c["check"]: c for c in report["checks"]}
    assert rows["attached"]["observed"]["floating"] == [["Lost"]]
    assert rows["materials"]["observed"]["without"] == ["Lost"]
    assert not report["passed"]


TOUR = """
import math

def build(kit):
    m = [kit.material(p, "teal", pattern=p) for p in
         ("wood", "speckle", "noise", "marble", "brushed", "fabric", "checker", "stripes")]
    glass = kit.material("Glass", "white", rough=0.02, glass=1)
    kit.sweep(m[2])
    hero = kit.group("Hero")
    kit.cylinder("Base", 0.5, 0.2, m[0], at=(0, 0, 0.1), bevel=0.02, parent=hero)
    kit.cylinder("Cone", 0.3, 0.5, m[1], at=(0, 0, 0.45), top=0, parent=hero)
    kit.lathe("Vase", [(0, 0), (0.2, 0), (0.3, 0.3), (0.1, 0.6)], glass, at=(1, 0, 0))
    kit.ring("Ring", 0.3, 0.05, m[4], at=(-1, 0, 0.05))
    kit.extrude("Wedge", [(0, 0), (0.5, 0), (0, 0.4)], 0.3, m[5], at=(1.6, 0, 0))
    kit.tube("Cable", [(-2, 0, 0.04), (-1.8, 0.3, 0.2), (-1.5, 0, 0.04)], [0.05, 0.03, 0.05], m[6])
    kit.text("Word", "ZO", 0.4, 0.1, m[7], at=(0, 0.8, 0.12))
    kit.terrain("Hill", (1, 1), lambda x, y: 0.2 * math.cos(3 * x) * math.cos(3 * y), m[3],
                at=(0, 2, 0), steps=20)
    cloth = kit.terrain("Cloth", (0.8, 0.8), lambda x, y: 0, m[5], at=(0, 0, 0.9), steps=14)
    kit.cloth(cloth)
    for name in ("Cone", "Base", "Studio sweep"):
        kit.collider(kit.scene.objects[name])
    drop = kit.sphere("Drop", 0.02, m[1], at=(0, 0, -5))
    source = kit.box("Emitter", (0.3, 0.3, 0.05), m[0], at=(-1, 0, 1.6))
    kit.particles(source, drop, 40, 0, 0.8, 1, speed=0.2)
    jelly = kit.terrain("Jelly", (0.3, 0.3), lambda x, y: 0, m[3], at=(1.6, 0, 1.0), steps=5)
    kit.soft(jelly)
    cat = kit.organic("Cat", [([(0, 0, 0.2), (0.5, 0, 0.25)], [0.15, 0.12]),
                              ([(0, 0, 0.2), (0, 0, 0)], [0.05, 0.04])], m[1], at=(-2, 2, 0.03))
    kit.fur(kit.sphere("Puff", 0.2, m[2], at=(-1.5, 1.5, 0.19)), 0.05, count=100)
    seed = kit.sphere("Seed", 0.03, m[3], at=(2, 2, 0.02), sides=8)
    kit.scatter("Seeds", seed, [((2.2 + i / 10, 2, 0.02), 1, 0) for i in range(5)])
    kit.ocean("Sea", 6, 0.05, m[0], at=(0, 9, 0), detail=6)
    kit.follow(kit.scene.objects["Ring"], lambda t: (-1, -t, 0.05), lambda t: (0, 0, 200 * t))
    kit.key(kit.scene.objects["Word"], 0, scale=1)
    kit.key(kit.scene.objects["Word"], 1, scale=1.4)
    kit.sky(20)
    kit.studio_lights((0, 0, 0.4), 2)
    kit.camera([(0, (0, -6, 2), (0, 0, 0.4))], focus=hero, fstop=2.8)
"""


def test_every_kit_part_survives_save_and_reopen(tmp_path):
    checks = [
        {"check": "simulated", "object": "Cloth", "solver": "cloth"},
        {"check": "changes", "object": "Cloth", "what": "shape"},
        {"check": "simulated", "object": "Jelly", "solver": "soft_body"},
        {"check": "moves", "object": "Jelly", "min_sizes": 0.3, "direction": "down"},
        {"check": "simulated", "object": "Emitter", "solver": "particles"},
        {"check": "rotates", "object": "Ring", "min_degrees": 150},
        {"check": "changes", "object": "Word", "what": "size"},
        {"check": "camera", "motion": "still"},
        {"check": "exists", "object": "Cat", "count": 1},
        {"check": "changes", "object": "Sea", "what": "shape"},
        {"check": "relation", "a": "Key light", "b": "Hero", "is": "left_of", "when": "start"},
        {"check": "visible", "object": "Hero", "when": "always"},
    ]
    report = take(tmp_path, TOUR, checks, ["Cloth", "Emitter", "Jelly"])
    assert report.get("error") is None
    assert [c for c in report["checks"] if not c["passed"]] == []


def test_program_errors_carry_the_line(tmp_path):
    report = take(tmp_path, "def build(kit):\n    Ball = 1\n    missing()\n", [])
    assert report["stage"] == "build" and "program line 3" in report["error"]


# Camera regressions share a flat, head-on setup.
FRAMING_SCENE = """
def build(kit):
    paint = kit.material("Paint", "red")
    kit.world()
    kit.camera([(0, (0, -5, 0), (0, 0, 0))], lens=50)
"""


def measure(root, source, checks):
    job = Job("framing", seconds=1, fps=60, probe_width=64, probe_height=36, probe_samples=1)
    needs = {
        "subject": checks[0][1],
        "checks": [{"check": kind, "object": name, "when": when} for kind, name, when in checks],
        "review": [],
        "airborne": ["*"],
    }
    report = run_take(root, job, 1, FRAMING_SCENE + source, needs)
    assert report["stage"] == "complete", report.get("error")
    rows = {
        (c["check"], c["object"], c["when"]): c
        for c in report["checks"]
        if c["check"] in {"framed", "visible"}
    }
    assert rows.keys() == set(checks)
    return rows, report["crops"]


def test_one_evaluated_vertex_can_cut_a_dense_mesh(tmp_path):
    source = """
    panel = kit.terrain("Panel", (2, 1), lambda x, y: 0, paint, steps=63, turn=(90, 0, 0))
    panel.shape_key_add(name="Basis")
    tip = panel.shape_key_add(name="Tip")
    # Only this vertex moves. A stride of two skips its odd index in the 64 x 64 grid.
    tip.data[63 * 64 + 31].co.x = 2.0
    tip.value = 0
    tip.keyframe_insert("value", frame=1)
    tip.value = 1
    tip.keyframe_insert("value", frame=60)
"""
    start = ("framed", "Panel", "start")
    end = ("framed", "Panel", "end")
    rows, _ = measure(tmp_path, source, [start, end])
    assert rows[start]["passed"]
    assert rows[start]["observed"]["value"] == {"inside": 1.0, "cut_by": []}
    assert not rows[end]["passed"]
    assert rows[end]["observed"]["value"] == {"inside": 0.999, "cut_by": ["right"]}


@pytest.fixture(scope="module")
def one_frame_swap(tmp_path_factory):
    # The old 60-frame sample visits frames 1, 3, 5, ... and the last frame.
    source = """
    for name, normal, single in [("Leaving", 0, 4), ("Entering", 4, 0)]:
        card = kit.box(name, (1, 0.1, 1), paint)
        for i, x in enumerate((normal, single, normal)):
            kit.key(card, i / kit.fps, at=(x, 0, 0), ease="LINEAR")
"""
    checks = [
        (kind, name, when)
        for kind in ("framed", "visible")
        for name, mode in (("Leaving", "always"), ("Entering", "some"))
        for when in ("start", "end", mode)
    ]
    rows, _ = measure(tmp_path_factory.mktemp("swap"), source, checks)
    return rows


@pytest.mark.parametrize("kind", ["framed", "visible"])
def test_always_catches_one_missing_frame(one_frame_swap, kind):
    assert one_frame_swap[kind, "Leaving", "start"]["passed"]
    assert one_frame_swap[kind, "Leaving", "end"]["passed"]
    row = one_frame_swap[kind, "Leaving", "always"]
    assert not row["passed"]
    assert row["observed"]["frame"] == 2


@pytest.mark.parametrize("kind", ["framed", "visible"])
def test_some_finds_one_good_frame(one_frame_swap, kind):
    assert not one_frame_swap[kind, "Entering", "start"]["passed"]
    assert not one_frame_swap[kind, "Entering", "end"]["passed"]
    row = one_frame_swap[kind, "Entering", "some"]
    assert row["passed"]
    assert row["observed"]["frame"] == 2


def test_nearby_opaque_screen_blocks_a_card_but_glass_does_not(tmp_path):
    source = """
    kit.box("Card", (1, 0.002, 1), paint)
    glass = kit.material("Glass", "white", glass=1)
    # Both screens lie within 1% of the card's diagonal. The opaque one comes in front.
    kit.box("Window", (1.2, 0.002, 1.2), glass, at=(0, -0.005, 0))
    screen = kit.box("Screen", (1.1, 0.002, 1.1), paint)
    kit.key(screen, 0, at=(3, -0.010, 0))
    kit.key(screen, 0.5, at=(0, -0.010, 0))
"""
    start = ("visible", "Card", "start")
    end = ("visible", "Card", "end")
    rows, _ = measure(tmp_path, source, [start, end])
    assert rows[start]["passed"]
    assert rows[start]["observed"]["value"]["unblocked"] == 1.0
    assert not rows[end]["passed"]
    assert rows[end]["observed"]["value"] == {"in_frame": 1.0, "unblocked": 0.0, "picture": 0.0}


def test_framed_at_start_still_warns_about_a_later_crop(tmp_path):
    source = """
    card = kit.box("Card", (1, 0.1, 1), paint)
    kit.key(card, 0.5, at=(0, 0, 0))
    kit.key(card, 59 / kit.fps, at=(1.8, 0, 0))
"""
    start = ("framed", "Card", "start")
    visible = ("visible", "Card", "always")
    rows, crops = measure(tmp_path, source, [start, visible])
    assert rows[start]["passed"] and rows[visible]["passed"]
    assert crops == [{"object": "Card", "frame": 60, "inside": 0.5, "cut_by": ["right"]}]


def test_intentional_close_up_is_visible_without_any_face_centers_in_view(tmp_path):
    source = """
    tiles = kit.material("Tiles", "white", pattern="checker", second="black")
    kit.box("Mural", (20, 0.1, 20), tiles, at=(3, 0, 0))
"""
    visible = ("visible", "Mural", "start")
    framed = ("framed", "Mural", "start")
    rows, _ = measure(tmp_path, source, [visible, framed])
    assert rows[visible]["passed"] and not rows[framed]["passed"]
    assert rows[visible]["observed"]["value"] == {
        "in_frame": 0.0,
        "unblocked": 0.0,
        "picture": 1.0,
    }


@pytest.fixture(scope="module")
def clip_planes(tmp_path_factory):
    source = """
    camera = kit.scene.camera.data
    camera.clip_start, camera.clip_end = 4.5, 5.1
    # The near box would cover the card. The card is 5 units deep but over 5.1 from the eye.
    kit.box("Near", (0.7, 0.02, 0.8), paint, at=(1, -1, 0))
    kit.box("Card", (0.6, 0.02, 0.7), paint, at=(1.25, 0, 0))
    kit.box("Far", (1, 0.02, 1), paint, at=(-1, 1, 0))
    kit.box("Crossing", (0.5, 0.4, 0.6), paint)
"""
    checks = [
        (kind, name, "start")
        for name in ("Near", "Card", "Far", "Crossing")
        for kind in ("visible", "framed")
    ]
    rows, _ = measure(tmp_path_factory.mktemp("clip"), source, checks)
    return rows


@pytest.mark.parametrize("name", ["Near", "Far"])
def test_depth_clipped_box_cannot_pass_through_picture_coverage(clip_planes, name):
    row = clip_planes["visible", name, "start"]
    assert not row["passed"]
    assert row["observed"]["value"] == {"in_frame": 0.0, "unblocked": 0.0, "picture": 0.0}


@pytest.mark.parametrize("name", ["Near", "Far"])
def test_framing_reports_the_clipping_plane(clip_planes, name):
    row = clip_planes["framed", name, "start"]
    assert not row["passed"]
    assert row["observed"]["value"] == {"inside": 0.0, "cut_by": [name.lower()]}


def test_clip_planes_use_axial_depth_and_ignore_foreground_before_near(clip_planes):
    assert clip_planes["framed", "Card", "start"]["passed"]
    assert clip_planes["visible", "Card", "start"]["passed"]
    assert clip_planes["visible", "Crossing", "start"]["passed"]
    row = clip_planes["framed", "Crossing", "start"]
    assert not row["passed"]
    assert row["observed"]["value"] == {"inside": 0.5, "cut_by": ["far"]}


ORTHO = """
    camera = kit.scene.camera.data
    camera.type, camera.ortho_scale = "ORTHO", 4
"""


def test_ortho_off_axis_card_is_hidden_only_by_an_aligned_screen(tmp_path):
    source = """
    kit.box("Card", (0.4, 0.02, 0.5), paint, at=(1.2, 0, 0))
    screen = kit.box("Screen", (0.5, 0.02, 0.6), paint)
    # A perspective ray to the card crosses x=0.6 here. The parallel ray stays at x=1.2.
    kit.key(screen, 0, at=(0.6, -2.5, 0))
    kit.key(screen, 0.5, at=(1.2, -2.5, 0))
"""
    start = ("visible", "Card", "start")
    end = ("visible", "Card", "end")
    rows, _ = measure(tmp_path, ORTHO + source, [start, end])
    assert rows[start]["passed"]
    assert not rows[end]["passed"]
    assert rows[end]["observed"]["value"] == {"in_frame": 1.0, "unblocked": 0.0, "picture": 0.0}


def test_ortho_face_and_picture_rays_cross_glass_without_skipping_a_thin_screen(tmp_path):
    source = """
    def sheet(name, left, right, y, material):
        verts = [(left, y, -2), (right, y, -2), (right, y, 2), (left, y, 2)]
        return kit.mesh(name, verts, [(0, 1, 2, 3)], material)
    sheet("Card", -1.5, -1, 0, paint)
    sheet("Mural", 0.5, 5, 0, paint)  # Center out of frame, covers exactly 3/8 of the picture.
    sheet("Pane", -3, 3, -0.0001, kit.material("Glass", "white", glass=1))
    screen = sheet("Screen", -1.625, 3, -0.00005, paint)
    kit.key(screen, 0, at=(6, 0, 0))
    kit.key(screen, 0.5, at=(0, 0, 0))
"""
    checks = [("visible", obj, when) for obj in ("Card", "Mural") for when in ("start", "end")]
    rows, _ = measure(tmp_path, ORTHO + source, checks)
    card = rows["visible", "Card", "start"]
    assert card["passed"] and card["observed"]["value"]["unblocked"] == 1.0
    mural = rows["visible", "Mural", "start"]
    assert mural["passed"] and mural["observed"]["value"]["picture"] == 0.375
    for obj in ("Card", "Mural"):
        row = rows["visible", obj, "end"]
        assert not row["passed"] and row["observed"]["value"]["picture"] == 0.0


def test_repeated_dense_panel_and_inconclusive_bounds(tmp_path):
    source = """
    panel = kit.terrain("Panel", (2, 1), lambda x, y: 0, paint, steps=255, turn=(90, 0, 0))
    kit.key(panel, 0, at=(-0.1, 0, 0))
    kit.key(panel, 1, at=(0.1, 0, 0))
    # The rotated box crosses the picture edge but every vertex of the subdivided face fits.
    verts = [(-1.25, 0, 0), (0, 0, 0.6), (1.25, 0, 0), (0, 0, -0.6)]
    d = kit.mesh("Diamond", verts, [(0, 1, 2, 3)], paint, at=(0, 0.2, 0), turn=(0, 45, 0))
    d.modifiers.new("Split", "SUBSURF").subdivision_type = "SIMPLE"
    kit.mesh("Empty", [], [], paint)
"""
    framed = ("framed", "Panel", "always")
    visible = ("visible", "Panel", "always")
    diamond = ("framed", "Diamond", "start")
    empty = ("framed", "Empty", "start")
    rows, _ = measure(tmp_path, source, [framed, visible, diamond, empty])
    assert rows[framed]["passed"] and rows[visible]["passed"]
    assert rows[diamond]["passed"] and not rows[empty]["passed"]


@pytest.mark.parametrize("projection", ["PERSP", "ORTHO"])
def test_glass_uses_face_materials_and_is_invariant_under_translation(tmp_path, projection):
    source = f"""
    camera = kit.scene.camera
    camera.data.type = "{projection}"
    camera.data.ortho_scale = 3.6
    rig = kit.group("Stage")
    glass = kit.material("Window glass", "white", glass=1.0)
    wall = kit.material("Wall", "blue")

    def rectangle(l, r, y, h=0.5):
        return [(l,y,-h), (r,y,-h), (r,y,h), (l,y,h)]
    def quad(name, l, r, y, material):
        return kit.mesh(name, rectangle(l,r,y), [(0,1,2,3)], material, parent=rig)
    # A large banner triggers the coverage fallback. An unrelated glass face is off screen.
    quad("Banner", -5, -0.4, 0, paint)
    panels = rectangle(-6, -0.3, -0.1, 1) + rectangle(-7, -6.5, -0.1)
    mixed = kit.mesh("Mixed", panels, [(0,1,2,3),(4,5,6,7)], wall, parent=rig)
    mixed.data.materials.append(glass)
    mixed.data.polygons[1].material_index = 1

    quad("Hidden card", 0.15, 0.55, 0, paint)
    quad("Open card", 0.85, 1.25, 0, paint)
    quad("Glass", 0.05, 1.5, -0.03, glass)
    quad("Thin blocker", 0.1, 0.65, -0.02985, wall)
    for t,x in ((0,0),(59/kit.fps,1024)):
        kit.key(camera, t, at=(x,-5,0))
        kit.key(rig, t, at=(x,0,0))
"""
    checks = [
        ("visible", name, when)
        for name in ("Banner", "Hidden card", "Open card")
        for when in ("start", "end")
    ]
    rows, _ = measure(tmp_path, source, checks)
    for name, passed in (("Open card", True), ("Hidden card", False), ("Banner", False)):
        for when in ("start", "end"):
            assert rows["visible", name, when]["passed"] is passed, (name, when, rows)


def test_animated_glass_follows_the_evaluated_transmission_in_both_directions(tmp_path):
    source = """
    def pane(name, left, right, y, material):
        vertices = [(left,y,-1), (right,y,-1), (right,y,1), (left,y,1)]
        return kit.mesh(name, vertices, [(0,1,2,3)], material)
    for name, left, right, first in (("Closing", -7, -0.15, 1), ("Opening", 0.2, 0.8, 0)):
        pane(name, left, right, 0, paint)
        mat = kit.material(name+" glass", "white", glass=first, rough=0.01)
        weight = mat.node_tree.nodes["Principled BSDF"].inputs["Transmission Weight"]
        kit.value(weight, "default_value", 0, first)
        kit.value(weight, "default_value", 0.5, 1-first)
        pane(name+" pane", left-0.09, right+0.09, -0.04, mat)
"""
    checks = [
        ("visible", name, when)
        for name in ("Opening", "Closing")
        for when in ("start", "end", "always")
    ]
    rows, _ = measure(tmp_path, source, checks)
    for name, expected in (("Opening", "end"), ("Closing", "start")):
        for when in ("start", "end", "always"):
            assert rows["visible", name, when]["passed"] is (when == expected), (name, when, rows)


def test_only_active_transmitting_surface_can_reveal_a_close_up(tmp_path):
    names = ("Disabled", "Muted link", "Muted output", "Muted shader", "Metal", "Active")
    source = f"""
    def strip(name, x, w, y, top, mat):
        corners = [(x-w,y,-0.6),(x+w,y,-0.6),(x+w,y,top),(x-w,y,top)]
        return kit.mesh(name, corners, [(0,1,2,3)], mat)
    for i, name in enumerate({names!r}):
        x = (i - 2.5) * 0.55
        strip(name, x, 0.2, 0, 4, paint)
        mat = kit.material(name+" glass", "white", glass=1, metal=float(name=="Metal"))
        output = mat.node_tree.get_output_node("CYCLES")
        if i == 0:
            mat.use_nodes = False
        elif i == 1:
            output.inputs["Surface"].links[0].is_muted = True
        elif i == 2:
            output.mute = True
        elif i == 3:
            mat.node_tree.nodes["Principled BSDF"].mute = True
        strip(name+" cover", x, 0.24, -0.04, 1.4, mat)
"""
    rows, _ = measure(tmp_path, source, [("visible", name, "start") for name in names])
    assert [name for name in names if rows["visible", name, "start"]["passed"]] == ["Active"]
