"""Independent acceptance for these specific directions. The editor is never imported."""

import json
import sys
from pathlib import Path

from plant import sha


def check(original, damaged, strike, undo, rescue):
    def hashes(folder):
        return [sha(folder / "Pictures" / f"{n:04}.png") for n in range(1, 97)]

    def expected(folder, start):
        return [
            sha(
                folder / "Shots" / ("01" if n < start else "02" if n < 73 else "03") / f"{n:04}.png"
            )
            for n in range(1, 97)
        ]

    approved = expected(original, 37)
    faulty = expected(damaged, 37)
    if len(set(approved)) != 96 or faulty[36] != faulty[37]:
        raise ValueError("Wrong clean or repeated take")
    if [n for n, (a, b) in enumerate(zip(approved, faulty, strict=True), 1) if a != b] != [38]:
        raise ValueError("Unexpected fault positions")

    # Frame 37 has the first strike. At least frames 39 and 40 must be in the close-up.
    target = 73071 + (80988 - 73071) // 3
    legal = [f for f in range(37, 41) if (f - 1) * 2000 > 73071 and f + 2 <= 80988 // 2000 + 1]
    winner = min(legal, key=lambda f: abs((f - 1) * 2000 - target))
    desired = expected(original, winner)
    if winner != 39 or hashes(strike) != desired or hashes(rescue) != desired:
        raise ValueError("Wrong shot or timing")
    if hashes(undo) != approved:
        raise ValueError("Restored sequence differs")
    pcm = sha(original / "Sound/Mix.wav")
    if any(sha(path / "Mix.wav") != pcm for path in (strike, rescue, undo)):
        raise ValueError("Changed mix")
    changed = [n for n, (a, b) in enumerate(zip(approved, desired, strict=True), 1) if a != b]
    if changed != [37, 38] or len(set(desired)) != 96:
        raise ValueError("Wrong changed frames or repeats")
    return {
        "approved": len(approved),
        "unique_revision": len(set(desired)),
        "legal_starts": legal,
        "target_sample": target,
        "cut_sample": (winner - 1) * 2000,
        "changed": changed,
        "untouched": 96 - len(changed),
        "identical_mix_sha256": pcm,
        "full_undo": True,
        "repair_matches_direction": True,
    }


if __name__ == "__main__":
    print(json.dumps(check(*map(Path, sys.argv[1:])), sort_keys=True))
