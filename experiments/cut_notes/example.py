"""Print inert source comparisons for one synthetic edit. No files required."""

from . import ledger


def examples():
    def row(i):
        return {
            "roll": "bench",
            "frame": i,
            "asset": f"{i:064x}",
            "picture": f"{i + 100:064x}",
            "sound": f"{i + 200:064x}",
        }

    # Stand-in digests for the demonstration, never for a real handoff.
    old = {
        "version": 1,
        "show": "proof",
        "cut": "first",
        "delivery": "a" * 64,
        "fps": 24,
        "rate": 48000,
        "rows": [row(i) for i in range(1, 9)],
    }
    new = {
        **old,
        "cut": "revision",
        "delivery": "b" * 64,
        "rows": [
            row(1),
            row(3),
            row(4),
            row(4),
            {**row(5), "asset": "7" * 64},
            {**row(6), "picture": "8" * 64},
            {**row(7), "sound": "9" * 64},
            row(8),
        ],
    }
    for f in range(1, 9):
        note = ledger.anchor(old, f, "Check the last sound sample here.", 1999)
        yield ledger.match(old, note, new)


def main():
    for item in examples():
        dest = item["revision"]
        print(
            item["original"]["frame"],
            item["status"],
            dest["frame"],
            dest["sample"],
            dest["count"],
            item["direct_reference"],
        )


if __name__ == "__main__":
    main()
