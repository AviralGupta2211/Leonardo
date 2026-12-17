from pathlib import Path


def test_blender_builder_is_python_syntax_valid():
    import ast

    source = Path("src/leonardo/blender/build_scene.py").read_text()
    ast.parse(source)
