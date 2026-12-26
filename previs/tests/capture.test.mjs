import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { chmodSync, linkSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { test } from 'node:test';
import { runInNewContext } from 'node:vm';
import { MeshBasicMaterial, Vector3 } from 'three';
import { loops, poseOf } from '../kit/capture.js';
import { hash } from '../kit/random.js';
import { Stage } from '../kit/stage.js';
import { Person, path } from '../kit/things.js';
import { move, parse } from '../lib/bvh.mjs';
import run from '../moves/run.js';
import { small } from './small.js';

const stage = { material: (color) => new MeshBasicMaterial({ color }) };
const person = (options) => new Person(stage, 'maya', '#c83030', { captured: true, ...options });
const road = { at: (s) => ({ pos: new Vector3(0, 0, s), yaw: 0 }) };
const close = (a, b) => assert.ok(a.distanceTo(b) < 1e-8, `${a.toArray()} vs ${b.toArray()}`);
const hips = (p) => p.trunk.node.localToWorld(new Vector3(0, p.h / 2, 0));

function state(p) {
  p.node.updateMatrixWorld(true);
  const nodes = [];
  p.node.traverse((node) => {
    assert.ok(node.matrixWorld.elements.every(Number.isFinite));
    nodes.push([node.visible, node.matrix.toArray(), node.matrixWorld.toArray()]);
  });
  const hands = Object.values(p.limbs).map(({ hand, short }) => [hand.toArray(), short]);
  return { nodes, hands, playing: p.playing, seated: structuredClone(p.seated), capture: structuredClone(p.capture) };
}

function rejectsUnchanged(p, attempt, message) {
  const before = state(p);
  assert.throws(attempt, message);
  assert.deepEqual(state(p), before);
}

// Interrupt a synchronous infinite loop even if a regression blocks the test runner's event loop.
function rejects(fn, message) {
  assert.throws(() => runInNewContext('fn()', { fn }, { timeout: 500 }), message);
}

// A standing rig with 40-unit thighs and shins and an outward-pointing left foot.
function capture({ offset = 0, y = 100, speed = 0, translated = false } = {}) {
  const angles = 'Xrotation Yrotation Zrotation';
  const positions = 'Xposition Yposition Zposition';
  const joint = (name, at, children = '', channels = angles) =>
    `JOINT ${name} { OFFSET ${at} CHANNELS 3 ${channels} ${children} }`;
  const arm = (side, x) => joint(side + 'Arm', `${x} 0 0`,
    joint(side + 'ForeArm', `${x} 0 0`, joint(side + 'Hand', `${x} 0 0`)));
  const leg = (side, x) => {
    const toe = joint(side + 'ToeBase', side === 'Left' ? '10 0 10' : '0 0 10');
    const foot = joint(side + 'Foot', '0 -40 0', toe);
    const knee = joint(side + 'Leg', '0 -40 0', foot, translated ? positions : angles);
    return joint(side + 'UpLeg', `${x} 0 0`, knee);
  };
  const head = joint('Head', '0 10 0', 'End Site { OFFSET 0 10 0 }');
  const neck = joint('Neck', '0 50 0', [head, arm('Left', 15), arm('Right', -15)].join(' '));
  const rig = `HIERARCHY ROOT Hips { OFFSET 0 ${offset} 0 CHANNELS 6 ${positions} ${angles}
    ${neck} ${leg('Left', 10)} ${leg('Right', -10)} }`;
  const width = 6 + 3 * rig.match(/CHANNELS 3/g).length;
  const frames = Array.from({ length: 12 }, (_, i) =>
    [0, y, i * speed, ...Array(width - 3).fill(0)].join(' '));
  return `${rig}\nMOTION\nFrames: 12\nFrame Time: 0.1\n${frames.join('\n')}`;
}

test('BVH channel counts must advance the parser and match real channels', () => {
  const text = capture();
  for (const n of ['-2', 'oops', 'Infinity', '0.5', '7']) {
    rejects(() => parse(text.replace('CHANNELS 6', 'CHANNELS ' + n)), /channel/i);
  }
  assert.throws(() => parse(text.replace('Xposition', 'Qposition')), /channel/i);
  assert.throws(() => parse(text.replace('Xposition', 'Yposition')), /channel/i);
});

test('BVH channels belong to exactly one declaration per joint', () => {
  const text = capture();
  const channels = 'CHANNELS 3 Xrotation Yrotation Zrotation';
  for (const invalid of [
    channels + ' Xposition',
    channels + ' ' + channels,
    'CHANNELS 0 ' + channels,
  ]) {
    assert.throws(() => parse(text.replace(channels, invalid)), /channel/i);
  }
  assert.ok(parse(text).joints.filter((joint) => joint.channels.length === 3).length > 1);
});

test('duplicate BVH joints cannot overwrite a toe or the root', () => {
  const text = capture();
  const flipped = text.replace(/JOINT LeftToeBase \{[^}]*\}/,
    '$& JOINT LeftToeBase { OFFSET -10 0 -10 CHANNELS 0 }');
  assert.throws(() => move(flipped), /duplicate BVH joint.*LeftToeBase/i);
  assert.throws(() => parse(text.replace('JOINT LeftToeBase', 'JOINT Hips')),
    /duplicate BVH joint.*Hips/i);
});

test('BVH offsets are declared once, including on parent-qualified End Sites', () => {
  const text = capture();
  const toes = text.replace(/(JOINT (?:Left|Right)ToeBase \{[^}]*)\}/g,
    '$1 End Site { OFFSET 0 0 1 } }');
  const ends = parse(toes).joints.filter((j) => j.name.endsWith(' end'));
  assert.deepEqual(ends.map((j) => j.name), ['Head end', 'LeftToeBase end', 'RightToeBase end']);
  assert.deepEqual(move(toes).frames, move(text).frames);
  const root = text.replace('OFFSET 0 0 0', 'OFFSET 0 0 0 OFFSET 0 100 0');
  const toe = text.replace('OFFSET 10 0 10', 'OFFSET 10 0 10 OFFSET -10 0 -10');
  const end = toes.replace('OFFSET 0 0 1 }', 'OFFSET 0 0 1 OFFSET 0 0 1 }');
  assert.throws(() => parse(root), /repeated OFFSET.*Hips/i);
  assert.throws(() => parse(toe), /repeated OFFSET.*LeftToeBase/i);
  assert.throws(() => parse(end), /repeated OFFSET.*LeftToeBase end/i);
});

test('bad numbers and a collapsed leg cannot become nulls in a saved move', () => {
  const text = capture();
  assert.throws(() => parse(text.replace('OFFSET 0', 'OFFSET NaN')), /offset/i);
  assert.throws(() => parse(text.replace(/0$/, 'oops')), /finite/i);
  assert.throws(() => parse(text.replace('Time: 0.1', 'Time: Infinity')), /time/i);
  assert.throws(() => parse(text.replace('Frames: 12', 'Frames: 0.5')), /frames/i);
  assert.throws(() => move(text.replaceAll('0 -40 0', '0 0 0')), /leg/i);
  assert.throws(() => move(text.replace('Time: 0.1', 'Time: 1e12')), /duration/i);
  assert.throws(() => move(text.replace('Time: 0.1', 'Time: 1e-12')), /duration/i);
  assert.throws(() => move(text, { from: NaN }), /time/i);
  assert.throws(() => move(text, { still: -1 }), /still/i);
});

test('BVH position channels add to the rest offset for root and child joints', () => {
  const reference = move(capture());
  assert.deepEqual(reference.frames[0].slice(0, 3), [0, 619, 0]);
  assert.deepEqual(move(capture({ offset: 100, y: 0 })).frames, reference.frames);
  assert.deepEqual(move(capture({ translated: true })).frames, reference.frames);
});

test('stationary loops and one-shots play in place but cannot drive a path', () => {
  const p = person().at([1, 2, 3]);
  for (const loop of [true, false]) {
    const still = move(capture(), { loop });
    assert.equal(still.heights, 0);
    assert.equal(p.perform(still, 0.25), p);
    close(p.feet[0].getWorldDirection(new Vector3()), new Vector3(1, 0, 1).normalize());
    for (const s of [0, -1, 1]) {
      rejects(() => p.follow(road, s, still), /stride|loop/i);
      assert.deepEqual(p.position.toArray(), [1, 2, 3]);
    }
  }
  const moving = move(capture({ speed: 10 }), { loop: true });
  assert.ok(moving.heights > 0);
  assert.equal(p.follow(road, 1, moving), p);
});

test('invalid distances and strides fail before walking any part of the path', () => {
  const p = person();
  rejects(() => p.follow(road, 0, []), /loop|stride/i);
  for (const heights of [NaN, Infinity, -1, 0]) {
    rejects(() => p.follow(road, 0, [...run, { ...run[0], heights }]), /stride/i);
  }
  for (const s of [null, NaN, Infinity, -Infinity, 1e100]) {
    rejects(() => p.follow(road, s, run), /distance|stride/i);
  }
  rejects(() => p.follow(road, 0, { ...run[0], loop: false }), /loop/i);
  rejects(() => p.follow(road, 1, { ...run[0], heights: Number.MIN_VALUE }), /stride/i);
});

test('smooth paths reject invalid steps and excessive interpolation before sampling', () => {
  const points = [[0, 0], [0, 3], [4, 3]];
  for (const step of [0, -1, NaN, Infinity]) {
    rejects(() => path(points, { step }), /positive finite step/i);
  }
  for (const step of [1e-8, Number.MIN_VALUE]) {
    rejects(() => path(points, { step }), /segments.*step/i);
  }
  rejects(() => path([[0, 0], [0, Infinity], [4, 3]]), /finite length/i);
});

test('path sampling preserves curved travel, straight extrapolation and unused steps', () => {
  const points = [[0, 0], [0, 3], [4, 3]];
  const curve = path(points, { step: 0.2 });
  close(curve.at(0).pos, new Vector3(0, 0, 0));
  close(curve.at(curve.length).pos, new Vector3(4, 0, 3));
  close(curve.at(2).pos, new Vector3(-0.2298323474721698, 0, 1.9853140913991592));
  assert.ok(Math.abs(curve.at(2).yaw + 4.165773939669993) < 1e-8);
  const line = path(points, { smooth: false, step: 0 });
  assert.equal(line.length, 7);
  close(line.at(-1).pos, new Vector3(0, 0, -1));
  close(line.at(8).pos, new Vector3(5, 0, 3));
  assert.equal(line.at(3).yaw, 90);
  assert.equal(path(points.slice(0, 2), { step: 0 }).length, 3);
});

test('follow samples and validates the path once before changing the figure', () => {
  const p = person().at([1, 2, 3], 37).sit();
  for (const way of [
    path([[0, 0]]), path([[1, 1], [1, 1]]),
    { at: () => ({ pos: new Vector3(1, NaN, 3), yaw: 0 }) },
    { at: () => ({ pos: new Vector3(), yaw: Infinity }) },
    { at: () => ({ pos: new Vector3(), yaw: 1e308 }) },
    { at: () => ({ pos: { toArray: () => [1, 2] }, yaw: 0 }) },
  ]) {
    rejectsUnchanged(p, () => p.follow(way, 1, run[0]), /path/i);
  }
  let calls = 0;
  const once = {
    at(s) {
      calls += 1;
      assert.ok(p.seated);
      return { pos: new Vector3(s, 0, 4), yaw: 90 };
    },
  };
  p.follow(once, -2, run[0]);
  assert.equal(calls, 1);
  close(p.position, new Vector3(-2, 0, 4));
  close(p.node.getWorldDirection(new Vector3()), new Vector3(1, 0, 0));
  assert.equal(p.seated, null);
  p.follow({ at: (s) => ({ pos: new Vector3(0, 0, s) }) }, 2, run[0]);
  close(p.position, new Vector3(0, 0, 2));
  close(p.node.getWorldDirection(new Vector3()), new Vector3(1, 0, 0));
  rejectsUnchanged(p, () => p.follow(path([[1, 1], [1, 1]]), 1, run[1]), /path/i);
});

test('a rejected bone layout leaves both seated and captured figures unchanged', () => {
  const p = person().at([1, 2, 3], 37).sit();
  for (const replacement of ['crown', 'other', 'hips']) {
    const bad = { ...run[0], bones: run[0].bones.with(-1, replacement) };
    rejectsUnchanged(p, () => p.perform(bad, 0), /bone/i);
    rejectsUnchanged(p, () => p.follow(road, 1, bad), /bone/i);
  }
  const edited = { ...run[0], bones: run[0].bones.slice() };
  p.perform(edited, 0.5).look(5);
  edited.bones[0] = 'crown';
  rejectsUnchanged(p, () => p.perform(edited, 0), /bone/i);
  rejectsUnchanged(p, () => p.perform([run[0], edited], 0.5), /bone/i);
});

test('a finite sample that overflows when scaled to the figure is rejected atomically', () => {
  const p = person({ height: 2000 }).perform(run[0], 0.25);
  const frames = [run[0].frames[0].with(1, Number.MAX_VALUE)];
  rejectsUnchanged(p, () => p.follow(road, 0, { ...run[0], frames }), /finite/i);
});

test('bone names still determine the coordinate order in a saved move', () => {
  const m = run[0];
  const bones = [...m.bones].reverse();
  const frames = m.frames.map((row) => [
    ...row.slice(0, 3),
    ...bones.flatMap((name) => {
      const start = 3 + 3 * m.bones.indexOf(name);
      return row.slice(start, start + 3);
    }),
  ]);
  const p = person().perform(m, 0.25);
  const expected = state(p);
  p.perform({ ...m, bones, frames }, 0.25);
  assert.deepEqual(state(p), expected);
});

test('time cannot be coerced before a medley chooses or blends its loops', () => {
  const p = person().sit();
  for (const moves of [run[0], run]) {
    for (const time of [null, false, true, [], '0.5', NaN, Infinity, undefined]) {
      rejectsUnchanged(p, () => p.perform(moves, time), /finite time/i);
    }
  }
  assert.doesNotThrow(() => p.perform(run, 0));
  assert.doesNotThrow(() => p.perform(run, -0.5));
});

test('invalid times and saved samples fail before changing the pose', () => {
  const p = person().perform(run[0], 0.5);
  const before = p.focus();
  assert.throws(() => p.perform(run, NaN), /finite time/i);
  assert.throws(() => p.lean(0, Infinity), /finite angles/i);
  assert.throws(() => p.perform([], 0), /one move/i);
  assert.throws(() => p.perform({ ...run[0], loop: false, seconds: 0 }, 0), /duration/i);
  assert.throws(() => p.perform({ ...run[0], frames: [[0, 0, 0]] }, 0), /coordinates/i);
  for (const value of [null, NaN, Infinity]) {
    const frame = run[0].frames[0].slice();
    frame[0] = value;
    assert.throws(() => p.perform({ ...run[0], frames: [frame] }, 0), /finite/i);
  }
  const broken = run[0].frames[0].slice();
  broken.fill(0, 3, 6);
  assert.throws(() => p.perform({ ...run[0], frames: [broken] }, 0), /direction.*spine/i);
  close(p.focus(), before);
});

test('a captured figure needs both arms, both legs and positive height', () => {
  for (const arms of [false, 'left', ['right']]) {
    assert.throws(() => person({ arms }), /arm/i);
  }
  assert.throws(() => person({ legs: false }), /leg/i);
  assert.throws(() => person({ height: 0 }), /height/i);
  person({ arms: ['right', 'left'] }).perform(run, 0);
});

test('each of the four bundled runs follows the path with the recorded foot directions', () => {
  const p = person();
  assert.equal(run.length, 4);
  for (const m of run) {
    for (let i = 0; i < m.frames.length; i += 1) {
      const phase = i / m.frames.length;
      const s = phase * m.heights * p.h;
      p.follow(road, s, m);
      p.node.updateMatrixWorld(true);
      p.node.traverse((node) => assert.ok(node.matrixWorld.elements.every(Number.isFinite)));
      const pose = poseOf(m, phase);
      close(hips(p), pose.hips.multiplyScalar(p.h).add(new Vector3(0, 0, s)));
      close(p.feet[0].getWorldDirection(new Vector3()), pose.leftFoot);
      close(p.feet[1].getWorldDirection(new Vector3()), pose.rightFoot);
    }
  }
});

test('seeded stride boundaries work in both directions', () => {
  for (const direction of [1, -1]) {
    let distance = 0;
    for (let i = 0; i < 12; i += 1) {
      const index = direction > 0 ? i : -1 - i;
      const length = run[hash(7, index) % run.length].heights;
      const phase = loops(run, direction * (distance + 0.25 * length), 7);
      assert.ok(Math.abs(phase - direction * (i + 0.25)) < 1e-10);
      distance += length;
    }
  }
});

test('seeking between captured and resting shots leaves no visible feet or pose history', () => {
  const film = small({
    build(k) {
      small().build({ ...k, person: (name) => k.person(name, { captured: true }) });
    },
    shots: ([walk, stop]) => [{
      ...walk,
      act(t, w) { w.maya.follow(road, 3 * t, run, { seed: 7 }).look(10); },
    }, stop],
  });
  const scene = new Stage(film);
  const { maya } = scene.world;
  const snapshot = (frame) => {
    scene.frame(frame);
    const state = [];
    maya.node.traverse((node) => state.push([node.visible, node.matrixWorld.toArray()]));
    return state;
  };
  const stop = scene.film.shots[1].start;
  const rest = snapshot(stop);
  const running = snapshot(23);
  assert.ok(maya.feet.every((foot) => foot.visible));
  snapshot(45);
  assert.deepEqual(snapshot(stop), rest);
  assert.ok(maya.feet.every((foot) => foot.visible));
  assert.equal(maya.playing, false);
  assert.deepEqual(snapshot(23), running);
});

test('a new frame restores shoes on both ankles in a manual pose', () => {
  const p = person();
  for (const pose of [() => {}, () => p.step(1), () => p.sit(), () => p.crouch()]) {
    p.perform(run[0], 0.25);
    assert.ok(p.playing);
    p.reset();
    pose();
    assert.equal(p.playing, false);
    assert.equal(p.capture, null);
    p.feet.forEach((foot, i) => {
      assert.ok(foot.visible);
      const leg = p.legs[i];
      close(leg.b.localToWorld(new Vector3(0, leg.lower / 2, 0)),
        foot.localToWorld(new Vector3(0, 0, -0.035 * p.h)));
    });
  }
  p.perform(run[0], 0.25);
  assert.equal(p.seated, null);
});

test('placing a foot after capture keeps the ankle connected and hip fixed', () => {
  const p = person().perform(run[0], 0.25);
  rejectsUnchanged(p, () => p.foot('left', [0.1, 0.2, 0.1]), /moves as recorded/);
  p.reset();
  const leg = p.legs[0];
  const hip = () => leg.a.localToWorld(new Vector3(0, -leg.upper / 2, 0));
  const before = hip();
  p.foot('left', [0.1, 0.2, 0.1]);
  const ankle = leg.b.localToWorld(new Vector3(0, leg.lower / 2, 0));
  close(hip(), before);
  close(ankle, new Vector3(0.1, 0.2 + 0.03 * p.h, 0.1));
  close(ankle, p.feet[0].localToWorld(new Vector3(0, 0, -0.035 * p.h)));
});

test('parallel and nearly parallel knee hints preserve both leg lengths and endpoints', () => {
  const p = person({ height: 2 });
  const { a, b, upper, lower } = p.legs[0];
  const end = (mesh, y) => mesh.localToWorld(new Vector3(0, y, 0));
  for (const z of [0.5, 0.500001, 0.5 - 1e-13, 0.5 + 1e-13, -0.5]) {
    p.reset();
    const root = end(a, -upper / 2);
    const target = new Vector3(z > 0 ? 0.3 : -0.1, z > 0 ? 1.378 : 0.978, z);
    p.foot('left', target);
    close(end(a, -upper / 2), root);
    close(end(a, upper / 2), end(b, -lower / 2));
    close(end(b, lower / 2), target.clone().add(new Vector3(0, 0.06, 0)));
    close(end(b, lower / 2), p.feet[0].localToWorld(new Vector3(0, 0, -0.07)));
  }
});

test('lean refuses angles that overflow during conversion without moving the figure', () => {
  const p = person().lean(5, 7);
  rejectsUnchanged(p, () => p.lean(1e308), /finite angles/i);
  rejectsUnchanged(p, () => p.lean(0, -1e308), /finite angles/i);
});

test('a captured spine rejects incompatible manual changes without losing the pose', () => {
  const p = person().at([1, 2, 3], 37).perform(run[0], 0.25);
  const pivot = hips(p);
  for (const refused of [() => p.lean(10, 5), () => p.sit(), () => p.crouch(),
    () => p.step(1), () => p.go(road, 2)]) {
    rejectsUnchanged(p, refused, /moves as recorded/);
    assert.ok(p.playing);
    close(p.middle(), pivot);
  }
  const initial = p.focus();
  p.look(10, 5);
  assert.ok(p.focus().distanceTo(initial) > 0);
  close(p.middle(), pivot);
});

test('prefix removal keeps normalized BVH joint names unique', () => {
  const text = capture();
  const prefix = text.replace(/(ROOT|JOINT) (\w+)/g, '$1 a:b:$2');
  assert.deepEqual(move(prefix), move(text));
  const collision = prefix.replace('JOINT a:b:LeftToeBase', 'JOINT x:RightToeBase');
  assert.throws(() => move(collision), /duplicate BVH joint/i);
});

test('the move importer preserves its sources and the last good file', (t) => {
  const dir = mkdtempSync(join(tmpdir(), 'previs-capture-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const src = join(dir, 'test.bvh');
  const hard = join(dir, 'hard.js');
  const sym = join(dir, 'sym.js');
  const out = join(dir, 'moves.js');
  const broken = join(dir, 'bad.bvh');
  writeFileSync(src, capture());
  writeFileSync(broken, 'bad data');
  linkSync(src, hard);
  symlinkSync(src, sym);
  const command = (dest, ...more) => spawnSync(process.execPath,
    [fileURLToPath(new URL('../cli.mjs', import.meta.url)), 'move', src, ...more, '--out', dest],
    { encoding: 'utf8', timeout: 10000 });
  for (const dest of [src, hard, sym]) {
    const failed = command(dest);
    assert.equal(failed.status, 2);
    assert.match(failed.stderr, /source recording|regular output file/);
    assert.equal(readFileSync(src, 'utf8'), capture());
  }
  assert.equal(command(out).status, 0);
  const saved = readFileSync(out);
  chmodSync(out, 0o444);
  const blocked = command(out, '--credit', 'changed');
  assert.equal(blocked.status, 2);
  assert.deepEqual(readFileSync(out), saved);
  chmodSync(out, 0o644);
  assert.equal(command(out, broken).status, 2);
  assert.deepEqual(readFileSync(out), saved);
  assert.equal(command(out, '--credit', 'test').status, 0);
  assert.match(readFileSync(out, 'utf8'), /"credit":"test"/);
});

test('roundoff either side of zero preserves the first pose of a loop', () => {
  const epsilon = 0.3 - 0.2 - 0.1;
  assert.ok(epsilon < 0);
  const p = person();
  const feet = (move, s) => {
    p.follow(road, s, move);
    return p.feet.map((foot) => foot.getWorldPosition(new Vector3()));
  };
  for (const move of [...run, run]) {
    const origin = feet(move, 0);
    for (const x of [epsilon, -epsilon, Number.MIN_VALUE, -Number.MIN_VALUE, -1e-12, 1e-12]) {
      feet(move, x).forEach((foot, i) => close(foot, origin[i]));
    }
  }
});

test('a missing rest offset or malformed motion label cannot silently change the move', () => {
  const text = capture();
  assert.throws(() => move(text.replace(/OFFSET [^C]+CHANNELS 6/, 'CHANNELS 6')), /OFFSET/);
  assert.throws(() => move(text.replace('Frames:', 'Duration:')), /header/i);
  assert.throws(() => move(text.replace('Frame Time:', 'Other Unit:')), /header/i);
  assert.throws(() => move(text.replace('End Site', 'End Joint')), /End Site/);
});
