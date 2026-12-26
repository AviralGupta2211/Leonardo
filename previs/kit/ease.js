// Small functions of time. Everything a draft does is a plain function of time, so that any frame
// can be drawn on its own and drawn again exactly the same.

export const clamp = (x, low = 0, high = 1) => Math.min(high, Math.max(low, x));
export const lerp = (a, b, u) => a + (b - a) * u;
export const rad = (degrees) => (degrees * Math.PI) / 180;
export const deg = (radians) => (radians * 180) / Math.PI;

// A mistyped option would be ignored without a word, so whatever takes options knows them by name.
export function only(what, given, names) {
  const wrong = Object.keys(given ?? {}).find((name) => !names.includes(name));
  if (wrong !== undefined) throw new Error(`${what} has no option "${wrong}": it takes ${names.join(', ')}`);
}

export const EASES = {
  linear: (u) => clamp(u),
  // Starts and ends at rest, with no jolt at either end. The default for camera moves.
  smooth: (u) => { const x = clamp(u); return x * x * x * (x * (6 * x - 15) + 10); },
  in: (u) => clamp(u) ** 2,
  out: (u) => 1 - (1 - clamp(u)) ** 2,
};

export function easing(ease = 'smooth') {
  const found = typeof ease === 'function' ? ease : EASES[ease];
  if (!found) throw new Error(`no ease called "${ease}": there are ${Object.keys(EASES).join(', ')}`);
  return found;
}

// 0 before `from` seconds, 1 after `to` seconds, eased between.
export const ramp = (t, from, to, ease = 'smooth') =>
  (to <= from ? (t >= to ? 1 : 0) : easing(ease)((t - from) / (to - from)));

// The value of keys [[time, value], ...] at time t, in straight lines or eased between keys.
export function keyed(t, keys, ease = 'linear') {
  if (t <= keys[0][0]) return keys[0][1];
  for (let i = 1; i < keys.length; i += 1) {
    const [t0, a] = keys[i - 1];
    const [t1, b] = keys[i];
    if (t < t1) {
      const u = easing(ease)((t - t0) / (t1 - t0));
      return Array.isArray(a) ? a.map((x, k) => lerp(x, b[k], u)) : lerp(a, b, u);
    }
  }
  return keys[keys.length - 1][1];
}

// Distance covered by time t when speed follows keys [[time, metres per second], ...] in straight
// lines. Exact at any t, so a train that brakes stops on the same spot in every shot.
export function distance(t, keys) {
  const [first, v0] = keys[0];
  if (t <= first) return v0 * (t - first);
  let sum = 0;
  for (let i = 1; i < keys.length; i += 1) {
    const [t0, a] = keys[i - 1];
    const [t1, b] = keys[i];
    const span = Math.min(t, t1) - t0;
    const v = lerp(a, b, span / (t1 - t0));
    sum += ((a + v) / 2) * span;
    if (t <= t1) return sum;
  }
  const [last, v] = keys[keys.length - 1];
  return sum + v * (t - last);
}
