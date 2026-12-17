"""Run from Stage3 with python3 -B -m unittest discover -s tests -p test_capsule.py."""

import json
import math
import random
import struct
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from experiments import capsule as c


class Portable(unittest.TestCase):
    def test_validation(self):
        class Number(float):
            pass

        invalid = [
            None,
            (),
            [],
            [True],
            ["0"],
            [Number(2)],
            [1 << 1000],
            [100001],
            [-100000.1],
            [math.inf],
            [-math.inf],
            [math.nan],
            [0] * 257,
        ]
        for xs in invalid:
            with self.assertRaises(ValueError):
                c._encode([["x"]], xs)
        for expr in invalid + [
            [""],
            ["xx"],
            ["#"],
            ["+"],
            ["x", "-"],
            [1, 2],
            ["x", "x", "**"],
            ["x"] + [1, "+"] * 32,
        ]:
            with self.assertRaises(ValueError):
                c._encode([expr], [0])
        for programs in (None, (), [], [1], [[1]] * 257):
            with self.assertRaises(ValueError):
                c._encode(programs, [0])

    def test_bounds_and_encoding(self):
        raw, rows, size = c._encode([["x", -100000, "+"]], [100000])
        self.assertEqual((rows, size), (1, 1))
        self.assertEqual(raw, struct.pack("=HHdB2sdB", 1, 1, 1e5, 3, b"x#", -1e5, 43))
        with self.assertRaises(ValueError):
            c._invoke(None, bytes(c._MAX_INPUT + 1), 4)
        with self.assertRaises(ValueError):
            c._invoke(None, b"", c._MAX_OUTPUT + 1)

    def test_unavailable_is_closed(self):
        box = c.Capsule()
        with patch.object(sys, "platform", "unsupported"), self.assertRaises(RuntimeError):
            box.__enter__()
        with self.assertRaises(RuntimeError):
            _ = box.proof
        with self.assertRaises(RuntimeError):
            box.run([[1]], [1])

    def test_nonfinite_reply(self):
        with (
            patch.object(c, "_invoke", return_value=c._RECEIPT + struct.pack("=d", math.nan)),
            self.assertRaises(ValueError),
        ):
            c._batch(None, [[1]], [0])


@unittest.skipUnless(
    sys.platform == "darwin" and Path(c._SANDBOX).is_file() and Path(c._CLANG).is_file(),
    "requires native Mac tools",
)
class Native(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.box = c.Capsule().__enter__()
        cls.directory = cls.box._active()

    @classmethod
    def tearDownClass(cls):
        cls.box.__exit__(None, None, None)
        if cls.directory.exists():
            raise AssertionError("private scratch left behind")

    def test_proof_and_lifecycle(self):
        proof = json.loads(json.dumps(self.box.proof))
        self.assertTrue(proof["limits_checked"] and proof["network_denied"])
        self.assertTrue(proof["read_denied"] and proof["write_denied"])
        self.assertNotIn(str(self.directory), json.dumps(proof))
        self.assertEqual(self.directory.stat().st_mode & 0o077, 0)
        self.assertEqual((self.directory / "canary").read_bytes(), c._CANARY)
        with self.assertRaises(RuntimeError):
            self.box.__enter__()

    def test_failed_preflight(self):
        box = c.Capsule()
        with (
            patch.object(c, "_SANDBOX", str(self.directory / "missing")),
            self.assertRaises(RuntimeError),
            box,
        ):
            self.fail("failed sandbox accepted")
        with self.assertRaises(RuntimeError):
            _ = box.proof

    def test_missing_canary_blocks_worker(self):
        with c.Capsule() as box:
            canary = box._active() / "canary"
            canary.rename(box._active() / "parked")
            with self.assertRaisesRegex(RuntimeError, r"failed \(18\)"):
                box.run([["x"]], [1])
            with self.assertRaises(RuntimeError):
                _ = box.proof
            with self.assertRaises(RuntimeError):
                box.run([["x"]], [1])

    def test_limits_and_pipe_backpressure(self):
        program = [100000] * 32 + ["+"] * 31
        self.assertEqual(self.box.run([program] * 256, list(range(256))), [[3200000.0] * 256] * 256)

    def test_precision(self):
        tiny = float.fromhex("0x1p-1074")
        u = 2.0**-27
        result = self.box.run([[1 + u, 1 - u, "*", 1, "-"], [tiny], ["x"], [1, 3, "/"]], [-0.0])
        self.assertEqual(result, [[0.0], [tiny], [-0.0], [1 / 3]])
        self.assertEqual(math.copysign(1.0, result[2][0]), -1.0)

    def test_against_python(self):
        rng = random.Random(30)
        xs = [rng.uniform(-10, 10) for _ in range(71)]
        programs, expected = [], []
        for _ in range(50):
            program = ["x"]
            values = xs[:]
            for _ in range(25):
                op, v = rng.choice("+-*/"), rng.uniform(0.01, 5)
                program.extend([v, op])
                values = [{"+": x + v, "-": x - v, "*": x * v, "/": x / v}[op] for x in values]
            programs.append(program)
            expected.append(values)
        self.assertEqual(self.box.run(programs, xs), expected)

    def test_invalid_arithmetic_and_recovery(self):
        for program in ([1, "x", "/"], [1, -0.0, "/"], [1, 5e-324, "/"], [1, 1, 5e-324, "/", "/"]):
            with self.assertRaises(ValueError):
                self.box.run([[1], program], [1, 0])
        self.assertEqual(self.box.run([[1]], [0]), [[1.0]])

    def test_c_decoder_and_parent_cap(self):
        raw, _, _ = c._encode([["x"]], [2])
        for malformed in (
            b"",
            raw[:-1],
            raw + b"x",
            raw[:-1] + b"?",
            raw[:-1] + b"+",
            raw[:-1] + b"#" + struct.pack("=d", math.inf),
            raw[:-2] + b"\x02xx",
            raw[:-2] + b"\x40" + b"x" * 64,
            raw[:4] + struct.pack("=d", math.nan) + raw[12:],
        ):
            with self.assertRaises(ValueError):
                c._invoke(self.directory, malformed, 12)
        for size in (11, 13):
            with self.assertRaises(RuntimeError):
                c._invoke(self.directory, raw, size)
        with patch.object(c, "_WALL", 0), self.assertRaises(RuntimeError):
            c._invoke(self.directory, raw, 12)


if __name__ == "__main__":
    unittest.main()
