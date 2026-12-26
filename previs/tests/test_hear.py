"""What the listening program says about sounds that everybody would name alike.

The model is never fetched by a test: without its file in the cache these tests are skipped.
"""

import json
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "finish"))
import hear
import media
import sound

RATE = sound.RATE


@pytest.fixture(scope="module")
def three(tmp_path_factory):
    """Two seconds each of a tone, a hiss and nothing."""
    time = np.arange(2 * RATE) / RATE
    noise = np.random.default_rng(1).standard_normal(2 * RATE) * 0.1
    track = np.concatenate([0.1 * np.sin(2 * np.pi * 440 * time), noise, np.zeros(2 * RATE)])
    path = tmp_path_factory.mktemp("sound") / "three.wav"
    command = [*media.FFMPEG, "-f", "f32le", "-ar", str(RATE), "-ac", "1", "-i", "-", str(path)]
    media.subprocess.run(command, input=track.astype(np.float32).tobytes(), check=True)
    return path


def test_the_lower_rate_keeps_low_tones_and_drops_what_it_cannot_hold():
    time = np.arange(RATE) / RATE
    for tone, left in ((1000, 1.0), (12000, 0.0)):
        wave = np.sin(2 * np.pi * tone * time).astype(np.float32)
        low = hear.deeper(np.stack([wave, wave], 1))
        assert len(low) == RATE // 3
        assert np.sqrt((low[100:-100] ** 2).mean() * 2) == pytest.approx(left, abs=0.02)


def test_it_names_a_tone_a_hiss_and_silence(three, capsys):
    pytest.importorskip("ai_edge_litert")
    if not hear.YAMNET.file.exists():
        pytest.skip("YAMNet is not in the cache")
    assert hear.main([str(three), "--every", "0.5", "--json"]) == 0
    found = {m["at"]: m["sounds"] for m in json.loads(capsys.readouterr().out)}
    assert next(iter(found[0.5])) == "Sine wave"
    assert {"White noise", "Noise", "Static"} & set(found[2.5]) or {"Noise"} & set(found[3.0])
    assert next(iter(found[4.5])) == "Silence"
    assert hear.main([str(three), "--from", "4", "--to", "5.5"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert [line.split()[:2] for line in lines] == [["4.00", "Silence"], ["5.00", "Silence"]]


def test_a_missing_file_is_named(tmp_path, capsys):
    assert hear.main([str(tmp_path / "none.wav")]) == media.EXIT_ERROR
    assert "no such file" in capsys.readouterr().err
