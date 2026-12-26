// Checks for audio.h. Prints one line per check and returns non-zero if any fails.
// Run from the repository root. `audio_test --demo out.wav` renders the 12-second demo cue instead.
#include "kit/audio.h"
#include "kit/film.h"

#include <cstdio>

namespace au = lk::audio;

static int failures = 0;

static void check(bool ok, const std::string& what) {
  std::printf("%s  %s\n", ok ? "ok  " : "FAIL", what.c_str());
  if (!ok) ++failures;
}

// Amplitude of the component at `hz` in x[from, from + n), by correlating with a sine and a cosine.
static double tone_amp(const au::Mono& x, double hz, size_t from, size_t n) {
  double s = 0, c = 0;
  for (size_t i = 0; i < n; ++i) {
    double w = au::TAU_D * hz * (double)i / au::RATE_D;
    s += x[from + i] * std::sin(w);
    c += x[from + i] * std::cos(w);
  }
  return 2.0 * std::sqrt(s * s + c * c) / (double)n;
}
static double energy(const au::Mono& x, size_t from = 0, size_t n = 0) {
  double e = 0;
  if (n == 0) n = x.size() - from;
  for (size_t i = from; i < from + n; ++i) e += (double)x[i] * x[i];
  return e / (double)n;
}
// Mean power of one second of an oscillator that is not in its harmonics: what aliasing put there.
// The first quarter second is skipped so the oscillator's start is not counted.
static double alias_power(au::Wave w, double hz, bool band_limited) {
  au::Mono x = au::oscillator(w, hz, 1.25, 0.0, band_limited);
  double harm = 0;
  for (int k = 1; k * hz < 24000.0; ++k) harm += 0.5 * lk::sqr(tone_amp(x, k * hz, 12000, 48000));
  return std::max(0.0, energy(x, 12000, 48000) - harm);
}
// Gain of a filter at a frequency, measured by running a sine through it.
static double measured_gain(au::Biquad f, double hz) {
  au::Mono x = au::sine(hz, 1.5);
  f.reset();
  f.run(x);
  return tone_amp(x, hz, 24000, 48000);
}
// Gain of the analogue prototype each cookbook filter is the bilinear transform of, at digital
// frequency hz. s = j * tan(pi f / fs) / tan(pi f0 / fs).
static double prototype_gain(au::Biquad::Kind kind, double f0, double q, double gain_db, double hz) {
  double W = std::tan(au::PI_D * hz / au::RATE_D) / std::tan(au::PI_D * f0 / au::RATE_D), A = std::pow(10.0, gain_db / 40.0), rA = std::sqrt(A);
  auto mag = [&](double n2, double n1, double n0, double d2, double d1, double d0) {  // |(n2 s^2 + n1 s + n0) / (d2 s^2 + d1 s + d0)|
    double nr = n0 - n2 * W * W, ni = n1 * W, dr = d0 - d2 * W * W, di = d1 * W;
    return std::sqrt((nr * nr + ni * ni) / (dr * dr + di * di));
  };
  switch (kind) {
    case au::Biquad::LP: return mag(0, 0, 1, 1, 1 / q, 1);
    case au::Biquad::HP: return mag(1, 0, 0, 1, 1 / q, 1);
    case au::Biquad::BP: return mag(0, 1 / q, 0, 1, 1 / q, 1);
    case au::Biquad::Notch: return mag(1, 0, 1, 1, 1 / q, 1);
    case au::Biquad::AllPass: return 1.0;
    case au::Biquad::Peak: return mag(1, A / q, 1, 1, 1 / (A * q), 1);
    case au::Biquad::LowShelf: return A * mag(1, rA / q, A, A, rA / q, 1);
    case au::Biquad::HighShelf: return A * mag(A, rA / q, 1, 1, rA / q, A);
  }
  return 0;
}
// True peak by the 48-tap interpolator printed in BS.1770 Annex 2: an independent second opinion.
static double annex2_true_peak_db(const au::Buffer& b) {
  static const double ph[4][12] = {
      {0.0017089843750, 0.0109863281250, -0.0196533203125, 0.0332031250000, -0.0594482421875, 0.1373291015625, 0.9721679687500, -0.1022949218750,
       0.0476074218750, -0.0266113281250, 0.0148925781250, -0.0083007812500},
      {-0.0291748046875, 0.0292968750000, -0.0517578125000, 0.0891113281250, -0.1665039062500, 0.4650878906250, 0.7797851562500, -0.2003173828125,
       0.1015625000000, -0.0582275390625, 0.0330810546875, -0.0189208984375},
      {-0.0189208984375, 0.0330810546875, -0.0582275390625, 0.1015625000000, -0.2003173828125, 0.7797851562500, 0.4650878906250, -0.1665039062500,
       0.0891113281250, -0.0517578125000, 0.0292968750000, -0.0291748046875},
      {-0.0083007812500, 0.0148925781250, -0.0266113281250, 0.0476074218750, -0.1022949218750, 0.9721679687500, 0.1373291015625, -0.0594482421875,
       0.0332031250000, -0.0196533203125, 0.0109863281250, 0.0017089843750}};
  double m = 0;
  for (int ch = 0; ch < 2; ++ch) {
    const std::vector<float>& x = ch ? b.r : b.l;
    for (size_t i = 11; i < x.size(); ++i)
      for (int p = 0; p < 4; ++p) {
        double acc = 0;
        for (int k = 0; k < 12; ++k) acc += ph[p][k] * x[i - (size_t)k];
        m = std::max(m, std::fabs(acc));
      }
  }
  return 20.0 * std::log10(std::max(1e-12, m));
}
// Seconds for the tail of an impulse response to fall 60 dB, from the slope between -5 and -35 dB
// of its backward-integrated energy (Schroeder's method).
static double decay_time(const au::Buffer& ir) {
  std::vector<double> e(ir.size() + 1, 0.0);
  for (size_t i = ir.size(); i-- > 0;) e[i] = e[i + 1] + (double)ir.l[i] * ir.l[i] + (double)ir.r[i] * ir.r[i];
  double t5 = -1, t35 = -1;
  for (size_t i = 0; i < ir.size(); ++i) {
    double db = 10.0 * std::log10(std::max(1e-30, e[i] / e[0]));
    if (t5 < 0 && db <= -5) t5 = (double)i / au::RATE_D;
    if (t35 < 0 && db <= -35) { t35 = (double)i / au::RATE_D; break; }
  }
  return 2.0 * (t35 - t5);
}
// Seconds until a sound has given out 99.9% of its energy: how long it rings.
static double ring_time(const au::Buffer& b) {
  double total = 0, acc = 0;
  for (size_t i = 0; i < b.size(); ++i) total += (double)b.l[i] * b.l[i] + (double)b.r[i] * b.r[i];
  for (size_t i = 0; i < b.size(); ++i) {
    acc += (double)b.l[i] * b.l[i] + (double)b.r[i] * b.r[i];
    if (acc >= 0.999 * total) return (double)i / au::RATE_D;
  }
  return b.duration();
}
// Power above 3 kHz as a fraction of the whole: a simple measure of brightness.
static double high_fraction(au::Buffer b) {
  double all = b.rms();
  au::filter(b, au::Biquad::highpass(3000));
  double hi = b.rms();
  return all > 0 ? (hi * hi) / (all * all) : 0;
}
static double band_db(const au::Mono& x, double hz) {
  au::Mono y = x;
  au::Biquad f = au::Biquad::bandpass(hz, 1.0);
  f.run(y);
  return 10.0 * std::log10(energy(y));
}

// A four-second mix with music and effects: the test programme for loudness, the master chain and
// repeatability.
static au::Buffer test_mix(uint32_t seed, au::MasterReport* rep = nullptr) {
  au::Mixer mix(4.0);
  au::Tempo tempo(120, 24);
  au::Pattern chords, arp;
  chords.chord(0, 8, au::chord(au::note_number("D3"), au::Chord::Min7), 0.7f);
  arp.arp(0, 0.5, 16, au::chord(au::note_number("D4"), au::Chord::Minor, 1), 0.8f);
  au::SeqParams sp;
  sp.seed = seed;
  mix.add("music", au::sequence(chords, tempo, au::pad, sp), 0, -8);
  mix.add("music", au::sequence(arp, tempo, au::pluck, sp), 0, -6);
  mix.add("fx", au::boom(2.5, 45, 0.5f, seed), 1.0, -2);
  mix.add("fx", au::impact(1.5, 320, 0.7f, seed + 1, au::Solid::Metal), 1.0, -8, 0.3f);
  mix.add("fx", au::whoosh(0.9, 440, 0.6f, seed + 2), 0.1, -9);
  mix.send("music", -14).send("fx", -10);
  au::Buffer out = mix.mixdown();
  if (rep) *rep = mix.report;
  return out;
}

// The demo cue: twelve seconds at 120 BPM and 24 fps, so every beat is 12 frames.
static au::Buffer demo_mix(uint32_t seed, au::Mixer* keep = nullptr) {
  au::Mixer mix(12.0);
  au::Tempo tempo(120, 24);
  const int D = au::note_number("D3");
  au::SeqParams sp;
  sp.seed = seed;
  // Music: a pad on Dm, Bb, Gm and A, a plucked arpeggio from the second bar, bells from the third.
  au::Pattern chords, arp, bells;
  chords.chord(0, 8, au::scale_chord(D, au::Scale::Minor, 0, 4), 0.7f);
  chords.chord(8, 8, au::scale_chord(D, au::Scale::Minor, 5 - 7, 4), 0.7f);
  chords.chord(16, 4, au::scale_chord(D, au::Scale::Minor, 3, 3), 0.7f);
  chords.chord(20, 4, au::chord(D + 7, au::Chord::Major), 0.75f);
  arp.arp(4, 0.5, 8, au::scale_chord(D + 12, au::Scale::Minor, 0, 4), 0.8f, 1.5);
  arp.arp(8, 0.5, 16, au::scale_chord(D + 12, au::Scale::Minor, 5 - 7, 4), 0.8f, 1.5);
  arp.arp(16, 0.5, 8, au::scale_chord(D + 12, au::Scale::Minor, 3, 3), 0.85f, 1.5);
  arp.arp(20, 0.5, 8, au::chord(D + 19, au::Chord::Major), 0.9f, 1.5);
  bells.note(8, 4, D + 24, 0.8f).note(12, 4, D + 29, 0.7f).note(16, 4, D + 27, 0.75f).note(20, 4, D + 25, 0.8f);
  mix.add("pad", au::sequence(chords, tempo, au::pad, sp), 0, -10);
  mix.add("pluck", au::sequence(arp, tempo, au::pluck, sp), 0, -9);
  au::SeqParams bp = sp;
  bp.release = 2.0; bp.bright = 0.45f;
  mix.add("bell", au::sequence(bells, tempo, au::bell, bp), 0, -13);
  mix.add("drone", au::drone(12.0, (float)au::midi_hz(D - 12), 0.35f, seed + 3), 0, -12);
  // Atmosphere.
  mix.add("air", au::wind(12.0, 340, 0.5f, seed + 4), 0, -17);
  mix.add("air", au::rumble(4.4, 42, 0.4f, seed + 5), 0, -11);
  mix.add("air", au::rain(4.5, 1000, 0.5f, seed + 6), 7.5, -16);
  mix.add("air", au::water(3.0, 1000, 0.5f, seed + 7), 5.0, -19, -0.3f);
  // Effects, each on a beat: a riser into the hit on beat 8 (frame 96), ticks, a pass-by, the last hit on beat 20.
  mix.add("fx", au::riser(2.0, 110, 0.6f, seed + 8), tempo.time(4), -9);
  mix.add("hit", au::boom(3.5, 44, 0.55f, seed + 9), tempo.time(8), -3);
  mix.add("hit", au::sub_drop(2.5, 95, 0.3f, seed + 10), tempo.time(8), -8);
  mix.add("fx", au::impact(3.0, 220, 0.75f, seed + 11, au::Solid::Metal), tempo.time(8), -9, 0.25f);
  mix.add("fx", au::whoosh(1.2, 420, 0.65f, seed + 12), tempo.time(11), -9);
  for (int k = 0; k < 4; ++k) mix.add("fx", au::tick(0.06, 2600, 0.6f, seed + 20), tempo.time(12 + k), -14, k % 2 ? 0.3f : -0.3f);
  mix.add("fx", au::impact(1.0, 2100, 0.8f, seed + 13, au::Solid::Glass), tempo.time(18), -13, -0.4f);
  mix.add("hit", au::boom(2.0, 50, 0.4f, seed + 14), tempo.time(20), -5);
  mix.add("fx", au::impact(0.5, 420, 0.6f, seed + 15, au::Solid::Stone), tempo.time(20), -10, 0.2f);
  // A wooden block bouncing across the room from left to right, as a simulation would report it.
  std::vector<au::Event> bounces;
  double t = tempo.time(13);
  float strength = 1.0f;
  for (int k = 0; k < 7; ++k) {
    bounces.push_back(au::Event{t, strength, lk::Vec3(-4.0f + 1.3f * k, 0.2f, -5.0f)});
    t += 0.42 * std::pow(0.8, k);
    strength *= 0.62f;
  }
  au::EventParams ep;
  ep.hz = 190; ep.dur = 0.5; ep.seed = seed;
  mix.add("fx", au::place_events(bounces, au::Listener(), ep), 0, -8);
  mix.send("pad", -14).send("pluck", -11).send("bell", -8).send("fx", -11).send("hit", -16);
  mix.duck("pad", "hit", 4).duck("drone", "hit", 5);
  mix.reverb.decay = 2.4f;
  mix.fade(0.02, 1.2);
  au::Buffer out = mix.mixdown();
  if (keep) *keep = mix;
  return out;
}

// What ffmpeg's ebur128 filter says about a file. Returns false if it could not be read.
static bool ffmpeg_loudness(const std::string& wav, double& integrated, double& peak) {
  std::string cmd = "ffmpeg -hide_banner -nostats -i " + lk::sh(wav) + " -af ebur128=peak=true -f null - 2>&1";
  FILE* p = LK_POPEN(cmd.c_str(), "r");
  if (!p) return false;
  std::string text;
  char buf[4096];
  size_t k;
  while ((k = std::fread(buf, 1, sizeof(buf), p)) > 0) text.append(buf, k);
  LK_PCLOSE(p);
  size_t s = text.rfind("Summary:");
  if (s == std::string::npos) return false;
  size_t i = text.find("I:", s), pk = text.find("Peak:", s);
  if (i == std::string::npos || pk == std::string::npos) return false;
  integrated = std::atof(text.c_str() + i + 2);
  peak = std::atof(text.c_str() + pk + 5);
  return true;
}

int main(int argc, char** argv) {
  lk::set_threads(2);
  if (argc >= 3 && std::string(argv[1]) == "--demo") {
    lk::make_dirs(lk::dir_of(argv[2]));
    au::Mixer mix;
    lk::Timer timer;
    au::Buffer out = demo_mix(argc >= 4 ? (uint32_t)std::atoi(argv[3]) : 1u, &mix);
    double secs = timer.seconds();
    bool ok = au::write_wav(argv[2], out, 24);
    std::printf("%s: %.2f s, %s\n", argv[2], out.duration(), mix.summary().c_str());
    std::printf("before mastering: %.1f LUFS; sample peak %.2f dBFS; DC %.6f; made in %.2f s\n", mix.report.before.integrated,
                mix.report.after.sample_peak_db, out.dc(), secs);
    return ok ? 0 : 1;
  }
  if (argc >= 3 && std::string(argv[1]) == "--voices") {
    // Every voice one after another with a gap between, unmastered, for looking at in a spectrogram.
    const au::VoiceFn fns[] = {au::impact_of(au::Solid::Wood), au::impact_of(au::Solid::Metal), au::impact_of(au::Solid::Stone), au::impact_of(au::Solid::Glass),
                               au::boom, au::sub_drop, au::whoosh, au::riser, au::drone, au::pad, au::pluck, au::bell, au::rumble, au::wind, au::rain, au::water, au::tick};
    const double durs[] = {1.0, 1.5, 1.0, 1.0, 1.5, 1.5, 1.0, 1.5, 2.0, 1.5, 1.0, 1.5, 1.5, 2.0, 1.5, 1.5, 0.5};
    const float hzs[] = {180, 300, 400, 2000, 45, 90, 440, 110, 55, 220, 220, 660, 40, 340, 1000, 1000, 2600};
    au::Buffer all;
    double at = 0;
    for (int k = 0; k < 17; ++k) {
      all.mix(fns[k](durs[k], hzs[k], 0.6f, 7), at);
      std::printf("%2d at %.2f s\n", k, at);
      at += durs[k] + 0.25;
    }
    return au::write_wav(argv[2], all, 24) ? 0 : 1;
  }
  const std::string dir = argc >= 2 ? argv[1] : "renders/_scratch/audio";
  lk::make_dirs(dir);

  // Sine level and frequency.
  {
    au::Mono s = au::sine(1000, 1.0);
    int crossings = 0;
    for (size_t i = 1; i < s.size(); ++i) crossings += s[i - 1] < 0 && s[i] >= 0;
    double rms = std::sqrt(energy(s));
    check(std::fabs(rms - 0.70710678) < 1e-4 && std::fabs(tone_amp(s, 1000, 0, s.size()) - 1.0) < 1e-4, lk::strf("a sine has amplitude 1 and RMS 0.7071 (%.5f)", rms));
    check(crossings == 1000 || crossings == 999, lk::strf("a 1000 Hz sine crosses zero upward 1000 times a second (%d)", crossings));
    check(tone_amp(s, 1000, 0, s.size()) > 100 * tone_amp(s, 1001, 0, s.size()), "its energy is at 1000 Hz and not at 1001 Hz");
  }

  // Biquads against the analogue transfer functions they come from.
  {
    struct Case { const char* name; au::Biquad::Kind kind; double f0, q, gain; };
    const Case cases[] = {{"low-pass", au::Biquad::LP, 1000, 0.7071, 0},     {"high-pass", au::Biquad::HP, 300, 1.3, 0},
                          {"band-pass", au::Biquad::BP, 2000, 2.0, 0},       {"notch", au::Biquad::Notch, 1000, 4.0, 0},
                          {"peaking", au::Biquad::Peak, 3000, 1.5, 6},       {"low shelf", au::Biquad::LowShelf, 200, 0.7071, -9},
                          {"high shelf", au::Biquad::HighShelf, 6000, 0.7071, 8}, {"all-pass", au::Biquad::AllPass, 1500, 0.9, 0}};
    const double freqs[] = {60, 250, 1000, 1100, 3000, 9000, 15000};
    for (const Case& c : cases) {
      double worst = 0;
      au::Biquad f = au::Biquad::design(c.kind, c.f0, c.q, c.gain);
      for (double hz : freqs) {
        double want = prototype_gain(c.kind, c.f0, c.q, c.gain, hz), got = measured_gain(f, hz);
        if (want < 1e-4 && got < 1e-4) continue;  // the bottom of the notch
        worst = std::max(worst, std::fabs(20.0 * std::log10(got / want)));
        worst = std::max(worst, std::fabs(20.0 * std::log10(f.magnitude(hz) / want)));
      }
      check(worst < 0.02, lk::strf("%s biquad matches its transfer function at 7 frequencies (worst %.4f dB)", c.name, worst));
    }
    au::Svf svf(1000, 0.7071);
    au::Mono lo = au::sine(4000, 1.5), mid = au::sine(1000, 1.5);
    for (float& v : lo) { svf.tick(v); v = (float)svf.low; }
    svf = au::Svf(1000, 0.7071);
    for (float& v : mid) { svf.tick(v); v = (float)svf.low; }
    double g4 = tone_amp(lo, 4000, 24000, 48000), g1 = tone_amp(mid, 1000, 24000, 48000);
    check(std::fabs(g1 - 0.7071) < 0.005 && std::fabs(g4 - prototype_gain(au::Biquad::LP, 1000, 0.7071, 0, 4000)) < 0.003,
          lk::strf("state-variable low-pass is -3 dB at its cut-off and matches the prototype two octaves up (%.4f, %.4f)", g1, g4));
    au::DcBlocker dc;
    double y = 0;
    for (int i = 0; i < 48000; ++i) y = dc.tick(1.0);
    check(std::fabs(y) < 1e-3, "DC blocker removes a constant");
  }

  // Band-limited oscillators against naive ones.
  {
    const au::Wave waves[] = {au::Wave::Saw, au::Wave::Square, au::Wave::Triangle};
    const char* names[] = {"saw", "square", "triangle"};
    const double need[] = {20, 20, 10};
    for (int k = 0; k < 3; ++k) {
      double naive = alias_power(waves[k], 1237, false), bl = alias_power(waves[k], 1237, true);
      double db = 10.0 * std::log10(naive / std::max(1e-20, bl));
      check(db > need[k], lk::strf("band-limited %s at 1237 Hz has %.1f dB less aliased power than the naive one (needs %g)", names[k], db, need[k]));
    }
    double a1 = tone_amp(au::saw(440, 1.0), 440, 0, 48000), a2 = tone_amp(au::saw(440, 1.0), 880, 0, 48000);
    check(std::fabs(a1 - 2 / au::PI_D) < 0.01 && std::fabs(a2 - 1 / au::PI_D) < 0.01, lk::strf("saw harmonics fall as 1/n (%.4f, %.4f)", a1, a2));
  }

  // Noise: repeatable, and coloured as named.
  {
    au::Mono w = au::white_noise(4, 5), p = au::pink_noise(4, 5), b = au::brown_noise(4, 5);
    check(w == au::white_noise(4, 5) && w != au::white_noise(4, 6), "noise repeats for a seed and changes with it");
    double dw = band_db(w, 4000) - band_db(w, 250), dp = band_db(p, 4000) - band_db(p, 250), dbn = band_db(b, 4000) - band_db(b, 250);
    check(std::fabs(dw - 12) < 2 && std::fabs(dp) < 2 && std::fabs(dbn + 12) < 2.5,
          lk::strf("over four octaves white rises 12 dB per band, pink is level, brown falls 12 (%.1f, %.1f, %.1f)", dw, dp, dbn));
  }

  // Envelope.
  {
    au::Adsr e(0.1, 0.2, 0.5, 0.3);
    check(e.at(0, 1) == 0 && std::fabs(e.at(0.1, 1) - 1) < 1e-9 && std::fabs(e.at(0.3, 1) - 0.5) < 1e-9 && std::fabs(e.at(1.0, 1) - 0.5) < 1e-9 &&
              e.at(1.3, 1) == 0 && e.at(1.15, 1) < 0.5 && e.at(1.15, 1) > 0,
          "ADSR passes through its corner values");
    check(std::fabs(au::exp_decay(2.0, 2.0) - 0.001) < 1e-9, "exp_decay falls 60 dB in its time");
  }

  // WAV round trips.
  {
    lk::Rng rng(9);
    au::Buffer a(4000);
    for (size_t i = 0; i < a.size(); ++i) { a.l[i] = rng.f() * 2 - 1; a.r[i] = (rng.f() * 2 - 1) * 1e-3f; }
    au::Buffer back;
    bool ok = au::write_wav(dir + "/roundtrip-f32.wav", a, 32) && au::read_wav(dir + "/roundtrip-f32.wav", back);
    check(ok && back.l == a.l && back.r == a.r && back.rate == 48000, "32-bit float WAV round trip is exact");
    for (int bits : {16, 24}) {
      double scale = bits == 16 ? 32768.0 : 8388608.0;
      au::Buffer q(4000);
      for (size_t i = 0; i < q.size(); ++i) {
        q.l[i] = (float)(std::floor(a.l[i] * scale) / scale);
        q.r[i] = (float)(std::floor(a.r[i] * scale) / scale);
      }
      q.l[0] = -1.0f; q.r[0] = (float)((scale - 1) / scale);
      std::string path = dir + lk::strf("/roundtrip-%d.wav", bits);
      ok = au::write_wav(path, q, bits, false) && au::read_wav(path, back);
      check(ok && back.l == q.l && back.r == q.r, lk::strf("%d-bit WAV round trip is exact for values on its grid", bits));
    }
    // Dither: errors stay within one and a half steps, average to zero, and repeat for a seed.
    au::Buffer d16;
    au::decode_wav(au::encode_wav(a, 16, true, 3), d16);
    double worst = 0, mean = 0;
    for (size_t i = 0; i < a.size(); ++i) {
      worst = std::max(worst, std::fabs((double)d16.l[i] - a.l[i]) * 32768.0);
      mean += ((double)d16.r[i] - a.r[i]) * 32768.0 / (double)a.size();
    }
    check(worst <= 1.5001 && std::fabs(mean) < 0.05 && au::encode_wav(a, 16, true, 3) == au::encode_wav(a, 16, true, 3) &&
              au::encode_wav(a, 16, true, 3) != au::encode_wav(a, 16, true, 4),
          lk::strf("TPDF dither stays within 1.5 steps, has no bias, and follows its seed (worst %.3f, mean %.4f)", worst, mean));
  }

  // Loudness meter against the standard's own reference signals.
  {
    au::Buffer ref = au::Buffer::from_mono(au::sine(1000, 5.0));
    std::fill(ref.r.begin(), ref.r.end(), 0.0f);
    double l = au::integrated_lufs(ref);
    check(std::fabs(l + 3.01) < 0.02, lk::strf("0 dBFS 1 kHz sine in one channel reads -3.01 LKFS (%.3f)", l));
    au::Buffer st = au::Buffer::from_mono(au::sine(1000, 6.0));
    st.gain_db(-23);
    au::Loudness m = au::measure_loudness(st);
    check(std::fabs(m.integrated + 23.0) < 0.05 && std::fabs(m.short_term_max + 23.0) < 0.05 && std::fabs(m.momentary_max + 23.0) < 0.05,
          lk::strf("stereo 1 kHz sine at -23 dBFS reads -23.0 LUFS integrated, short-term and momentary (%.3f)", m.integrated));
    // Gating: quiet stretches either side of the programme must not pull the reading down.
    au::Buffer g = au::Buffer::from_mono(au::sine(1000, 34.0));
    for (size_t i = 0; i < g.size(); ++i) {
      float k = au::db_to_gain(i >= 2 * 48000 && i < 32 * 48000 ? -23.0f : -36.0f);
      g.l[i] *= k; g.r[i] *= k;
    }
    l = au::integrated_lufs(g);
    check(std::fabs(l + 23.0) < 0.1, lk::strf("gating: -36, -23, -36 dBFS tones read -23.0 LUFS (%.3f)", l));
    check(!std::isfinite(au::integrated_lufs(au::Buffer(96000))), "silence has no loudness");
    // A sine at a quarter of the sample rate sampled 45 degrees off its crests peaks between samples.
    au::Buffer q = au::Buffer::from_mono(au::sine(12000, 0.5, 0.125));
    au::fade_edges(q, 0.05, 0.05);
    double tp = au::true_peak_db(q), sp = 20 * std::log10(q.peak());
    check(std::fabs(tp) < 0.05 && std::fabs(sp + 3.01) < 0.01, lk::strf("true peak finds the 0 dB crest between samples that read %.2f dBFS (%.3f dBTP)", sp, tp));
  }

  // Limiter.
  {
    lk::Rng rng(4);
    au::Buffer hot(48000);
    for (size_t i = 0; i < hot.size(); ++i) {
      double t = (double)i / 48000.0;
      hot.l[i] = (float)(1.6 * std::sin(au::TAU_D * 12000 * t + 0.7) * (0.3 + 0.7 * std::sin(au::TAU_D * 3 * t)) + (rng.f() - 0.5));
      hot.r[i] = (i / 100) % 2 ? 1.9f : -1.9f;  // a square wave rings badly between samples
    }
    for (float ceil_db : {-1.0f, -0.1f, -6.0f}) {
      au::Buffer x = hot;
      float red = au::limit(x, ceil_db);
      double tp = au::true_peak_db(x), tp2 = annex2_true_peak_db(x);
      check(tp <= ceil_db + 1e-4 && tp > ceil_db - 1.0 && red > 3,
            lk::strf("limiter holds a %.1f dBTP ceiling on a signal 6 dB over (reads %.3f dBTP, %.1f dB reduction)", ceil_db, tp, red));
      check(tp2 <= ceil_db + 0.1, lk::strf("and by the BS.1770 Annex 2 interpolator too (%.3f dBTP)", tp2));
    }
    au::Buffer quiet = hot;
    quiet.gain(0.2f);
    au::Buffer same = quiet;
    au::limit(same, -1.0f);
    check(same.l == quiet.l && same.r == quiet.r, "limiter leaves a signal under the ceiling untouched");
  }

  // Compressor, with and without a key.
  {
    au::Buffer s = au::Buffer::from_mono(au::sine(1000, 1.0));
    s.gain_db(-6);
    au::CompressorParams cp;
    cp.threshold_db = -18; cp.ratio = 3; cp.knee_db = 0; cp.attack = 0.001f; cp.release = 0.05f;
    // A square wave holds one level, so the static curve can be read exactly: 12 dB over at 3:1 leaves 4.
    au::Buffer c = au::Buffer::from_mono(au::oscillator(au::Wave::Square, 1000, 1.0, 0.0, false));
    c.gain_db(-6);
    au::compress(c, cp);
    double out_db = 20 * std::log10(std::fabs(c.l[40000]));
    check(std::fabs(out_db + 14.0) < 0.02, lk::strf("3:1 above -18 dB turns a steady -6 dB level into -14 dB (%.3f)", out_db));
    au::Buffer key(48000), q = s;
    for (size_t i = 24000; i < 36000; ++i) key.l[i] = key.r[i] = 0.9f;
    au::compress(q, cp, &key);
    double before = tone_amp(q.l, 1000, 12000, 6000), during = tone_amp(q.l, 1000, 28000, 6000);
    check(std::fabs(before - tone_amp(s.l, 1000, 12000, 6000)) < 1e-4 && during < 0.5 * before, "a sidechain key ducks the signal only while the key is loud");
  }

  // Reverb decay time.
  {
    au::Buffer click(64);
    click.l[0] = click.r[0] = 1.0f;
    for (float want : {1.2f, 2.5f}) {
      au::ReverbParams rp;
      rp.decay = want;
      au::Buffer ir = au::reverb(click, rp, want * 2.0);
      au::filter(ir, au::Biquad::bandpass(600, 1.0));
      double got = decay_time(ir);
      check(std::fabs(got / want - 1.0) < 0.15, lk::strf("reverb set to %.1f s decays in %.2f s around 600 Hz", want, got));
      rp.hf_ratio = 1.0f; rp.mod = 0;
      au::Buffer flat = au::reverb(click, rp, want * 2.0);
      got = decay_time(flat);
      check(std::fabs(got / want - 1.0) < 0.15, lk::strf("and in %.2f s across the whole band with damping off", got));
    }
    au::Buffer nz = au::Buffer::from_mono(au::pink_noise(3.0, 2));
    au::Buffer wet = au::reverb(nz, au::ReverbParams(), 0.0);
    double ratio = 20 * std::log10(wet.rms() / nz.rms());
    check(std::fabs(ratio) < 4.0 && wet.l != wet.r, lk::strf("steady noise leaves the reverb near the level it went in, different on each side (%+.1f dB)", ratio));
  }

  // Delay and chorus.
  {
    au::Buffer click(4800);
    click.l[100] = click.r[100] = 1.0f;
    au::DelayParams dp;
    dp.time = 0.25; dp.ping_pong = true;
    au::Buffer e = au::delay(click, dp);
    size_t first = 100 + 12000, second = 100 + 24000;
    check(std::fabs(e.l[first]) > 0.2f && std::fabs(e.r[first]) < 1e-6f && std::fabs(e.r[second]) > 0.02f && std::fabs(e.l[second]) < 1e-6f,
          "ping-pong delay puts the first echo left and the second right, on time");
    au::Buffer s = au::Buffer::from_mono(au::sine(440, 1.0)), c = s;
    au::chorus(c);
    check(c.l != s.l && c.l != c.r && c.peak() < 1.6f, "chorus changes the signal, differently on each side");
  }

  // Music helpers.
  {
    check(std::fabs(au::midi_hz(69) - 440) < 1e-9 && std::fabs(au::midi_hz(60) - 261.6256) < 1e-3 && std::fabs(au::hz_midi(880) - 81) < 1e-9, "MIDI 69 is 440 Hz, 60 is 261.63 Hz");
    check(au::note_number("C4") == 60 && au::note_number("A4") == 69 && au::note_number("F#3") == 54 && au::note_number("Bb2") == 46, "note names");
    check(au::degree(60, au::Scale::Major, 7) == 72 && au::degree(60, au::Scale::Minor, -1) == 58 && au::degree(60, au::Scale::Major, 4) == 67, "scale degrees");
    check(au::chord(60, au::Chord::Minor) == std::vector<int>({60, 63, 67}) && au::chord(60, au::Chord::Major, 1) == std::vector<int>({64, 67, 72}) &&
              au::scale_chord(60, au::Scale::Major, 1) == std::vector<int>({62, 65, 69}),
          "chords, inversions and chords inside a scale");
    au::Tempo t(120, 24);
    check(t.frames_per_beat() == 12 && t.frame_locked() && t.frame(4) == 48 && t.time(8) == 4.0 && t.beat_of_frame(96) == 8, "at 24 fps and 120 BPM a beat is 12 frames");
    au::Tempo l = au::Tempo::locked(128, 24);
    check(l.frames_per_beat() == 11 && std::fabs(l.bpm - 130.909) < 1e-3 && t.snap_frame(50) == 48 && t.snap_frame(55, 4) == 48 && !au::Tempo(128, 24).frame_locked(),
          "a tempo can be locked to whole frames and frames snapped to the grid");
    au::Pattern p;
    p.note(2, 1, 69);
    au::Buffer s = au::sequence(p, t, au::pluck);
    size_t first = 0;
    while (first < s.size() && s.l[first] == 0 && s.r[first] == 0) ++first;
    check(first >= 48000 && first <= 48002, lk::strf("a note on beat 2 starts at 1.000 s (sample %d)", (int)first));
    au::Mono mono(s.l.begin() + 48000, s.l.begin() + 48000 + 24000);
    check(tone_amp(mono, 440, 0, 24000) > 4 * std::max(tone_amp(mono, 427, 0, 24000), tone_amp(mono, 453, 0, 24000)), "and the plucked string is in tune at 440 Hz");
  }

  // Voices: clean edges, no offset, known level; materials differ.
  {
    struct V { const char* name; au::VoiceFn fn; double dur; float hz; };
    const V voices[] = {{"impact wood", au::impact_of(au::Solid::Wood), 1.0, 180},   {"impact metal", au::impact_of(au::Solid::Metal), 2.0, 300},
                        {"impact stone", au::impact_of(au::Solid::Stone), 1.0, 400}, {"impact glass", au::impact_of(au::Solid::Glass), 1.5, 2000},
                        {"boom", au::boom, 2.0, 45},      {"sub_drop", au::sub_drop, 1.5, 90}, {"whoosh", au::whoosh, 1.0, 440},
                        {"riser", au::riser, 1.5, 110},   {"drone", au::drone, 2.0, 55},       {"pad", au::pad, 1.5, 220},
                        {"pluck", au::pluck, 1.0, 220},   {"bell", au::bell, 2.0, 660},        {"rumble", au::rumble, 2.0, 40},
                        {"wind", au::wind, 2.0, 340},     {"rain", au::rain, 1.5, 1000},       {"water", au::water, 1.5, 1000},
                        {"tick", au::tick, 0.06, 2600}};
    std::string bad;
    for (const V& v : voices) {
      au::Buffer b = v.fn(v.dur, v.hz, 0.6f, 7);
      bool finite = true;
      for (size_t i = 0; i < b.size(); ++i) finite = finite && std::isfinite(b.l[i]) && std::isfinite(b.r[i]);
      // An edge is clean when the first and last samples are far below the peak.
      float edge = std::max(std::max(std::fabs(b.l.front()), std::fabs(b.r.front())), std::max(std::fabs(b.l.back()), std::fabs(b.r.back())));
      float pk = b.peak();
      bool ok = finite && !b.empty() && edge < 0.01f && b.dc() < 0.01 && pk > 0.5f && pk <= 0.8001f && b.duration() <= v.dur + 0.01;
      bool same = b.l == v.fn(v.dur, v.hz, 0.6f, 7).l;
      if (!ok || !same) bad += lk::strf(" %s(edge %.4f dc %.4f peak %.3f%s)", v.name, edge, b.dc(), pk, same ? "" : " not repeatable");
    }
    check(bad.empty(), "17 voices: finite, faded at both ends, no DC, peak 0.8 or below, same for the same seed" + (bad.empty() ? std::string() : ":" + bad));
    double wood = ring_time(au::impact(4, 300, 0.6f, 3, au::Solid::Wood)), metal = ring_time(au::impact(4, 300, 0.6f, 3, au::Solid::Metal));
    double stone = ring_time(au::impact(4, 300, 0.6f, 3, au::Solid::Stone)), glass = ring_time(au::impact(4, 300, 0.6f, 3, au::Solid::Glass));
    check(stone < wood && wood < glass && glass < metal && metal > 6 * wood,
          lk::strf("struck at the same pitch, stone rings %.2f s, wood %.2f, glass %.2f, metal %.2f", stone, wood, glass, metal));
    double dull = high_fraction(au::impact(1, 300, 0.1f, 3, au::Solid::Metal)), sharp = high_fraction(au::impact(1, 300, 0.9f, 3, au::Solid::Metal));
    check(sharp > 4 * dull, lk::strf("brightness moves energy above 3 kHz (%.4f to %.4f of the power)", dull, sharp));
  }

  // Events to sound.
  {
    au::EventParams ep;
    ep.variants = 1; ep.pitch_spread = 0; ep.max_per_window = 0;
    au::Listener ear;
    auto rms_lr = [](const au::Buffer& b, double& l, double& r) {
      l = std::sqrt(energy(b.l)); r = std::sqrt(energy(b.r));
    };
    double l, r;
    rms_lr(au::place_events({au::Event{0, 1, lk::Vec3(3, 1.6f, -1)}}, ear, ep, 1.0), l, r);
    check(r > 2 * l, lk::strf("an event to the right is louder on the right (%.4f against %.4f)", r, l));
    ep.bright = 0;  // keep tone out of the level comparison
    au::Buffer near = au::place_events({au::Event{0, 1, lk::Vec3(0, 1.6f, -4)}}, ear, ep, 1.0);
    au::Buffer far = au::place_events({au::Event{0, 1, lk::Vec3(0, 1.6f, -8)}}, ear, ep, 1.0);
    double drop = 20 * std::log10(far.rms() / near.rms());
    check(std::fabs(drop + 6.02) < 0.3, lk::strf("twice the distance is 6 dB quieter (%.2f dB)", drop));
    au::Buffer late = au::place_events({au::Event{0.1, 1, lk::Vec3(0, 1.6f, -34.3f)}}, ear, ep, 1.0);
    size_t first = 0;
    while (first < late.size() && late.l[first] == 0) ++first;
    check(std::fabs((double)first / 48000.0 - 0.2) < 0.001, lk::strf("sound from 34.3 m away arrives 0.1 s late (starts at %.4f s)", (double)first / 48000.0));
    au::Buffer soft = au::place_events({au::Event{0, 0.25f, lk::Vec3(0, 1.6f, -4)}}, ear, ep, 1.0);
    double softer = 20 * std::log10(soft.rms() / near.rms());
    check(std::fabs(softer + 6.02) < 0.3, lk::strf("a quarter of the strength is 6 dB quieter with the square-root curve (%.2f dB)", softer));
    std::vector<au::Event> burst(50, au::Event{0.51, 1.0f, lk::Vec3(0, 1.6f, -3)});
    ep.max_per_window = 4;
    au::Buffer thin = au::place_events(burst, ear, ep, 1.5);
    ep.max_per_window = 0;
    au::Buffer all = au::place_events(burst, ear, ep, 1.5);
    check(std::fabs(thin.rms() / all.rms() - 4.0 / 50.0) < 1e-3, lk::strf("a burst of 50 contacts at once is thinned to 4 (level ratio %.4f)", thin.rms() / all.rms()));
  }

  // The mixer and master chain, checked by our meter and by ffmpeg's.
  {
    lk::Timer timer;
    au::MasterReport rep;
    au::Buffer mix = test_mix(1, &rep);
    double made = timer.seconds();
    check(mix.size() == 4 * 48000 && std::fabs(rep.after.integrated + 14.0) < 0.1,
          lk::strf("a 4 s mix masters to -14 LUFS (%.2f, from %.1f before; made in %.2f s)", rep.after.integrated, rep.before.integrated, made));
    check(rep.after.true_peak_db <= -1.0 + 1e-4 && annex2_true_peak_db(mix) <= -0.9, lk::strf("with true peak at or under -1 dBTP (%.3f)", rep.after.true_peak_db));
    check(mix.dc() < 1e-4 && mix.l != mix.r && std::fabs(mix.l.front()) < 1e-3f && std::fabs(mix.l.back()) < 1e-3f && mix.peak() < 0.9f,
          lk::strf("no DC, real stereo, clean first and last samples, no clipping (dc %.6f, first %.5f, last %.5f, peak %.3f)", mix.dc(), mix.l.front(), mix.l.back(), mix.peak()));
    std::vector<uint8_t> bytes = au::encode_wav(mix, 24);
    lk::set_threads(1);
    bool same = bytes == au::encode_wav(test_mix(1), 24);
    lk::set_threads(2);
    check(same, "the same seed gives the same bytes, on one thread or two");
    check(bytes != au::encode_wav(test_mix(2), 24), "another seed gives other bytes");
    au::Mixer other(2.0);
    other.add("a", au::pad(2.0, 220, 0.5f, 1), 0);
    other.master.target_lufs = -23; other.master.ceiling_db = -3;
    au::Buffer o = other.mixdown();
    check(std::fabs(other.report.after.integrated + 23.0) < 0.1 && other.report.after.true_peak_db <= -3.0 + 1e-4,
          lk::strf("target and ceiling can be set: -23 LUFS, -3 dBTP (%.2f, %.2f)", other.report.after.integrated, other.report.after.true_peak_db));
    std::string wav = dir + "/test-mix.wav";
    double ff_i = 0, ff_peak = 0;
    if (!lk::have_ffmpeg()) {
      std::printf("note  ffmpeg is not installed: the comparison with its ebur128 meter was skipped\n");
    } else if (!au::write_wav(wav, mix, 24) || !ffmpeg_loudness(wav, ff_i, ff_peak)) {
      check(false, "ffmpeg's ebur128 report could not be read");
    } else {
      check(std::fabs(ff_i - rep.after.integrated) < 0.2, lk::strf("integrated loudness agrees with ffmpeg ebur128 within 0.2 LU (ours %.2f, ffmpeg %.1f)", rep.after.integrated, ff_i));
      check(ff_peak <= -0.9 && std::fabs(ff_peak - rep.after.true_peak_db) < 0.5, lk::strf("ffmpeg's true peak agrees too (ours %.2f, ffmpeg %.1f dBFS)", rep.after.true_peak_db, ff_peak));
    }
  }

  std::printf(failures ? "%d check(s) FAILED\n" : "all checks passed\n", failures);
  return failures ? 1 : 0;
}
