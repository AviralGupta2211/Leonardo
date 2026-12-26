import assert from 'node:assert/strict';
import { test } from 'node:test';
import { poseOf, splice } from '../kit/capture.js';
import hail from '../moves/startle.js';
import haul from '../moves/haul.js';
import rise from '../moves/rise.js';
import stop from '../moves/stop.js';
import signal from '../moves/signal.js';

function reverseBones(move) {
  const bones = [...move.bones].reverse();
  const frames = move.frames.map((row) => [
    ...row.slice(0, 3),
    ...bones.flatMap((name) => {
      const first = 3 + 3 * move.bones.indexOf(name);
      return row.slice(first, first + 3);
    }),
  ]);
  return { ...move, bones, frames };
}

test('the braking gesture keeps each bone even between differently ordered recordings', () => {
  const join = (a, b) => splice([[a, 3.9, 4.6], [b, 1.45, 3.35]], 0.3);
  const first = hail[0];
  const second = haul[0];
  const unchanged = structuredClone([first, second]);
  const reference = join(first, second);
  for (const other of [join(first, reverseBones(second)), join(reverseBones(first), second)]) {
    assert.equal(other.seconds, reference.seconds);
    for (let i = 0; i < reference.frames.length; ++i) {
      const a = poseOf(reference, i / 60);
      const b = poseOf(other, i / 60);
      for (const bone of Object.keys(a)) assert.ok(a[bone].distanceTo(b[bone]) < 1e-12, bone);
    }
  }
  reference.frames[0][0] += 4;
  reference.bones.reverse();
  assert.deepEqual([first, second], unchanged);
});

test('an opposing arm turns through the midpoint without collapsing', () => {
  const move = (sign) => {
    const m = hail[0];
    const f = [...m.frames[0]];
    f.splice(3 + m.bones.indexOf('leftUpper') * 3, 3, sign * 1000, 0, 0);
    return { ...m, frames: Array.from({ length: 61 }, () => f.slice()), seconds: 1 };
  };
  const clips = [[move(1)], [move(-1)]];
  const result = splice(clips, 0.35);
  const arm = (t) => poseOf(result, t).leftUpper;
  assert.equal(arm(0).x, 1);
  assert.equal(arm(result.seconds).x, -1);
  assert.ok(Math.abs(arm(20 / 24).x) < 1e-10);
  const again = splice(clips, 0.35);
  let prev = arm(0);
  for (let i = 0; i < 240; i++) {
    const t = result.seconds * i / 239;
    const next = arm(t);
    assert.ok(prev.angleTo(next) < 0.11);
    assert.equal(next.distanceTo(poseOf(again, t).leftUpper), 0);
    prev = next;
  }
});

test('zero overlap permits a direct cut and preserves source data', () => {
  const a = splice([[hail[0], 0, 1], [haul[0], 0, 1]], 0);
  assert.equal(a.frames.length, 122);
  assert.deepEqual(a.frames[0], hail[0].frames[0]);
  assert.notEqual(a.frames[0], hail[0].frames[0]);
});

for (const overlap of [-0.1, NaN, Infinity, '0.3']) {
  test(`reject bad overlap ${overlap}`, () => {
    assert.throws(() => splice([[hail[0]], [haul[0]]], overlap), /overlap/);
  });
}

test('invalid clips fail before emitting an unusable move', () => {
  const m = haul[0];
  assert.throws(() => splice([]), /piece/);
  for (const [from, to] of [[NaN, 2], [0, Infinity], [-1, 2], [1, 1], [2, 1], [0, 600]]) {
    assert.throws(() => splice([[m, from, to]], 0), /interval/);
  }
  const duplicate = { ...m, bones: m.bones.map(() => m.bones[0]) };
  assert.throws(() => splice([[hail[0]], [duplicate]]), /duplicate/);
  const bad = structuredClone(m);
  bad.frames[30][7] = NaN;
  assert.throws(() => splice([[bad]]), /finite/);
  bad.frames[30].pop();
  assert.throws(() => splice([[bad]]), /coordinates/);
});

test('every pair of bundled single takes joins through its rounded endpoint', () => {
  const moves = [...hail, ...haul, ...rise, ...stop, ...signal];
  for (const a of moves) for (const b of moves) {
    const joined = splice([[a], [b]]);
    assert.equal(joined.frames.length, a.frames.length + b.frames.length - 18);
    assert.deepEqual(joined.frames[0], a.frames[0]);
    assert.deepEqual(joined.frames.at(-1).slice(3), b.frames.at(-1).slice(3));
    for (let f = 0; f < joined.frames.length; ++f) {
      assert.ok(Number.isFinite(poseOf(joined, f / 60).hips.y));
    }
  }
});

test('the overlap uses one arc even as the incoming direction passes the antipode', () => {
  const joined = splice([[signal[0], 0, 2.35], [rise[0]]]);
  for (const rate of [24, 60]) {
    let previous;
    for (let n = Math.floor(2 * rate); n <= Math.ceil(2.4 * rate); n += 1) {
      const next = poseOf(joined, n / rate).rightLower;
      if (previous) assert.ok(next.angleTo(previous) < Math.PI / 3);
      previous = next;
    }
  }
});

test('a hard cut between opposite arms never interpolates a zero vector', () => {
  const a = structuredClone(haul[0]);
  const b = structuredClone(a);
  const k = 3 + 3 * a.bones.indexOf('leftUpper');
  for (const row of a.frames) row.splice(k, 3, -1000, 0, 0);
  for (const row of b.frames) row.splice(k, 3, 1000, 0, 0);
  const cut = splice([[a, 0, 0.87], [b]], 0);
  assert.equal(poseOf(cut, 52 / 60).leftUpper.x, -1);
  assert.equal(Math.abs(poseOf(cut, 21 / 24).leftUpper.x), 1);
  assert.equal(poseOf(cut, 53 / 60).leftUpper.x, 1);
  a.frames[10].fill(0, k, k + 3);
  assert.throws(() => poseOf(a, 10 / (a.frames.length - 1) * a.seconds), /direction/);
});

test('splicing an entire rounded clip preserves the final sample', () => {
  const m = structuredClone(haul[0]);
  m.seconds = (m.frames.length - 1.501) / 60;
  const joined = splice([[m]], 0);
  assert.equal(joined.frames.length, m.frames.length);
  assert.deepEqual(joined.frames.at(-1), m.frames.at(-1));
});
