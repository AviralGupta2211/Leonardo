// Recorded movement: from a BVH file to a move, and from a move to a figure that walks on its feet.
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { after, test } from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { Vector3 } from 'three';
import { path } from '../kit/index.js';
import { loops, medley, poseOf, splice } from '../kit/capture.js';
import { Stage } from '../kit/stage.js';
import { BONES, move, parse } from '../lib/bvh.mjs';
import runs from '../moves/run.js';
import { small } from './small.js';

const near = (a, b, by) => assert.ok(Math.abs(a - b) <= by, `${a} is not within ${by} of ${b}`);

// A recording made by arithmetic: somebody with legs of 1 m who walks along +X, 1.2 m a stride and
// one stride a second, leaning `tiring` degrees further every second. The skeleton is as small as the reader allows.
const TREE = ['Hips', [
  ['LeftUpLeg', [0.1, 0, 0], ['LeftLeg', [0, -0.5, 0], ['LeftFoot', [0, -0.5, 0], ['LeftToeBase', [0, 0, 0.15]]]]],
  ['RightUpLeg', [-0.1, 0, 0], ['RightLeg', [0, -0.5, 0], ['RightFoot', [0, -0.5, 0], ['RightToeBase', [0, 0, 0.15]]]]],
  ['Neck', [0, 0.6, 0], ['Head', [0, 0.1, 0]]],
  ['LeftArm', [0.2, 0.5, 0], ['LeftForeArm', [0.3, 0, 0], ['LeftHand', [0.25, 0, 0]]]],
  ['RightArm', [-0.2, 0.5, 0], ['RightForeArm', [-0.3, 0, 0], ['RightHand', [-0.25, 0, 0]]]],
]];
function walker({ seconds = 3, fps = 30, prefix = '', leave = '', tiring = 0 } = {}) {
  const lines = ['HIERARCHY'];
  const order = [];
  const joint = ([name, offset, ...inside], root) => {
    if (name === leave) return;
    order.push(name);
    lines.push(`${root ? 'ROOT' : 'JOINT'} ${prefix}${name}`, '{', `OFFSET ${offset.join(' ')}`, root ? 'CHANNELS 6 Xposition Yposition Zposition Zrotation Yrotation Xrotation' : 'CHANNELS 3 Zrotation Yrotation Xrotation');
    const children = inside.filter(Array.isArray);
    children.forEach((child) => joint(child));
    if (!children.length) lines.push('End Site', '{', 'OFFSET 0 0.1 0', '}');
    lines.push('}');
  };
  joint([TREE[0], [0, 0, 0], ...TREE[1]], true);
  const count = seconds * fps;
  lines.push('MOTION', `Frames: ${count}`, `Frame Time: ${1 / fps}`);
  for (let n = 0; n < count; n += 1) {
    const phase = (2 * Math.PI * n) / fps;
    const bend = { LeftUpLeg: -30 * Math.cos(phase), RightUpLeg: 30 * Math.cos(phase) };
    lines.push(order.map((name) => (name === 'Hips' ? `${(1.2 * n) / fps} ${1 + 0.02 * Math.cos(2 * phase)} 0 0 90 ${(tiring * n) / fps}` : `0 0 ${bend[name] ?? 0}`)).join(' '));
  }
  return lines.join('\n');
}

// Somebody who plays recorded movement, alone in a yard.
function cast(options) {
  const stage = new Stage(small({ build(k) { small().build({ ...k, person: (name) => k.person(name, options) }); } }));
  const maya = stage.things.find((t) => t.name === 'maya');
  return { maya, feet() { stage.scene.updateMatrixWorld(true); return maya.feet.map((f) => f.getWorldPosition(new Vector3())); } };
}

test('a recording that is not what it says is refused', () => {
  const text = walker();
  assert.equal(parse(text).frames.length, 90);
  assert.throws(() => parse('hello'), /does not begin with HIERARCHY/);
  assert.throws(() => parse(text.replace('MOTION', 'MOTIONS')), /no MOTION part/);
  assert.throws(() => parse(text.replace('Frames: 90', 'Frames: 91')), /promises 91 frames/);
  assert.throws(() => move(walker({ leave: 'RightArm' })), /no joint called "RightArm"/);
  assert.throws(() => move(text, { from: 9 }), /nothing is left/);
  assert.equal(move(walker({ prefix: 'mixamorig:' }), { loop: true }).seconds, move(text, { loop: true }).seconds);
});

test('a loop closes, covers what the walker covered, and heads along +Z', () => {
  const walk = move(walker({ tiring: 2 }), { name: 'walk', loop: true }); // who leans further forward with every stride
  near(walk.seconds, 1, 0.035);
  near(walk.heights, 1.2 * 0.495, 0.02); // legs of 1 m belong to somebody 1 / 0.495 m tall
  const n = walk.frames.length;
  // Nothing but the leaning moves the head, and the leaning is shared out over the whole loop.
  for (let i = 0; i < n; i += 1) near(poseOf(walk, i / n).crown.distanceTo(poseOf(walk, (i + 1) / n).crown), 0, 0.005);
  const start = poseOf(walk, 0);
  assert.ok(start.leftThigh.z > 0.25 && start.rightThigh.z < -0.25, 'it begins with the left leg ahead');
  assert.equal(walk.frames.every((f) => f.length === 3 + 3 * (Object.keys(BONES).length + 1)), true);
});

test('a move without a loop runs once and then holds', () => {
  const once = move(walker(), { from: 0.5, to: 1.5 });
  near(once.seconds, 1, 0.035);
  assert.deepEqual(poseOf(once, 9), poseOf(once, once.seconds));
  assert.throws(() => move(walker({ seconds: 1 }), { loop: true, to: 0.3 }), /repeat|nothing is left/);
});

test('planted feet stay where they are, whatever the height of the person', () => {
  const pace = 4.4;
  for (const height of [1.2, 1.75, 2]) {
    const { maya, feet } = cast({ captured: true, height });
    const seen = [[], []];
    for (let i = 0; i < 480; i += 1) { maya.follow(path([[0, 0], [40, 0]]), (pace * i) / 120, runs, { seed: 3 }); feet().forEach((p, side) => seen[side].push(p)); }
    for (const spots of seen) {
      const low = Math.min(...spots.map((p) => p.y));
      assert.ok(low > -0.03 * height && low < 0.05 * height, `the lowest foot is at ${low.toFixed(3)} m`);
      const speeds = spots.slice(1).map((p, i) => ({ down: Math.max(p.y, spots[i].y) < low + 0.02 * height, v: 120 * p.distanceTo(spots[i]) })).filter((s) => s.down).map((s) => s.v).sort((a, b) => a - b);
      assert.ok(speeds.length > 20 && speeds[speeds.length >> 1] < 0.2 * pace, `a planted foot slides at ${speeds[speeds.length >> 1].toFixed(2)} m/s`);
    }
  }
});

test('any frame can be asked for first, and no two strides are alike', () => {
  const pose = (at) => { const { maya, feet } = cast({ captured: true }); maya.follow(path([[0, 0], [90, 0]]), at, runs, { seed: 5 }); return feet().map((p) => p.toArray()); };
  const { maya, feet } = cast({ captured: true });
  for (const s of [3, 14, 7.7]) maya.follow(path([[0, 0], [90, 0]]), s, runs, { seed: 5 });
  assert.deepEqual(feet().map((p) => p.toArray()), pose(7.7));
  const strides = new Set(Array.from({ length: 12 }, (_, n) => medley(runs, n + 0.5, 5).leftShin.toArray().map((x) => x.toFixed(2)).join()));
  assert.ok(strides.size >= 3, `${strides.size} kinds of stride in twelve`);
  for (const s of [-4, 0, 3.3, 41]) near(loops(runs, s + 1e-9, 5), loops(runs, s, 5), 1e-6);
});

test('only somebody made for it can play recorded movement', () => {
  const { maya } = cast({ arms: true, legs: true });
  assert.throws(() => maya.perform(runs, 0), /make them with captured: true/);
});

test('somebody made for it can also stand and sit, with shoes on their feet', () => {
  const height = 1.7;
  const { maya, feet } = cast({ captured: true, height });
  const shoes = () => feet().map((p) => p.toArray().map((x) => Number(x.toFixed(6))));
  maya.reset();
  maya.at([2, 0, 1], 90); // facing +X, so their left is -Z
  const stood = shoes();
  for (const [i, [x, y, z]] of stood.entries()) { near(x, 2 + 0.035 * height, 0.01); near(y, 0.03 * height, 0.01); near(z, 1 + (i ? 1 : -1) * 0.05 * height, 0.01); }
  maya.perform(runs, 0.3);
  assert.notDeepEqual(shoes(), stood);
  maya.reset();
  assert.deepEqual(shoes(), stood, 'nothing of the run is left in the next frame');
  maya.sit(0.45, { ahead: 0.4 }).lean(20);
  for (const [x, y] of shoes()) { near(x, 2 + 0.4 + 0.035 * height, 0.01); near(y, 0.03 * height, 0.01); }
  maya.reset();
  assert.throws(() => maya.perform(runs, 0).lean(5), /maya moves as recorded, so lean cannot be added/);
  assert.throws(() => maya.perform(runs, 0).sit(), /sit or crouch cannot be added/);
});

const folder = mkdtempSync(join(tmpdir(), 'previs-move-'));
after(() => rmSync(folder, { recursive: true }));

test('the move command writes a file that a film can load', async () => {
  const run = (...args) => { const { status, stdout, stderr } = spawnSync(process.execPath, [fileURLToPath(new URL('../cli.mjs', import.meta.url)), 'move', ...args], { encoding: 'utf8' }); return { status, said: stdout + stderr }; };
  const [one, two, out] = ['walk.bvh', 'stroll.bvh', 'new/walk.js'].map((name) => join(folder, name));
  writeFileSync(one, walker());
  writeFileSync(two, walker({ seconds: 4 }));
  const made = run(one, two, '--loop', '--out', out, '--credit', 'made by arithmetic');
  assert.equal(made.status, 0, made.said);
  assert.match(made.said, /walk: \S+ s, a loop that covers/);
  const { default: moves } = await import(pathToFileURL(out).href);
  assert.deepEqual(moves.map((m) => [m.name, m.credit, m.loop]), [['walk', 'made by arithmetic', true], ['stroll', 'made by arithmetic', true]]);
  assert.match(run(one, '--out', out).said, /add --credit/);
  for (const [args, message] of [[[one], /needs --out/], [['none.bvh', '--out', out], /no such recording: none.bvh/], [[one, '--out', out, '--from', '2', '--to', '1'], /walk.bvh: nothing is left/], [[one, '--out', out, '--width', '3'], /move takes no --width/]]) {
    const { status, said } = run(...args);
    assert.match(said, message);
    assert.equal(status, 2);
  }
});

test('two recordings joined are one movement, without a jump where they meet', () => {
  const walk = (tiring) => move(walker({ seconds: 4, tiring }), { name: `walk ${tiring}`, credit: `walker ${tiring}` });
  const [one, two] = [walk(0), walk(4)];
  const both = splice([[one, 0, 1.5], [two, 2, 3.5]], 0.3);
  near(both.seconds, 2.7, 0.04); // each piece is 1.5 s, and they share 0.3 s
  assert.equal(both.credit, 'walker 0; walker 4');
  const step = (m, i) => Math.hypot(m.frames[i + 1][0] - m.frames[i][0], m.frames[i + 1][2] - m.frames[i][2]);
  const steps = both.frames.slice(1).map((_, i) => step(both, i));
  assert.ok(Math.max(...steps) < 2 * Math.max(...one.frames.slice(1).map((_, i) => step(one, i))), 'nobody jumps');
  assert.throws(() => splice([[move(walker(), { loop: true })], [two, 0, 1]]), /does not repeat|do not repeat/);
  assert.throws(() => splice([[one, 0, 0.2], [two, 0, 1]], 0.3), /too short/);
});
