// Repeatable randomness. Every object draws from its own name, so adding a tree to a scene does
// not move the trees that were already there.

export function hash(...parts) {
  let h = 2166136261;
  for (const ch of parts.join('|')) {
    h ^= ch.codePointAt(0);
    h = Math.imul(h, 16777619);
  }
  h ^= h >>> 15; h = Math.imul(h, 2246822507);
  h ^= h >>> 13; h = Math.imul(h, 3266489909);
  return (h ^ (h >>> 16)) >>> 0;
}

// A generator of numbers from 0 up to 1, seeded by any text or numbers.
export function rng(...seed) {
  let state = hash(...seed);
  return () => {
    state = (state + 0x6d2b79f5) | 0;
    let x = Math.imul(state ^ (state >>> 15), 1 | state);
    x = (x + Math.imul(x ^ (x >>> 7), 61 | x)) ^ x;
    return ((x ^ (x >>> 14)) >>> 0) / 4294967296;
  };
}

const slope = (seed, i) => (hash(seed, i) / 4294967296) * 2 - 1;

// Smooth noise in one dimension, about -1 to 1, that passes through 0 at whole numbers.
export function noise(x, seed = 0) {
  const i = Math.floor(x);
  const f = x - i;
  const u = f * f * f * (f * (6 * f - 15) + 10);
  return 2 * ((1 - u) * slope(seed, i) * f + u * slope(seed, i + 1) * (f - 1));
}

// Layers of noise, each twice as fast and `gain` times as strong. With base 0.3 and gain 0.4 this
// has the spectrum of a calm hand holding a camera (research/05-shot-language.md).
export function fractal(t, seed = 0, { octaves = 6, base = 0.3, gain = 0.4 } = {}) {
  let sum = 0;
  let size = 1;
  let rate = base;
  for (let k = 0; k < octaves; k += 1) {
    sum += size * noise(t * rate + 17.3 * k, `${seed}/${k}`);
    size *= gain;
    rate *= 2;
  }
  return sum;
}

// Smooth noise over the ground plane, about -1 to 1, for hills and rough ground.
export function field(x, z, seed = 0) {
  const ix = Math.floor(x);
  const iz = Math.floor(z);
  const fade = (f) => f * f * f * (f * (6 * f - 15) + 10);
  const u = fade(x - ix);
  const v = fade(z - iz);
  const corner = (i, j) => (hash(seed, ix + i, iz + j) / 4294967296) * 2 - 1;
  const top = corner(0, 0) * (1 - u) + corner(1, 0) * u;
  const bottom = corner(0, 1) * (1 - u) + corner(1, 1) * u;
  return top * (1 - v) + bottom * v;
}
