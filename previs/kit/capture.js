// The pose of a captured move at any moment. lib/bvh.mjs makes moves from BVH files; moves/ holds
// a few. A figure plays them with perform() and follow() in things.js.
import { Vector3 } from 'three';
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
  move.bones.forEach((name, j) => { pose[name] = direction(vector(3 + 3 * j), name); });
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
