# audio.h: the soundtrack

Namespace `lk::audio`; the examples use `namespace au = lk::audio;`. Needs `anim.h` and `scene.h`.

## What it is for

It computes every sample of a film's sound: synthesis, effects, seventeen voices for sound
design, music helpers tied to the frame rate, a mixer with reverb, ducking and a mastering chain,
a loudness meter to ITU-R BS.1770, and WAV files. Everything is stereo float at 48 kHz, and a seed
decides every random choice, so the same program writes the same bytes. Do not use it for
recorded sound or speech: it reads a WAV but cannot resample, shift or stretch one.

## Quick start: a score on the frame

```cpp
#include "kit/kit.h"
namespace au = lk::audio;

int main(int argc, char** argv) {
  lk::Film film("score-demo", 320, 180, 24);
  film.build = [](lk::Scene& s) {
    s.add("ground", lk::shape::plane(40, 40), lk::Material::diffuse(lk::Vec3(0.45f)));
    s.add_light(lk::Light::sun(lk::Vec3(-0.4f, -1.0f, -0.5f), lk::Vec3(1), 3.0f));
  };
  auto still = [](const lk::FrameCtx&, lk::Scene&, lk::Camera&) {};
  film.shot("approach", 2.0, still);
  film.shot("hit", 1.5, still);
  film.shot("after", 2.5, still);

  // Called once, after the last shot is rendered and the shots are laid out.
  film.score = [&film](const std::string& wav) {
    const double fps = film.fps, total = film.total_frames() / fps;
    auto at = [fps](int frame) { return frame / fps; };  // film frame to seconds
    const int cut = film.shots[1].start;                 // first frame of "hit": 48

    au::Mixer mix(total);                                // exactly as long as the picture
    mix.add("air", au::wind(total, 340, 0.4f, 1), 0, -14);
    mix.add("air", au::drone(total, 55, 0.3f, 2), 0, -10);
    const double rise = 1.5;
    mix.add("fx", au::riser(rise, 110, 0.6f, 3), at(cut) - rise, -8);  // ends on the cut
    mix.add("hit", au::boom(2.5, 45, 0.5f, 4), at(cut), -3);           // starts on the cut
    mix.add("fx", au::impact(1.5, 300, 0.7f, 5, au::Solid::Metal), at(cut + 6), -9, 0.3f);

    au::Tempo tempo = au::Tempo::locked(120, fps);       // 12 frames to the beat
    tempo.offset = at(film.shots[2].start);              // beat 0 on the cut to "after"
    au::Pattern arp;
    arp.arp(0, 0.5, 8, au::chord(au::note_number("D4"), au::Chord::Minor), 0.8f);
    mix.add("music", au::sequence(arp, tempo, au::pluck), 0, -8);

    mix.send("fx", -12).send("hit", -16).send("music", -10);  // into the shared reverb
    mix.duck("air", "hit", 6);                                // the bed drops 6 dB under the hit
    mix.master.target_lufs = -14;                             // the default, with -1 dBTP
    mix.fade(0.02, 0.5);
    bool ok = mix.render(wav);
    std::printf("%s\n", mix.summary().c_str());
    return ok;
  };
  return lk::run(film, argc, argv);
}
```

`--mode preview` prints `-14.0 LUFS integrated, -13.0 LUFS short-term max, -1.07 dBTP, gain +7.6
dB, limiter 4.7 dB`, and the film file carries a 6.000 s AAC track under its 144 frames.

What keeps a cue on its frame:

- Frame `n` is at `n / fps` seconds. A shot's first frame is `film.shots[i].start`, valid inside
  `film.score` or after `film.layout()`; before that `total_frames()` is 0.
- `add(track, buffer, at_seconds, gain_db = 0, pan = 0)` rounds to the nearest sample. A tick
  added at frame 37 started within one sample of that frame at 24, 25, 30, 23.976 and 60 fps.
- A hit starts at its time. A `riser` stops dead at its end, so add it at `t - dur`. A `whoosh`
  peaks about 0.6 of the way through. A `pad` swells late.
- `sequence` and `place_events` return buffers already in film time: add them at 0.

## Voices

Each voice is a `VoiceFn`: `au::Buffer voice(double dur, float hz, float bright, uint32_t seed)`,
with `bright` from 0 to 1. It comes back faded at both ends, without DC, at peak 0.8 whatever
the settings. RMS level at that peak spans 22 dB from `sub_drop` to `tick`, so set levels with
`gain_db` and measure.

| Voice | Sound and shape | `hz` | `bright` |
|---|---|---|---|
| `impact` | struck `Solid::Wood`, `Metal`, `Stone` or `Glass`, a fifth argument; returns at most 0.47, 3.78, 0.20 and 1.60 s | lowest mode: 90-400, 150-1200, 200-600, 900-4000 | hardness of the contact |
| `boom` | low hit under a title or explosion | where the sub lands, 35-60 | crack on top |
| `sub_drop` | sine falling to a third of `hz`; mono | start pitch, 90 | harmonics for small speakers |
| `whoosh` | pass-by, one side to the other; the seed picks the direction | band, 300-600 | height of the sweep |
| `riser` | tension that grows and stops dead | start pitch, 110; it climbs an octave | height of the sweep |
| `drone` | dark held tone; fades over a quarter of `dur` each end | root, 40-110 | filter opening |
| `pad` | soft chord note; attack up to 0.9 s | note | filter opening |
| `pluck` | plucked string that dies over `dur` | note | harder pick |
| `bell` | bell whose hum lasts `dur` | pitch heard | weight of high partials |
| `rumble` | ground shaking | sub tone, 30-60 | more roar |
| `wind` | gusts | lowest band, 250-500 | whistle |
| `rain` | hiss, patter and drops | drop pitch, 1000 neutral | heaviness |
| `water` | stream of bubbles | pitch, 1000 neutral | liveliness |
| `tick` | clock or switch, 0.02 to 0.15 s, peak 0.6 | lowest mode, 1500-4000 | click |

`au::impact_of(au::Solid::Metal)` gives `impact` the shape of a `VoiceFn`.

## The rest of the interface

- **Buffers.** `Buffer` holds `l`, `r`: `Buffer::seconds(s)`, `Buffer::from_mono(mono, pan)`,
  `mix(src, at_seconds, gain, pan)`, `gain_db(db)`, `peak()`, `rms()`, `dc()`, `duration()`.
  `Mono` is `std::vector<float>`. `fade_in`, `fade_out`, `fade_edges`, `stereo_width`.
- **Files.** `write_wav(path, buffer, bits = 24)` (16, 24 or 32 float), `read_wav(path, buffer)`.
- **Sources.** `sine`, `saw`, `square`, `triangle(hz, seconds)`; `Osc::tick(hz)` for a changing
  pitch; `white_noise`, `pink_noise`, `brown_noise(seconds, seed)`.
- **Shaping.** `Adsr(attack, decay, sustain, release).apply(buffer, held_seconds)`;
  `Biquad::lowpass`, `highpass`, `bandpass`, `notch`, `peaking`, `low_shelf`, `high_shelf` with
  `filter(buffer, biquad)`; `Svf` for swept filters.
- **Effects.** `delay(in, DelayParams)` and `reverb(in, ReverbParams)` return longer buffers
  (reverb: the wet signal alone); `chorus`, `saturation(b, drive_db)`,
  `compress(b, CompressorParams, key)` and `limit(b, ceiling_db)` work in place.
- **Music.** `note_number("F#3")`, `midi_hz`, `degree(root, Scale::Minor, n)`,
  `chord(root, Chord::Min7, inversion)`, `scale_chord(root, scale, degree, count)`.
  `Tempo(bpm, fps)`, `Tempo::locked(bpm, fps)`, `time(beat)`, `frame(beat)`, `snap_frame(f)`,
  `grid_frames(total, beats)`. `Pattern`: `note`, `chord`, `arp`, `repeat`, `transpose`.
  `sequence(pattern, tempo, voice, SeqParams)`.
- **Mixer.** `Mixer(seconds)`, `add`, `gain(track, db)`, `send(track, db)`,
  `duck(track, by, depth_db = 6, threshold_db = -30)`, `fade(in, out)`, `mixdown()`,
  `render(path)`, `summary()`, `report`. `mix.reverb` is a `ReverbParams` (`decay` 2.2 s, `size` 1:
  0.5 a room, 1.6 a cathedral). `mix.master` is a `MasterParams`: `highpass_hz` 25, `compress`
  false, `normalize` true, `target_lufs` -14, `ceiling_db` -1, `max_gain_db` 30.
- **Loudness.** `measure_loudness(buffer)` gives `integrated`, `short_term_max`, `momentary_max`
  (LUFS), `range` (LU), `true_peak_db`, `sample_peak_db`. `master(buffer, MasterParams)`.
- **Events.** `place_events(events, Listener(cam), EventParams, seconds)`.

## Checking a mix without hearing it

```bash
ffmpeg -hide_banner -nostats -i mix.wav -af ebur128=peak=true -f null - 2>&1 | tail -12
ffmpeg -y -i mix.wav -lavfi showspectrumpic=s=1024x480 spec.png
ffmpeg -y -i mix.wav -lavfi showspectrumpic=s=1024x480:fscale=log spec-log.png
python3 films/tools/sound.py film.mp4 --target-lufs -14 --picture sound.png
```

The first prints integrated loudness (`I:`), range and true peak; they should agree with
`mix.summary()`. In the pictures time runs left to right; put `-ss 1.5 -t 1` before `-i` to
spread one second across the picture. A vertical line is an onset: check that it stands at its
frame's time. Stacked horizontal lines are a pitched sound, a rising curve is a `riser`, haze is
noise. A boom or rumble shows clearly only with `fscale=log`. The picture from `sound.py` draws
every cut and shot name over the spectrogram, so a cue meant for a cut must touch its line. The
tool fails on clipping, DC, silence or a missed target, and lists the loudest moments to the
nearest 0.1 s: it put the hit of frame 48 at frame 50.

## Recipes

A voice of your own, and events heard from the camera:

```cpp
static au::Buffer blip(double dur, float hz, float bright, uint32_t) {
  au::Mono m = au::square(hz, dur);
  au::Biquad lp = au::Biquad::lowpass(400 + 6000 * bright);
  lp.run(m);
  au::Adsr(0.002, 0.08, 0.3, 0.1).apply(m, dur - 0.1);  // attack, decay, sustain level, release
  au::Buffer b = au::Buffer::from_mono(m);
  b.gain_db(-6);
  return b;
}

static au::Buffer collisions(const lk::Camera& cam, double seconds) {
  std::vector<au::Event> hits;  // film seconds, strength, world position
  for (int k = 0; k < 6; ++k) {
    float strength = 8.0f * std::pow(0.6f, (float)k);
    hits.push_back(au::Event(0.5 + 0.4 * k, strength, lk::Vec3(-3.0f + k, 0.2f, -4.0f)));
  }
  au::EventParams ep;
  ep.voice = au::impact_of(au::Solid::Stone);
  ep.hz = 400;
  ep.ref_strength = 8.0f;  // the strength that plays at full level
  return au::place_events(hits, au::Listener(cam), ep, seconds);
}
```

## Speed

Measured once on a shared four-core machine, `-O2`. Voices run from 20 times real time (`water`)
through 50 to 70 (`pad`, `drone`, `riser`) to several hundred for the rest. Reverb 77 times, the
master chain 121 times. A 10 s mix of two tracks with reverb took 0.25 s.

## Limits and traps

- **Normalising makes every mix as loud as the target.** A wind bed added at -30 dB was raised
  29.9 dB. For a quiet film lower `target_lufs` or set `normalize` to false.
- **`Mixer(seconds)` cuts at that length**, reverb tails included. `Mixer(0)` grows to fit: a 2 s
  boom at 1 s gave 5.8 s.
- **A failed score does not fail the run.** The film is left silent with one warning and exit
  code 0. Guide mode, `--no-audio`, `--frame`, `--stills` and a run that leaves shots unrendered
  never call `film.score`.
- **The encoder adds to the peaks.** The film file carries AAC. A dense mix mastered to the
  default ceiling (-1.07 dBTP in the log, limiter at 5.7 dB) read -0.9 dBTP in the finished file,
  over the limit of -1 that `tools/review.py` holds a film to; three sparser films read -1.0 to
  -1.1. Where the limiter works hard, set `mix.master.ceiling_db = -1.5f`: that file read -1.4.
- A mix under 0.4 s has no integrated loudness and is not normalised.
- `read_wav` reports the file's rate and converts nothing: a 44.1 kHz file plays fast.
- `sequence` gives every note the same seed unless `SeqParams::vary` is set, and lets each note
  ring `release` (0.3 s) past its length.
- A `Tempo` that is not frame-locked drifts off the frames; use `Tempo::locked`.
- Every `mixdown()` and `render()` runs the reverb and the master chain again.
