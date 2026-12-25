"""Plain-text requests sent to a scene author. The same text works for any model."""

from __future__ import annotations

import ast
import json

from .contract import PALETTE, schema_text


def requirements_request(brief, seconds, problem=None):
    text = f"""# Turn a brief into requirements

You will build this {seconds:g}-second shot in Blender. First say how to tell whether it is right.
These requirements are locked. You cannot change them after seeing your own scene.

BRIEF
{brief}

Answer with one JSON object and nothing else:
{{"subject": name, "checks": [...], "review": [...], "airborne": [names]}}

- subject: the Blender name you will give the main subject (an object or a parent group).
- checks: objects such as {{"check": "touches", "a": "Ball", "b": "Table", "when": "end",
  "quote": "exact words from the brief"}}. Give at least three. Require the subject to be visible.
- review: anything in the brief no check can measure, as {{"quote": ..., "why": ...}}.
- airborne: names of parts allowed to float at the first frame, such as clouds or a falling ball.

Cover every clause of the brief in checks or review. Quote it exactly. Prefer strict checks of
what the viewer must see happen. visible accepts a partly cropped object. Add framed for anything
the viewer must see whole, and leave it out for close-ups and backgrounds. A name covers everything parented below it, and * matches any text.
Colors: {", ".join(PALETTE)}. min_sizes counts multiples of the object's own size.

CHECKS
{schema_text()}
"""
    return text + (f"\nYour previous answer was rejected: {problem}\n" if problem else "")


def kit_reference(source):
    """Signatures and first docstring lines, taken from the code so they cannot drift."""
    tree = ast.parse(source)
    kit = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Kit")
    lines = []
    for node in kit.body:
        if not isinstance(node, ast.FunctionDef) or node.name.startswith("_"):
            continue
        if node.name == "finish":
            continue
        args = ast.unparse(node.args).removeprefix("self, ").removeprefix("self")
        doc = (ast.get_docstring(node) or "").replace("\n", " ")
        lines.append(f"- kit.{node.name}({args})" + (f"  # {doc}" if doc else ""))
    return "\n".join(lines)


def program_request(job, requirements, kit, previous=None, report=None, notes=None):
    text = f"""# Write the scene program

BRIEF
{job.brief}

LOCKED REQUIREMENTS
{json.dumps(requirements, indent=2)}

Answer with one Python file and nothing else. Define exactly one function build(kit).
It runs once in an empty Blender 4.5 scene with Z up. Allowed imports: bpy, bmesh, math,
mathutils, random. Files, network, private names, getattr and setattr are refused.

The shot is {job.seconds:g} seconds at {job.fps} fps, frames 1 to {job.frames}. Leonardo sets the
render engine, size, samples, seed and output. You set geometry, materials, light, world, camera,
motion and optionally the view look and exposure.

- Use the exact object names from the requirements. Name every part clearly.
- Every part must touch its neighbor or the ground. Overlap parts slightly. Floating parts fail.
- Real thickness, bevelled edges, believable proportions. A hero object needs secondary detail.
- Frame the subject large, with light that shows its form and a background that suits the brief.
- Metal and glass show what they reflect. Give them a bright world or large lights to mirror.
- Use physics or computed motion for physical events. Leonardo bakes and saves simulations.
- Rigid, cloth and soft parts must not be parented to a moving object.

KIT (plain bpy is also available)
{kit_reference(kit)}
"""
    if report:
        failed = [c for c in report["checks"] if not c["passed"]]
        text += f"\nYOUR PREVIOUS PROGRAM\n```python\n{previous}```\n"
        if report.get("error"):
            text += f"\nIt stopped at the {report['stage']} step: {report['error']}\n"
        if failed:
            text += f"\nFAILED CHECKS, with what was observed\n{json.dumps(failed, indent=2)}\n"
        if report.get("crops"):
            text += f"\nCUT BY THE FRAME, check that each is meant\n{crop_lines(report['crops'])}\n"
        if notes:
            text += (
                "\nDEFECTS SEEN IN ITS TEST FRAMES\n" + "\n".join(f"- {n}" for n in notes) + "\n"
            )
        text += "\nFix the cause and return the whole corrected file.\n"
    return text


def crop_lines(crops):
    return "\n".join(
        f"- {c['object']}: {c['inside']:.1%} inside at frame {c['frame']}, "
        f"cut by {', '.join(c['cut_by'])}"
        for c in crops
    )


def look_request(job, root, number, report=None):
    folder = root / f"take-{number}" / "probes"
    frames = "\n".join(f"- {p}" for p in sorted(folder.glob("*.png")))
    crops = (report or {}).get("crops")
    cut = f"\nMeasured as cut by the frame:\n{crop_lines(crops)}\n" if crops else ""
    return f"""# Look at your test frames

BRIEF
{job.brief}

Every measured check passed. Open these frames and compare them with the brief as a strict
director would. Look for missing parts, wrong shapes, bad framing, parts passing through each
other, shading errors, dull light and anything that reads as the wrong thing.

{frames}
{cut}
Answer with one JSON object: {{"verdict": "keep"}} or
{{"verdict": "revise", "defects": ["what is wrong and where", ...]}}
"""
