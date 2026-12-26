import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { test } from 'node:test';
import { Vector3 } from 'three';
import signal from '../films/signal-2/film.js';
import { footfalls } from '../finish/footfalls.mjs';
import { Stage } from '../kit/stage.js';

function steps(shot, side, ...frames) {
  return frames.map((frame) => ({ frame, side, shot }));
}

const expected = [
  ...steps(1, 'left', 2, 47),
  ...steps(1, 'right', 25),
  ...steps(8, 'left', 293, 306, 319, 333),
  ...steps(8, 'right', 299, 313, 326),
  ...steps(9, 'left', 347),
  ...steps(9, 'right', 340, 353),
  ...steps(11, 'left', 403, 417, 431),
  ...steps(11, 'right', 396, 410, 424, 437),
].sort((a, b) => a.frame - b.frame);

test('import is silent and the headless CLI emits only the reproducible cue list', () => {
  function run(...args) {
    const result = spawnSync(process.execPath, args, {
      cwd: new URL('../', import.meta.url), encoding: 'utf8', timeout: 15000,
    });
    assert.ifError(result.error);
    assert.equal(result.status, 0, result.stderr);
    assert.equal(result.stderr, '');
    return result.stdout;
  }
  assert.equal(run('--input-type=module', '-e', "import './finish/footfalls.mjs'"), '');
  const cues = footfalls();
  assert.deepEqual(cues, { fps: 24, events: expected });
  assert.equal(run('finish/footfalls.mjs'), JSON.stringify(cues) + '\n');
});

test('each cue is the first low frame of a sustained stance on the named boot', () => {
  const stage = new Stage(signal);
  const { keeper } = stage.world;
  function clearance(frame, shot, side) {
    stage.frame(frame, shot);
    const boot = keeper.feet[side === 'left' ? 0 : 1];
    const vertices = boot.geometry.getAttribute('position');
    const point = new Vector3();
    let low = Infinity;
    for (let i = 0; i < vertices.count; i++) {
      point.fromBufferAttribute(vertices, i).applyMatrix4(boot.matrixWorld);
      low = Math.min(low, point.y);
    }
    return low - keeper.ground().y;
  }
  for (const { frame, shot, side } of footfalls().events) {
    const limit = shot === 1 ? 0.025 : 0;
    assert.ok(clearance(frame - 1, shot, side) > limit, `already planted at ${frame}`);
    for (let i = 0; i < (shot === 1 ? 3 : 2); i++) {
      assert.ok(clearance(frame + i, shot, side) <= limit, `unsettled at ${frame + i}`);
    }
  }
  // The walking boot skims the ground mid-swing. The sprint cut holds a planted left boot.
  assert.ok(clearance(34, 1, 'left') < 0.025 && clearance(36, 1, 'left') > 0.025);
  assert.ok(clearance(335, 8, 'left') < 0 && clearance(336, 9, 'left') < 0);
});

test('a strike confirmed after a recut keeps its original onset and shot', () => {
  // Cut at 334, between the onset at 333 and the second low frame. Keep motion continuous.
  const shots = signal.shots.map((s) => {
    if (s.id === 'run') return { ...s, seconds: s.seconds - 2 / 24 };
    if (s.id === 'boots') {
      return { ...s, seconds: s.seconds + 2 / 24, act(t, w, ctx) { s.act(t - 2 / 24, w, ctx); } };
    }
    return s;
  });
  assert.deepEqual(footfalls({ ...signal, shots }).events, expected);
});

test('timeline edits and motion phase both move the cues', () => {
  const shots = signal.shots.map((s) => {
    if (s.id === 'green') return { ...s, seconds: s.seconds + 0.5 };
    if (s.id === 'against') return { ...s, act(t, w, ctx) { s.act(t + 1 / 24, w, ctx); } };
    return s;
  });
  // Advancing shot 11 by one pose moves its first impact before the cut.
  const shifted = expected.filter((e) => e.frame !== 396).map((e) => {
    if (e.shot === 1) return e;
    return { ...e, frame: e.frame + (e.shot === 11 ? 11 : 12) };
  });
  assert.deepEqual(footfalls({ ...signal, shots }).events, shifted);
});

test('missing capture, invalid vertices and separated sprint shots fail explicitly', () => {
  const [bridge, ...rest] = signal.shots;
  function interrupt(change) {
    const act = (t, w, ctx) => {
      if (t === 0.5 && !change) return;
      bridge.act(t, w, ctx);
      if (t === 0.5) change(w.keeper.feet[0]);
    };
    return footfalls({ ...signal, shots: [{ ...bridge, act }, ...rest] });
  }
  assert.throws(() => interrupt(), /Missing captured keeper at frame 12/);
  assert.throws(() => interrupt((boot) => { boot.position.y = NaN; }), /Invalid boot height/);
  const shots = [...signal.shots];
  [shots[8], shots[9]] = [shots[9], shots[8]];
  assert.throws(() => footfalls({ ...signal, shots }), /adjacent run and boots/);
});
