"""Static limits on generated scene programs.

This refuses file, process, network and reflection access before Blender starts. It
is one layer. The loop also runs programs in a separate process with no inherited
secrets, a time limit and, where the system supports it, no network.
"""

from __future__ import annotations

import ast

MODULES = {"bmesh", "bpy", "math", "mathutils", "random"}
OPERATORS = {
    "anim", "cloth", "constraint", "curve", "fluid", "mesh", "nla", "node", "object",
    "particle", "pose", "armature", "ptcache", "rigidbody", "transform", "surface",
}  # fmt: skip
DATA_BLOCKED = {"libraries", "texts", "filepath", "sounds", "movieclips", "fonts", "cache_files"}
NAMES_BLOCKED = {
    "__import__", "breakpoint", "compile", "delattr", "dir", "eval", "exec", "getattr",
    "globals", "help", "input", "locals", "memoryview", "open", "setattr", "vars",
}  # fmt: skip
ATTRIBUTES_BLOCKED = {
    "app", "as_module", "blend_data", "driver_add", "driver_namespace", "execute", "filepath", "filepath_raw",
    "from_string", "handlers", "libraries", "load", "load_scripts", "msgbus", "path_resolve", "props", "save",
    "save_render", "script", "types", "unpack", "utils", "window_manager", "write",
}  # fmt: skip
MAX_BYTES = 120_000


class GuardError(ValueError):
    pass


def _chain(node):
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    return [node.id, *reversed(parts)] if isinstance(node, ast.Name) else []


def check_program(source: str) -> None:
    if len(source.encode()) > MAX_BYTES:
        raise GuardError("Program is too large")
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError) as err:
        raise GuardError(f"Program does not parse: {err}") from err
    inner = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Attribute)}

    def stop(node, why):
        raise GuardError(f"Line {getattr(node, 'lineno', '?')}: {why}")

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for name in node.names:
                if name.name not in MODULES or name.asname:
                    stop(node, f"import {name.name} is not available")
        elif isinstance(node, ast.ImportFrom):
            if node.level or node.module not in MODULES - {"bpy"}:
                stop(node, f"cannot import from {node.module}")
            if any(name.name.startswith("_") or name.name == "*" for name in node.names):
                stop(node, "import public names one by one")
        elif isinstance(node, ast.Name):
            if node.id in NAMES_BLOCKED or node.id.startswith("__"):
                stop(node, f"{node.id} is not available")
            if node.id in MODULES and not isinstance(node.ctx, ast.Load):
                stop(node, f"{node.id} cannot be replaced")
            if node.id == "bpy" and id(node) not in inner:
                stop(node, "use bpy attributes directly")
        elif isinstance(node, ast.Attribute):
            chain = _chain(node)
            if node.attr.startswith("_"):
                stop(node, "private attributes are not available")
            if node.attr in ATTRIBUTES_BLOCKED:
                stop(node, f".{node.attr} is not available")
            if chain[:2] == ["bpy", "ops"]:
                if len(chain) == 2 and id(node) not in inner:
                    stop(node, "call operators directly")
                if len(chain) > 2 and chain[2] not in OPERATORS:
                    stop(node, f"bpy.ops.{chain[2]} is not available")
            if chain[:2] == ["bpy", "data"]:
                if len(chain) == 2 and id(node) not in inner:
                    stop(node, "use bpy.data collections directly")
                if len(chain) > 2 and chain[2] in DATA_BLOCKED:
                    stop(node, f"bpy.data.{chain[2]} is not available")
        elif isinstance(node, ast.keyword) and node.arg in {"filepath", "directory", "files"}:
            stop(node.value, f"{node.arg} is not available")
        elif isinstance(node, ast.Constant) and "__" in str(node.value):
            stop(node, "private names are not available, even inside text")
    builds = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "build"]
    if len(builds) != 1 or [a.arg for a in builds[0].args.args] != ["kit"]:
        raise GuardError("Define exactly one function build(kit)")
