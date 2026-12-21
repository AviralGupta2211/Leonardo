"""Two explicit assembly plans. Run python -m experiments.assembly_pilot for all four scenes."""

import argparse
import json

from leonardo.assembly import HIGH, LOW, At, Part, Plan, against, compile_assembly


def case_plan(*, width=0.39, diameter=0.08, stages=1, stroke=0.32):
    """Telescoping pull handle. The shell encloses the retracted posts."""
    if stages not in (1, 2) or not 0 < stroke / stages <= 0.36:
        raise ValueError("Invalid handle stages or stroke")
    plan = Plan()
    depth, height = 0.23, 0.53
    tread = 0.036
    clearance = 0.01
    plan.add(
        Part("shell", "box", (width, depth, height), "teal"),
        x=At(),
        y=At(),
        z=At("wheel_lf", HIGH, LOW, clearance),
    )
    for column, sx in (("l", LOW), ("r", HIGH)):
        for row, sy in (("f", LOW), ("b", HIGH)):
            key = column + row
            wheel = "wheel_" + key
            plan.add(
                Part(wheel, "cylinder", (diameter, tread, diameter), "rubber"),
                x=At("shell", sx, sx, -sx * 0.016),
                y=At("shell", sy, sy),
                z=At(own=LOW),
            )
            plan.add(
                Part("hub_" + key, "cylinder", (0.042, 0.006, 0.042), "aluminum"),
                x=At(wheel),
                y=against(wheel, sy),
                z=At(wheel),
            )
            # Fork sits inboard of the tire and spans from the axle to the shell.
            fork = "fork_" + key
            plan.add(
                Part(fork, "box", (0.044, 0.03, diameter / 2 + clearance + 0.012), "navy"),
                x=At(wheel),
                y=against(wheel, -sy),
                z=against("shell", LOW),
            )
            plan.constraints.append((fork, "z", At(wheel, own=LOW, offset=-0.012)))

    span = width * 0.44
    tips = []
    for hand, sx in (("l", LOW), ("r", HIGH)):
        socket = "socket_" + hand
        plan.add(
            Part(socket, "box", (0.04, 0.044, 0.012), "navy"),
            x=At("shell", offset=sx * span / 2),
            y=At("shell", HIGH, HIGH, -0.018),
            z=against("shell", HIGH),
        )
        parent = socket
        for stage in range(stages):
            rail = f"rail_{hand}{stage}"
            gauge = 0.022 - stage * 0.007
            # Reserve insertion depth at full extension, even in the second stage.
            length = stroke / stages + 0.035
            plan.add(
                Part(rail, "box", (gauge, gauge, length), "aluminum"),
                x=At(parent),
                y=At(parent),
                z=At(parent, HIGH, HIGH, offset=0.012, travel=stroke / stages),
            )
            plan.overlaps.append((rail, parent))
            parent = rail
        tips.append(parent)
    plan.add(
        Part("grip", "box", (span + 0.06, 0.042, 0.032), "navy"),
        x=At("shell"),
        y=At(tips[0]),
        z=against(tips[0], HIGH),
    )
    plan.constraints.append(("grip", "z", against(tips[1], HIGH)))

    # Raised vertical ribs on the front, with a small two-tone name plate.
    for i in range(-3, 4):
        plan.add(
            Part(f"rib_{i + 3}", "box", (0.018, 0.009, height * 0.74), "teal"),
            x=At("shell", offset=i * width / 8),
            y=against("shell", LOW),
            z=At("shell", offset=-0.024),
        )
    plan.add(
        Part("plate", "box", (0.106, 0.006, 0.032), "navy"),
        x=At("shell"),
        y=against("shell", LOW),
        z=At("shell", HIGH, HIGH, -0.031),
    )
    plan.add(
        Part("inlay", "box", (0.064, 0.002, 0.006), "brass"),
        x=At("plate"),
        y=against("plate", LOW),
        z=At("plate"),
    )
    return plan


def cabinet_plan(*, paired=False, bay=0.38):
    """A low cabinet with bypass doors in front of fixed, divided shelves."""
    plan = Plan()
    count = 4 if paired else 2
    wall, depth, opening = 0.02, 0.32, 0.44
    pitch = bay + wall
    width = count * pitch + wall
    plan.add(Part("base", "box", (width, depth, wall), "oak"), x=At(), y=At(), z=At(own=LOW))
    plan.add(
        Part("back", "box", (width, wall, opening), "navy"),
        x=At("base"),
        y=At("base", HIGH, HIGH),
        z=against("base", HIGH),
    )
    plan.add(
        Part("top", "box", (width, depth, wall), "oak"),
        x=At("base"),
        y=At("base"),
        z=against("back", HIGH),
    )
    for i in range(count + 1):
        post = f"upright_{i}"
        # Recess interior dividers behind the full sweep of the doors.
        inset = 0 if i in (0, count) else 2 * wall
        plan.add(
            Part(post, "box", (wall, depth - wall - inset, opening), "oak"),
            x=At("base", LOW, LOW, i * pitch),
            y=against("back", LOW),
            z=against("base", HIGH),
        )
        if i < count:
            plan.add(
                Part(f"shelf_{i}", "box", (bay, depth - 3 * wall, wall), "oak"),
                x=against(post, HIGH),
                y=against("back", LOW),
                z=At(post),
            )

    hands = (("l", LOW), ("r", HIGH)) if paired else (("l", LOW),)
    for hand, side in hands:
        door = "door_" + hand
        plan.add(
            Part(door, "box", (bay, wall, opening), "ivory"),
            x=At("base", side, side, -side * wall, travel=-side * pitch),
            y=At("base", LOW, LOW),
            z=against("base", HIGH),
        )
        plan.constraints.append((door, "z", against("top", LOW)))
        plan.add(
            Part("pull_" + hand, "cylinder", (0.044, 0.03, 0.044), "brass"),
            x=At(door, side, side, -side * 0.032),
            y=against(door, LOW),
            z=At(door),
        )
    return plan


def scene(name, extended=False):
    """Return one Z-up scene in metres. Both versions include the full motion."""
    if name == "case":
        plan = case_plan(width=0.46, stages=2, stroke=0.46) if extended else case_plan()
    elif name == "other":
        plan = cabinet_plan(paired=extended)
    else:
        raise ValueError(f"Unknown scene: {name}")
    return compile_assembly(plan)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", nargs="?", choices=("case", "other"))
    parser.add_argument("--extended", action="store_true", help="select edited version")
    args = parser.parse_args()
    if args.name:
        result = scene(args.name, args.extended)
    elif args.extended:
        parser.error("--extended requires a scene name")
    else:
        result = {
            name: {"original": scene(name), "edited": scene(name, True)}
            for name in ("case", "other")
        }
    print(json.dumps(result, sort_keys=True, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
