// The pose of a captured move at any moment. lib/bvh.mjs makes moves from BVH files; moves/ holds
// a few. A figure plays them with perform() and follow() in things.js.
import { Quaternion, Vector3 } from 'three';
import { MOVE_BONES } from '../lib/bvh.mjs';
import { clamp } from './ease.js';
import { hash } from './random.js';

// Saved moves are editable. Check the current names, including any edit made since playback.
function checkBones(move) {
  const bones = move?.bones;
  if (!Array.isArray(bones)) throw new Error('a captured move needs a list of bones');
  const names = new Set(bones);
  if (names.size !== bones.length) throw new Error('duplicate bone in captured move');
  const missing = MOVE_BONES.find((name) => !names.has(name));
  if (missing) throw new Error(`captured move is missing the "${missing}" bone`);
  if (names.size !== MOVE_BONES.length) throw new Error('unknown bone in captured move');
}

function read(move, i) {
  const f = move.frames[i];
  if (f?.length !== 3 + 3 * move.bones.length) {
    throw new Error(`captured frame ${i} needs three coordinates for the hips and each bone`);
  }
  for (let k = 0; k < f.length; k += 1) {
    if (!Number.isFinite(f[k])) throw new Error(`non-finite coordinate in captured frame ${i}`);
  }
  return f;
}

function direction(v, name) {
  const length = v.length();
  if (!length || !Number.isFinite(length)) {
    throw new Error(`invalid captured direction for ${name}`);
  }
  return v.divideScalar(length);
}

// `turns` counts loops of a move that repeats, and seconds of one that does not.
export function poseOf(move, turns) {
  checkBones(move);
  return sample(move, turns);
}

function sample(move, turns) {
  if (!Number.isFinite(turns)) throw new Error('a captured move needs a finite time');
  if (!move.frames?.length) throw new Error('a captured move needs frames');
  if (!move.loop && !(Number.isFinite(move.seconds) && move.seconds > 0)) {
    throw new Error('a captured move needs a positive finite duration');
  }
  const count = move.frames.length;
  const x = move.loop
    ? (turns - Math.floor(turns)) * count
    : clamp(turns / move.seconds) * (count - 1);
  const i = Math.floor(x);
  // At tiny negative times the phase may round to exactly 1. Both samples
  // must wrap across the seam, including the sample with unit weight.
  const a = read(move, move.loop ? i % count : Math.min(i, count - 1));
  const b = read(move, move.loop ? (i + 1) % count : Math.min(i + 1, count - 1));
  const u = x - i;
  const vector = (k) => new Vector3(...[0, 1, 2].map((n) =>
    (a[k + n] * (1 - u) + b[k + n] * u) / 1000));
  const pose = { hips: vector(0) };
  move.bones.forEach((name, j) => {
    const k = 3 + 3 * j;
    const v = vector(k);
    // A hard cut has no intermediate direction. Choose the nearer recorded pose
    // only at a cancellation between valid, opposing samples.
    if (u > 0 && u < 1 && v.lengthSq() < 1e-24) {
      const left = direction(new Vector3().fromArray(a, k), name);
      const right = direction(new Vector3().fromArray(b, k), name);
      if (left.dot(right) < -0.999999) {
        pose[name] = u < 0.5 ? left : right;
        return;
      }
    }
    pose[name] = direction(v, name);
  });
  return pose;
}

function blend(a, b, u) {
  const pose = {};
  for (const name of Object.keys(a)) {
    const v = a[name].clone().lerp(b[name], u);
    pose[name] = name === 'hips' ? v : direction(v, name);
  }
  return pose;
}

// Several loops of the same kind of movement, one after another in an order that `seed` settles, so
// that no two strides are quite alike. Every loop begins on the same foot, so they join in passing.
export function medley(moves, turns, seed = 0) {
  if (!Number.isFinite(turns)) throw new Error('a captured move needs a finite time');
  if (moves.length === 1) return poseOf(moves[0], turns);
  if (!moves.length || moves.some((m) => !m?.loop)) {
    throw new Error('perform needs one move or a sequence of loops');
  }
  moves.forEach(checkBones);
  const n = Math.floor(turns);
  const u = turns - n;
  const pick = (k) => sample(moves[hash(seed, k) % moves.length], u);
  const width = 0.12; // of a loop, either side of the join
  if (u > 1 - width) {
    return blend(pick(n), pick(n + 1), (0.5 * (u - 1 + width)) / width);
  }
  if (u < width) {
    return blend(pick(n - 1), pick(n), 0.5 + (0.5 * u) / width);
  }
  return pick(n);
}

// How many loops lie behind somebody who has gone `heights` of their own height, and back again.
export function loops(moves, heights, seed = 0) {
  if (!Number.isFinite(heights)) throw new Error('follow needs a finite distance');
  if (!moves.length) throw new Error('follow needs at least one loop');
  let longest = 0;
  for (const move of moves) {
    if (move?.loop !== true || !Number.isFinite(move.heights) || move.heights <= 0) {
      throw new Error('follow needs loops with positive finite strides. Use perform in place');
    }
    longest = Math.max(longest, move.heights);
  }
  const stride = moves[0].heights;
  if (moves.every((m) => m.heights === stride)) {
    const turns = heights / stride;
    if (Math.abs(turns) > Number.MAX_SAFE_INTEGER) throw new Error('too many strides to follow');
    return turns;
  }

  // Different stride lengths require visiting each seeded choice. Bound work per frame even
  // when a tiny stride cannot change the remaining distance in floating-point arithmetic.
  const limit = 100_000;
  const sign = heights < 0 ? -1 : 1;
  let left = Math.abs(heights);
  if (left > limit * longest) throw new Error('too many mixed strides to follow');
  for (let n = 0; n < limit; n += 1) {
    const k = sign < 0 ? -1 - n : n;
    const length = moves[hash(seed, k) % moves.length].heights;
    if (left <= length) return sign * (n + left / length);
    left -= length;
  }
  throw new Error('too many mixed strides to follow');
}

// Near opposite directions the shortest arc can switch sides between two frames.
// Pick one waypoint for the entire overlap. Maximize its smallest dot product with
// either trajectory so both halves stay away from a 180-degree turn.
function waypoints(left, right) {
  const pivots = new Map();
  if (!left.length) return pivots;
  const axes = [new Vector3(1, 0, 0), new Vector3(0, 1, 0), new Vector3(0, 0, 1)];
  for (let k = 3; k < left[0].length; k += 3) {
    const directions = (rows) => rows.map((f) => new Vector3().fromArray(f, k).normalize());
    const a = directions(left), b = directions(right);
    if (a.every((v, i) => v.dot(b[i]) >= -0.98)) continue;
    const samples = [...a, ...b];
    const sum = samples.reduce((v, p) => v.add(p), new Vector3());
    const choices = [...axes, ...axes.map((v) => v.clone().negate())];
    if (sum.lengthSq() > 1e-12) choices.push(sum.normalize());
    const score = (v) => samples.reduce((n, p) => Math.min(n, v.dot(p)), 1);
    pivots.set(k, choices.reduce((p, q) => score(q) > score(p) ? q : p));
  }
  return pivots;
}

function crossPose(a, b, u, pivots) {
  const row = a.map((n, k) => n + (b[k] - n) * u);
  for (const [k, pivot] of pivots) {
    const start = new Vector3().fromArray(a, k);
    const end = new Vector3().fromArray(b, k);
    const size = start.length() * (1 - u) + end.length() * u;
    const from = u < 0.5 ? start.normalize() : pivot.clone();
    const to = u < 0.5 ? pivot : end.normalize();
    const turn = new Quaternion().setFromUnitVectors(from, to);
    const amount = u < 0.5 ? 2 * u : 2 * u - 1;
    from.applyQuaternion(new Quaternion().slerp(turn, amount)).multiplyScalar(size).toArray(row, k);
  }
  return row;
}

// One movement made of pieces of others: splice([[wait, 0, 1.2], [haul, 0.5, 2]]) stands for 1.2
// seconds and then pulls. Each piece passes into the next within `over` seconds, on the same spot.
export function splice(pieces, over = 0.3) {
  const rate = 60; // frames a second of every move, see FORMATS.md
  if (!Array.isArray(pieces) || !pieces.length) throw new Error('splice needs a piece');
  if (!Number.isFinite(over) || over < 0) throw new Error('invalid splice overlap');
  const wide = Math.round(over * rate);
  const cut = pieces.map(([move, from = 0, to = move.seconds]) => {
    if (move.loop) throw new Error(`splice joins movements that do not repeat, and "${move.name}" does`);
    checkBones(move);
    if (![from, to, move.seconds].every(Number.isFinite) || from < 0 || to <= from || to > move.seconds) {
      throw new Error(`invalid interval for "${move.name}"`);
    }
    // The exporter rounds seconds to four decimals after resampling. That rounding
    // can cross a half-frame (e.g. 3.3917 s, 204 frames including frame zero).
    if (!Array.isArray(move.frames) || Math.abs(move.seconds * rate - (move.frames.length - 1)) > 0.504) {
      throw new Error(`interval exceeds the recording for "${move.name}"`);
    }
    const first = Math.round(from * rate);
    const end = move.frames.length - 1;
    const last = to === move.seconds ? end : Math.min(Math.round(to * rate), end);
    if (last - first + 1 < Math.max(2, 2 * wide)) {
      throw new Error(`the piece of "${move.name}" from ${from} to ${to} s is too short to pass into another in ${over} s`);
    }
    // The coordinate triples follow this recording's own editable bone list.
    const offsets = pieces[0][0].bones.map((name) => 3 + 3 * move.bones.indexOf(name));
    return Array.from({ length: last - first + 1 }, (_, i) => {
      const source = read(move, first + i);
      const row = source.slice(0, 3);
      for (const k of offsets) {
        const n = Math.hypot(source[k], source[k + 1], source[k + 2]);
        if (!n || !Number.isFinite(n)) throw new Error('invalid captured direction in splice');
        row.push(source[k], source[k + 1], source[k + 2]);
      }
      return row;
    });
  });
  const frames = cut.reduce((done, next) => {
    const [a, b] = [done.at(-1 - Math.floor(wide / 2)), next[Math.floor(wide / 2)]];
    const here = next.map((f) => [f[0] + a[0] - b[0], f[1], f[2] + a[2] - b[2], ...f.slice(3)]);
    const last = done.length - wide;
    const pivots = waypoints(done.slice(last), here.slice(0, wide));
    const join = Array.from({ length: wide }, (_, i) => {
      const x = (i + 1) / (wide + 1);
      const u = x * x * (3 - 2 * x);
      return crossPose(done[last + i], here[i], u, pivots);
    });
    return [...done.slice(0, last), ...join, ...here.slice(wide)];
  });
  const moves = pieces.map(([move]) => move);
  return { ...moves[0], bones: [...moves[0].bones], name: moves.map((m) => m.name).join('+'),
    credit: [...new Set(moves.map((m) => m.credit))].join('; '),
    seconds: (frames.length - 1) / rate, frames };
}
