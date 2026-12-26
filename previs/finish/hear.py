"""What a program hears in a sound, for whoever cannot listen to it.

    python previs/finish/hear.py whistle.mp3
    python previs/finish/hear.py film.mp4 --from 22 --to 28 --every 0.5

YAMNet names 521 everyday sounds and says how sure it is of each, from 0 to 1. A film needs exactly
that of an effect: a train's whistle that it takes for a siren is likely to be a siren to an audience
too. Try every effect alone first, then the finished mix. What it still names there, an audience can
make out. Where it only says "Music", the music covers the rest.

It does not say whether a sound is good, on time or too loud. Under 0.1 it is guessing. It takes
drums for explosions, and a single step for a thump. Speech needs a speech recogniser.

One package more than the other tools: pip install ai-edge-litert
"""

from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path

import media
import numpy as np
import sound

# Apache 2.0, Google. The names of the sounds are packed inside the model's file.
YAMNET = media.Weights(
    "yamnet.tflite",
    "https://storage.googleapis.com/mediapipe-models/audio_classifier/yamnet/float32/1/yamnet.tflite",
    "4d8b4a53282dc83ef04e3e7dbc4fbc98082e34e44ed798e16c3a0cdd4c584faf", "Apache 2.0")
RATE = 16000


def deeper(track: np.ndarray) -> np.ndarray:
    """One channel at a third of the rate, without what that rate cannot hold."""
    wave = np.sinc(np.arange(-48, 49) / 3 * 0.92) * np.hamming(97)
    return np.convolve(track.mean(1), wave / wave.sum(), "same")[::3].astype(np.float32)


def hear(track: np.ndarray, start: float = 0, end: float | None = None, every: float = 1.0,
         top: int = 5) -> list[dict]:
    """The likeliest names for each moment of a sound. The model looks at one second at a time."""
    try:
        from ai_edge_litert.interpreter import Interpreter
    except ImportError as error:
        raise media.ToolError("one package is missing: pip install ai-edge-litert") from error
    path = YAMNET.path()
    with zipfile.ZipFile(path) as packed:
        names = packed.read("yamnet_label_list.txt").decode().split("\n")
    model = Interpreter(model_path=str(path))
    model.allocate_tensors()
    takes, gives = model.get_input_details()[0], model.get_output_details()[0]
    window = int(np.prod(takes["shape"]))
    end = min(end or np.inf, len(track) / sound.RATE)
    heard = deeper(track[round(start * sound.RATE):round(end * sound.RATE)])
    heard = heard / max(1e-4, float(np.abs(heard).max(initial=0)))
    found = []
    for second in np.arange(0, max(0.1, end - start - 0.4), every):
        part = heard[round(second * RATE):][:window]
        model.set_tensor(takes["index"], np.pad(part, (0, window - len(part))).reshape(takes["shape"]))
        model.invoke()
        sure = model.get_tensor(gives["index"]).reshape(-1)
        best = np.argsort(-sure)[:top]
        found.append({"at": round(float(start + second), 3),
                      "sounds": {names[n].strip(): round(float(sure[n]), 2) for n in best}})
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument("file", type=Path, help="a sound, or a film")
    parser.add_argument("--from", dest="start", type=float, default=0, help="seconds")
    parser.add_argument("--to", dest="end", type=float, help="seconds")
    parser.add_argument("--every", type=float, default=1.0, help="seconds from one answer to the next")
    parser.add_argument("--top", type=int, default=5, help="how many names for each moment")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        found = hear(sound.read(args.file), args.start, args.end, args.every, args.top)
    except media.ToolError as error:
        print(f"hear: {error}", file=sys.stderr)
        return media.EXIT_ERROR
    if args.json:
        print(json.dumps(found, indent=1))
        return 0
    for moment in found:
        names = [f"{name} {sure:.2f}" for name, sure in moment["sounds"].items() if sure >= 0.05]
        print(f"{moment['at']:7.2f}  {', '.join(names) or 'nothing it knows'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
