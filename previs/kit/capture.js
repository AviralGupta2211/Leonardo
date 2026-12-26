// The pose of a captured move at any moment. lib/bvh.mjs makes moves from BVH files; moves/ holds
// a few. A figure plays them with perform() and follow() in things.js.
import { Vector3 } from 'three';
import { clamp } from './ease.js';
import { hash } from './random.js';

const names = new WeakMap();

function read(move, i) {
  const f = move.frames[i];
  if (!names.has(move)) names.set(move, move.bones.map((name, j) => [name, 3 + 3 * j]));
  return { f, at: names.get(move) };
}

// `turns` counts loops of a move that repeats, and seconds of one that does not.
export function poseOf(move, turns) {
  const count = move.frames.length;
  const x = move.loop ? (turns - Math.floor(turns)) * count : clamp(turns / move.seconds) * (count - 1);
  const i = Math.floor(x);
  const a = read(move, Math.min(i, count - 1));
  const b = read(move, move.loop ? (i + 1) % count : Math.min(i + 1, count - 1));
  const u = x - i;
  const vector = (k) => new Vector3(...[0, 1, 2].map((n) => (a.f[k + n] + (b.f[k + n] - a.f[k + n]) * u) / 1000));
  const pose = { hips: vector(0) };
  for (const [name, k] of a.at) pose[name] = vector(k).normalize();
  return pose;
}

function blend(a, b, u) {
  const pose = {};
  for (const name of Object.keys(a)) {
    pose[name] = a[name].clone().lerp(b[name], u);
    if (name !== 'hips') pose[name].normalize();
  }
  return pose;
}

// Several loops of the same kind of movement, one after another in an order that `seed` settles, so
// that no two strides are quite alike. Every loop begins on the same foot, so they join in passing.
export function medley(moves, turns, seed = 0) {
  if (moves.length === 1) return poseOf(moves[0], turns);
  const n = Math.floor(turns);
  const u = turns - n;
  const pick = (k) => moves[hash(seed, k) % moves.length];
  const width = 0.12; // of a loop, either side of the join
  if (u > 1 - width) return blend(poseOf(pick(n), u), poseOf(pick(n + 1), u), (0.5 * (u - 1 + width)) / width);
  if (u < width) return blend(poseOf(pick(n - 1), u), poseOf(pick(n), u), 0.5 + (0.5 * u) / width);
  return poseOf(pick(n), u);
}

// How many loops lie behind somebody who has gone `heights` of their own height, and back again.
export function loops(moves, heights, seed = 0) {
  let n = 0;
  let gone = heights;
  const long = (k) => moves[hash(seed, k) % moves.length].heights;
  while (gone >= long(n)) { gone -= long(n); n += 1; }
  while (gone < 0) { n -= 1; gone += long(n); }
  return n + gone / long(n);
}

// One movement made of pieces of others: splice([[wait, 0, 1.2], [haul, 0.5, 2]]) stands for 1.2
// seconds and then pulls. Each piece passes into the next within `over` seconds, on the same spot.
export function splice(pieces, over = 0.3) {
  const rate = 60; // frames a second of every move, see FORMATS.md
  const wide = Math.round(over * rate);
  const cut = pieces.map(([move, from = 0, to = move.seconds]) => {
    if (move.loop) throw new Error(`splice joins movements that do not repeat, and "${move.name}" does`);
    const some = move.frames.slice(Math.round(from * rate), Math.round(to * rate) + 1);
    if (some.length < 2 * wide) throw new Error(`the piece of "${move.name}" from ${from} to ${to} s is too short to pass into another in ${over} s`);
    return some;
  });
  const frames = cut.reduce((done, next) => {
    const [a, b] = [done.at(-1 - Math.floor(wide / 2)), next[Math.floor(wide / 2)]];
    const here = next.map((f) => [f[0] + a[0] - b[0], f[1], f[2] + a[2] - b[2], ...f.slice(3)]);
    const last = done.length - wide;
    const join = Array.from({ length: wide }, (_, i) => {
      const x = (i + 1) / (wide + 1);
      const u = x * x * (3 - 2 * x);
      return done[last + i].map((n, k) => n + (here[i][k] - n) * u);
    });
    return [...done.slice(0, last), ...join, ...here.slice(wide)];
  });
  const moves = pieces.map(([move]) => move);
  return { ...moves[0], name: moves.map((m) => m.name).join('+'), credit: [...new Set(moves.map((m) => m.credit))].join('; '),
    seconds: (frames.length - 1) / rate, frames };
}
