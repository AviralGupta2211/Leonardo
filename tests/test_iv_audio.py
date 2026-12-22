"""Check the delivered PCM with no audio device, external assets or codecs."""

import json
import unittest
import wave
from array import array
from pathlib import Path
from tempfile import TemporaryDirectory

from experiments.iv_audio import detect_cue, render_audio


def _read(path):
    with wave.open(str(path), "rb") as wav:
        params = wav.getparams()
        pcm = array("h", wav.readframes(wav.getnframes()))
    return params, pcm


class AudioTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory())) / "audio"

    def test_editable_stems_reconstruct_mix_exactly(self):
        info = render_audio(self.folder)
        self.assertEqual(json.loads(json.dumps(info, allow_nan=False)), info)
        self.assertEqual(info["cue_sample"], 96_000)
        self.assertEqual(info["mix"], "mix.wav")
        self.assertCountEqual(
            info["stems"], ["click.wav", "pulse.wav", "ring.wav", "air.wav", "escapement.wav"]
        )
        tracks = {}
        for name in [info["mix"], *info["stems"]]:
            params, pcm = _read(self.folder / name)
            tracks[name] = pcm
            with self.subTest(track=name):
                self.assertEqual(params[:5], (2, 2, 48_000, 192_000, "NONE"))
                self.assertEqual(len(pcm), 384_000)
                self.assertTrue(0 < max(map(abs, pcm)) < 30_000)
                for channel in (pcm[::2], pcm[1::2]):
                    self.assertLess(abs(sum(channel)) / len(channel), 0.5)
                    self.assertFalse(any(channel[:480]) or any(channel[-480:]))

        mix = tracks.pop("mix.wav")
        self.assertNotEqual(mix[::2], mix[1::2])
        self.assertEqual(mix, array("h", map(sum, zip(*tracks.values(), strict=True))))

    def test_single_dry_attack_and_soft_surrounding_motion(self):
        render_audio(self.folder)
        cue = 96_000
        _, click = _read(self.folder / "click.wav")
        self.assertFalse(any(click[: 2 * cue]))
        self.assertFalse(any(click[2 * (cue + 1920) :]))
        self.assertEqual(detect_cue(self.folder / "click.wav"), cue)
        for name in ("pulse.wav", "ring.wav", "air.wav"):
            with self.subTest(track=name), self.assertRaisesRegex(ValueError, "click"):
                detect_cue(self.folder / name)

        _, mix = _read(self.folder / "mix.wav")
        for channel in (mix[::2], mix[1::2]):
            # All large edges belong to the first 10 ms of a single impact.
            edges = [i for i in range(1, len(channel)) if abs(channel[i] - channel[i - 1]) > 2500]
            self.assertEqual(edges[0], cue)
            self.assertLess(edges[-1], cue + 480)
            # Compare 100 ms windows on the approach and the decaying tail.
            energy = []
            for offset in (-10, -3, 0, 6, 14):
                start = cue + offset * 4800
                energy.append(sum(x * x for x in channel[start : start + 4800]))
            early, approach, impact, ring, tail = energy
            self.assertTrue(0 < early < approach < impact)
            self.assertTrue(impact > ring > tail > 0)

    def test_move_and_undo_keep_all_samples_aligned(self):
        def section(path, cue):
            with wave.open(str(path), "rb") as track:
                track.setpos(cue - 64_000)
                return track.readframes(144_000)

        original = render_audio(self.folder)
        saved = {path: path.read_bytes() for path in self.folder.glob("*.wav")}
        sections = {path: section(path, 96_000) for path in saved}
        for cue in (64_000, 81_357, 112_000):
            info = render_audio(str(self.folder), cue)
            self.assertEqual(info["cue_sample"], cue)
            self.assertEqual(detect_cue(str(self.folder / "mix.wav")), cue)
            for path, expected in sections.items():
                # Compare PCM at equal offsets from contact, including both fades.
                self.assertEqual(section(path, cue), expected)
        self.assertEqual(render_audio(self.folder), original)
        for path, wav in saved.items():
            self.assertEqual(path.read_bytes(), wav)

    def test_detector_follows_reversed_pcm_under_an_unrelated_filename(self):
        render_audio(self.folder, 64_000)
        with wave.open(str(self.folder / "mix.wav"), "rb") as source:
            params = source.getparams()
            frames = array("I", source.readframes(params.nframes))
        frames.reverse()  # reverse whole stereo frames, keeping channel order
        path = self.folder / "reversed.wav"
        with wave.open(str(path), "wb") as out:
            out.setparams(params)
            out.writeframes(frames.tobytes())
        self.assertLess(abs(detect_cue(path) - (191_999 - 64_000)), 48_000 // 24)

    def test_invalid_contact_rejected_before_writing(self):
        for cue in (63_999, 112_001, 96_000.0, "96000", True, None):
            with self.subTest(cue=cue), self.assertRaisesRegex(ValueError, "cue_sample"):
                render_audio(self.folder, cue)
        self.assertFalse(self.folder.exists())

    def test_detector_rejects_silence_and_wrong_format(self):
        path = self.folder.parent / "silence.wav"
        for channels, message in ((2, "click"), (1, "stereo")):
            with wave.open(str(path), "wb") as out:
                out.setparams((channels, 2, 48_000, 4800, "NONE", "not compressed"))
                out.writeframes(bytes(4800 * channels * 2))
            with self.assertRaisesRegex(ValueError, message):
                detect_cue(path)
