# Offline numerical capsule

Run from the checkout root on a Mac with Python 3.9+, Apple clang, and sandbox-exec. The Python code uses only the standard library. Keep the trusted C file beside the Python module.

```sh
/usr/bin/python3 -B -m unittest discover -s tests -p test_capsule.py -v
```

```python
from experiments.capsule import Capsule

with Capsule() as box:
    proof = box.proof
    rows = box.run([["x", "x", "*"], [1, "x", "/"]], [-2, 4])
    assert rows == [[4.0, 16.0], [-0.5, 0.25]]
```

Reuse the context for multiple batches. Each batch runs in a fresh process. Entry compiles once in a new owner-only directory under `/private/tmp` and runs a known arithmetic batch through the same sandbox and protocol. Exit removes the scratch directory. A launch or policy failure blocks entry or invalidates the active capsule. Stop the search on infrastructure errors. An outer sandbox that blocks sandbox-exec will fail preflight. There is no unsandboxed fallback.

## Numerical contract

Pass plain lists of 1–256 programs and 1–256 samples. Each program is a plain list of 1–63 reverse Polish tokens. Use `x`, binary `+`, `-`, `*`, `/`, and built-in int or float literals. Samples and literals must be finite and within ±100000. Booleans are rejected. Every operator consumes two values. Exactly one result must remain.

The result contains one row per program and one column per sample. The worker uses binary64, separate rounding per operation, no fast math and no multiply-add contraction. It permits finite outputs outside the input range. An invalid request, division by either signed zero, or any nonfinite intermediate or result raises `ValueError` for the whole batch. The caller can retry valid data.

## Enforcement and proof

The trusted components are the launcher, sibling C source, system toolchain and macOS runtime. Only inert operands and opcodes cross the input pipe. Candidate data never enters compilation, command arguments, filenames or the policy. The parent and worker validate independently. Keep the caller and its account trusted.

* The worker receives an empty environment, closed unrelated descriptors and a private working directory. The deny-default policy permits execution of the worker, reading and mapping the worker and system runtime, and opening the literal root directory for the macOS loader. This last rule grants no subtree access. There is no grant for the checkout, scratch contents other than the worker, user libraries, writes, services or networking.
* Before reading stdin, every child verifies resource limits and attempts read-only and write-only opens of a harmless pre-created canary. Only explicit permission denials pass. The parent first verifies its own read/write access. The child queries macOS sandbox policy for outbound, inbound, bind and fork denial. These checks send no packets and start no other processes.
* Limits per worker are 1 CPU second, 2 seconds of parent wall time, 8 descriptors, zero file growth, core size, locked memory and process limit, and an inherited stack limit at most 16 MiB. Compilation has a separate 30-second timeout.
* Fixed arrays for input, samples, 32 stack levels and results total under 1 MiB at compile time. Evaluation uses no heap or recursion. This Mac rejected address-space and data rlimits. The worker checks peak RSS at startup and after each row, rejecting above 64 MiB. This check cannot prevent a transient allocation by the system runtime.
* The native-endian request ends at EOF, capped at 83,972 bytes. The parent drains pipes concurrently and enforces exactly four receipt bytes plus eight bytes per returned value, at most 524,292 bytes. An extra byte, any stderr, wrong receipt, short output, failed exit or deadline blocks results. The parent kills and reaps an unfinished child.

The proof records the verified child checks and the arithmetic self-test. It is local diagnostic evidence with no signature or machine identity. Recheck it on deployment. The sandbox interface is macOS-specific. Portable tests run elsewhere, while missing Mac tools skip native tests. A present but failing sandbox fails the native suite.

## Local deployment check

On the authorized Apple silicon Mac, all 12 tests passed with system Python 3.9.6 and default Python 3.15.3. Both used a native arm64 worker. The sample above returned the expected rows. The observed entry proof was

```json
{
  "arithmetic_checked": true,
  "fork_denied": true,
  "limits_checked": true,
  "network_denied": true,
  "read_denied": true,
  "sandbox": "sandbox-exec/deny-default",
  "version": 1,
  "write_denied": true
}
```

System Python measured a median 17.73 ms per call across seven batches of 256 programs × 256 samples. Each program multiplied x by 1.00001 thirty-one times. Timing included encoding, sandbox launch, probes, evaluation and decoding. It excluded context entry and compilation.
