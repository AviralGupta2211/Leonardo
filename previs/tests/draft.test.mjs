// The draft side: a film becomes a stage, facts, faults, prompts and a plan. Nothing is drawn here.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import * as THREE from 'three';
import { cam, distance, keyed, path, ramp } from '../kit/index.js';
import { Stage } from '../kit/stage.js';
import { collect, measure } from '../kit/measure.js';
import { check } from '../lib/check.mjs';
import { codeOf } from '../lib/drawn.mjs';
import { brief, factsOf, study } from '../lib/facts.mjs';
import { planOf } from '../lib/plan.mjs';
import { compile, keyPrompt, lint, pieces, sheetPrompt } from '../lib/prompt.mjs';
import { gaze, shareWords } from '../lib/words.mjs';
import { be, colourName } from '../lib/words.mjs';
import runs from '../moves/run.js';
import { small, withShot } from './small.js';

function read(film) {
  const stage = new Stage(film);
  const studies = study(stage);
  const facts = studies.map((s) => { const f = factsOf(stage, s); return { ...f, brief: brief(f) }; });
  return { stage, film: stage.film, studies, facts };
}
const faults = (film) => { const { stage, studies, facts } = read(film); return check(stage, studies, facts).shots.flatMap((s) => s.found.filter((f) => f.level !== 'note').map((f) => `${s.index} ${f.rule}`)); };
const near = (a, b, by = 1e-6) => assert.ok(Math.abs(a - b) <= by, `${a} is not within ${by} of ${b}`);

// ------------------------------------------------------------------------------------------------
// Time
// ------------------------------------------------------------------------------------------------
test('shots follow each other without a gap, and short ones get a tail', () => {
  const { film } = read(small());
  assert.deepEqual(film.shots.map((s) => [s.start, s.end, s.tail]), [[0, 95, 0], [96, 167, 24]]);
  assert.equal(film.frames, 168);
  assert.equal(read(withShot(2, { seconds: 4.5 })).film.shots[1].tail, 12);
});

test('mistakes in a film file are named', () => {
  const wrong = [
    [small({ cast: { crate: { label: 'the crate' } } }), /crate needs a colour/],
    [small({ cast: { lid: { colour: '#ffffff', part: 'box' } } }), /lid is part of "box", which is not in the cast/],
    [withShot(1, { seconds: 2.03 }), /not a whole number of frames/],
    [withShot(2, { says: [{ who: 'leo', line: 'Hi', at: 0, to: 1 }] }), /"leo" speaks but is not in the cast/],
    [withShot(2, { says: [{ who: 'maya', line: 'Hi', at: 2, to: 4 }] }), /inside the shot/],
    [withShot(1, { camera: undefined }), /needs a camera/],
    [withShot(1, { id: 'stop' }), /same id/],
    [small({ places: { crate: { is: 'a crate' } } }), /"crate" is a place and also in the cast/],
    [small({ places: { yard: { is: 'a yard', shapes: { roof: 'tiles' } } } }), /there is no k.set\('roof'\)/],
    [withShot(1, { place: 'yrad' }), /no place called "yrad"/],
    [withShot(1, { action: [{ does: 'She turns' }] }), /each action needs does, and at/],
    [withShot(1, { unseen: ['lid'] }, { cast: { lid: { colour: '#ffffff' } } }), /"lid" is unseen but never built/],
    [small({ sheets: [{ id: 'x', of: 'mya', kind: 'person' }] }), /"mya", which is neither in the cast nor a place/],
    [small({ sheets: [{ id: 'x', of: 'maya', kind: 'poster' }] }), /kind must be one of person/],
  ];
  for (const [film, message] of wrong) assert.throws(() => new Stage(film), message);
});

test('an option that does not exist is refused, not ignored', () => {
  const built = (make) => () => new Stage(small({ build(k) { small().build(k); make(k); }, cast: { lid: { colour: '#ffffff' } } }));
  const wrong = [
    [() => cam.frame('maya', { distance: 3 }), /cam.frame has no option "distance"/],
    [() => cam.frame('maya', { size: 'medium shot' }), /no shot size called "medium shot"/],
    [() => cam.frame('maya', { looks: 'camera' }), /looks is 'left' or 'right'/],
    [() => cam.still({ pos: [0, 1, 2] }), /cam.still needs look/],
    [() => cam.orbit('maya', { radius: 3 }), /cam.orbit needs from/],
    [() => cam.handheld(cam.still({ pos: [0, 1, 2], look: [0, 0, 0] }), { shake: 1 }), /no option "shake"/],
    [built((k) => k.set('bench').box({ size: [1, 1, 1], color: '#ff0000' })), /a box has no option "color": it takes at, turn, colour/],
    [built((k) => k.set('bench').box({ at: [1, 1, 1] })), /a box needs size/],
    [built((k) => k.set('bench').bar({ from: [0, 0, 0], to: [0, 1, 0], at: [1, 0, 0] })), /a bar has no option "at"/],
    [built((k) => k.thing('lid', { height: 2 })), /the thing "lid" has no option "height"/],
  ];
  for (const [make, message] of wrong) assert.throws(make, message);
  const [, door] = new Stage(small({ build(k) { small().build(k); return { door: k.set('house').part({ name: 'door', tone: 0 }) }; } })).sets;
  assert.equal(door.node.children[0].name, 'door');
});

test('a shot gets a new code when what it shows changes, and only then', () => {
  const codes = (film) => { const stage = new Stage(film); return stage.film.shots.map((s) => codeOf(stage, s)); };
  const [walk, stop] = codes(small());
  assert.deepEqual(codes(small()), [walk, stop]);
  assert.deepEqual(codes(withShot(2, { action: [{ at: 0, does: 'She waits' }] })), [walk, stop], 'words are not drawn');
  const [one, two] = codes(withShot(2, { camera: cam.frame('maya', { size: 'medium close-up', lens: 50, looks: 'right', turn: 26 }) }));
  assert.ok(one === walk && two !== stop, 'only the second camera moved');
  const box = (at) => small({ build(k) { small().build(k); k.set('box').box({ size: [1, 1, 1], at }); } });
  assert.deepEqual(codes(box([0, 0.5, 30])), [walk, stop], 'it stands behind both cameras');
  assert.notEqual(codes(box([-2, 0.5, -3]))[0], walk);
  assert.notEqual(codes(small({ cast: { maya: { label: 'Maya', class: 'person', colour: '#c83131' } } }))[0], walk);
});

test('any frame can be asked for in any order and is always the same', () => {
  const stage = new Stage(small());
  const state = (n) => { stage.frame(n); return JSON.stringify([stage.camera.matrixWorld.elements, ...stage.things.map((t) => t.node.matrixWorld.elements)]); };
  const once = [0, 40, 100, 150].map(state);
  assert.deepEqual([150, 100, 40, 0].map(state).reverse(), once);
});

test('a tail goes on where its shot stops', () => {
  const stage = new Stage(small());
  stage.frame(95);
  const before = stage.world.maya.position.x;
  stage.frame(96, 1);
  near(stage.world.maya.position.x - before, 1.2 / 24, 1e-3);
});

test('distance is exact while speed changes', () => {
  near(distance(2, [[0, 0], [4, 8]]), 4); // half of a steady gain to 8 m/s over 4 s
  near(distance(5, [[0, 2], [1, 0]]), 1); // stopped at 1 m and stays there
  near(keyed(1.5, [[1, 0], [2, 10]]), 5);
  assert.deepEqual([ramp(0, 1, 2), ramp(1.5, 1, 2), ramp(9, 1, 2)], [0, 0.5, 1]);
});

// ------------------------------------------------------------------------------------------------
// Facts
// ------------------------------------------------------------------------------------------------
test('facts are read from the scene', () => {
  const [one, two] = read(small()).facts;
  assert.equal(one.camera.moves.length, 0);
  assert.equal(one.subjects.find((s) => s.main).name, 'maya');
  assert.ok(one.subjects.find((s) => s.main).travel > 0.2, 'she walks to the right');
  assert.deepEqual(two.subjects.find((s) => s.main).size, ['medium close-up', 'medium close-up']);
  near(two.subjects.find((s) => s.main).facing[0], 25, 3);
});

test('a frame is composed the same on a hill, and around a thing as around a person', () => {
  const lifted = (y) => read(small({
    build(k) { small().build(k); k.set('hill').box({ size: [30, 0.2, 30], at: [0, y - 0.1, 0] }); },
    shots: ([walk]) => [{ ...walk, act(t, w) { w.maya.at([0, y, 0], 90); w.crate.at([2.6, y, -1.5]); }, camera: cam.frame('maya', { size: 'full', lens: 50, height: 1.2 }) }] })).facts[0];
  assert.deepEqual([0, 20].map((y) => lifted(y).camera.height), [[1.2, 1.2], [1.2, 1.2]]);
  assert.deepEqual(lifted(20).subjects[0].height, lifted(0).subjects[0].height);
  const { subjects } = read(withShot(1, { main: 'crate', act(t, w) { w.maya.at([-6, 0, -4], 90); w.crate.at([0, 0, 0], 20); }, camera: cam.frame('crate', { size: 'full', lens: 50 }) })).facts[0];
  const crate = subjects.find((s) => s.main);
  assert.equal(crate.size[0], 'full shot');
  near(crate.y[0], 0.5, 0.02);
});

test('a roll that is part of the move is not a shaking hand', () => {
  const held = (camera) => read(withShot(1, { camera })).facts[0].camera;
  const roll = cam.through([{ at: 0, pos: [0, 1.5, 9], look: [0, 1.1, 0] }, { at: 4, pos: [0, 1.5, 9], look: [0, 1.1, 0], roll: 12 }]);
  assert.deepEqual([held(roll).steadiness, held(roll).moves[0].name], ['locked', 'roll clockwise']);
  assert.equal(held(cam.handheld(roll, { amount: 0.2 })).steadiness, 'subtle handheld');
  const own = cam.handheld(cam.still({ pos: [0, 1.5, 9], look: [0, 1.1, 0] }), { amount: 1, steps: 2 });
  assert.equal(held((t, w, s) => own(t, w, s)).steadiness, 'handheld, walking', 'a rig that somebody wrote shakes too');
});

test('camera moves get their names', () => {
  const stands = (t, w) => { w.maya.at([0, 0, 0], 90); w.crate.at([2.6, 0, -1.5], 20); };
  const named = (camera, act = stands) => read(withShot(1, { camera, act })).facts[0].camera.moves.map((m) => m.name);
  const to = (pos, look) => cam.through([{ at: 0, pos: [0, 1.5, 9], look: [0, 1.5, 0] }, { at: 4, pos, look }]);
  assert.deepEqual(named(cam.still({ pos: [0, 1.5, 9], look: [0, 1.5, 0] })), []);
  assert.deepEqual(named(to([0, 1.5, 5], [0, 1.5, 0])), ['push in']);
  assert.deepEqual(named(to([2, 1.5, 9], [2, 1.5, 0])), ['truck right']);
  assert.deepEqual(named(to([0, 1.5, 9], [4, 1.5, 0])), ['pan right']);
  assert.deepEqual(named(cam.still({ pos: [0, 1.5, 9], look: [0, 1.5, 0] }), small().shots[0].act), [], 'she walks and the camera does not');
  assert.deepEqual(named(to([4.8, 1.5, 9], [4.8, 1.5, 0]), small().shots[0].act), ['track alongside']);
  assert.deepEqual(named(cam.orbit([0, 1.5, 0], { radius: 6, from: 0, to: 60 })).slice(0, 1), ['orbit to the right']);
});

test('a road follows its way, as wide as asked and facing up', () => {
  const way = path([[0, 0, 0], [0, 1, 20], [10, 1, 30]]);
  const film = small({ build(k) { small().build(k); k.set('road', { tone: 0.2 }).ribbon({ way, width: 4 }); } });
  const { position, normal } = new Stage(film).sets.find((s) => s.node.name === 'road').node.children[0].geometry.attributes;
  for (let i = 0; i < position.count; i += 2) {
    const [left, right] = [0, 1].map((j) => new THREE.Vector3().fromBufferAttribute(position, i + j));
    near(left.distanceTo(right), 4, 1e-4);
    near(left.lerp(right, 0.5).distanceTo(way.at((way.length * i) / (position.count - 2)).pos), 0.04, 1e-3);
    assert.ok(normal.getY(i) > 0.9);
  }
  assert.ok(position.getX(0) > 0, 'the first of each pair is on the left of somebody who walks it');
});

test('somebody who sits keeps hips on the seat and feet on the rest, however they lean', () => {
  const sitter = (pose) => small({
    build(k) { small().build(k); k.thing('bike', { tall: 1 }).box({ size: [0.3, 0.1, 1], at: [0, 0.75, 0] }); k.person('leo', { legs: true }); },
    cast: { bike: { label: 'the bike', colour: '#30a050' }, leo: { label: 'Leo', class: 'person', colour: '#8040c0' } },
    shots: (shots) => shots.map((s) => ({ ...s, act(t, w) { s.act(t, w); w.bike.at([-1, 0, 1], 90); pose(w.leo.at([-1, 0, 1], 90)); } })),
  });
  const pegs = { ahead: 0.1, rest: 0.3, apart: 0.4 };
  for (const lean of [0, 25]) {
    const film = sitter((leo) => leo.sit(0.8, pegs).lean(lean));
    const stage = new Stage(film);
    stage.frame(0);
    const { leo } = stage.world;
    const ends = (mesh, y) => mesh.localToWorld(new THREE.Vector3(0, y, 0));
    leo.node.updateWorldMatrix(true, true);
    const [thigh, shin] = [leo.legs[0].a, leo.legs[0].b];
    const hip = ends(thigh, -(0.24 * 1.7) / 2);
    const foot = ends(shin, (0.255 * 1.7) / 2);
    near(hip.y, 0.8 + 0.045 * 1.7, 0.02);
    near(foot.y, 0.3 + 0.03 * 1.7, 0.02);
    near(foot.x, -1 + 0.1, 0.02);
    assert.ok(!faults(film).some((f) => /nothing/.test(f)), `leaning ${lean}: ${faults(film)}`);
  }
  assert.ok(faults(sitter((leo) => leo.sit(1.6, pegs))).includes('1 stands on nothing'), 'a seat with nothing under it is found');
  // Crouching is on the feet, so it needs no seat.
  const low = sitter((leo) => leo.at([2, 0, 1], 90).crouch(1).lean(30));
  const stage = new Stage(low);
  stage.frame(0);
  near(stage.world.leo.middle().y, 0.2 * 1.7, 0.01);
  near(stage.world.leo.legs[0].b.localToWorld(new THREE.Vector3(0, (0.255 * 1.7) / 2, 0)).y, 0.03 * 1.7, 0.02);
  assert.ok(!faults(low).some((f) => /nothing/.test(f)), `${faults(low)}`);
  assert.throws(() => new Stage(small({ build(k) { small().build(k); k.person('leo').sit(0.5); }, cast: { leo: { label: 'Leo', class: 'person', colour: '#8040c0' } } })), /legs: true/);
});

// ------------------------------------------------------------------------------------------------
// Faults
// ------------------------------------------------------------------------------------------------
test('a film without a fault has none', () => assert.deepEqual(faults(small()), []));

const planted = [
  ['1 stands on nothing', withShot(1, { act(t, w) { w.maya.at([0, 1.5, 0], 90); w.crate.at([2.6, 0, -1.5]); } })],
  ['1 stands on nothing', withShot(1, { act(t, w) { w.maya.at([0, 0.2, 0], 90); w.crate.at([2.6, 0, -1.5]); } })],
  ['1 camera in something', withShot(1, { camera: cam.still({ pos: [0, 1.5, -8.7], look: [0, 1.1, 0], lens: 20 }) })],
  ['1 camera in something', small({ build(k) { small().build(k); k.set('house').box({ size: [8, 6, 6], at: [0, 3, 9] }); } })],
  ['1 camera in something', small({ build(k) { small().build(k); k.set('dune').terrain({ width: 20, depth: 8, height: () => 1.9, at: [0, 0, 9] }); } })],
  ['1 view blocked', withShot(1, { act(t, w) { w.maya.at([0, 0, 0], 0); w.crate.at([0, 1.1, 1.5]); } })],
  ['1 too short', withShot(1, { seconds: 0.5 })],
  ['1 too long', withShot(1, { seconds: 11 })],
  ['1 too long', withShot(1, { seconds: 6 })],
  ['2 stiff body', withShot(2, { act(t, w) { w.maya.at([1.6, 0, 0], 90 + 5 * t); w.crate.at([2.6, 0, -1.5], 20); } })],
  ['1 subject not seen', withShot(1, { camera: cam.still({ pos: [0, 1.5, 9], look: [0, 1.1, 20] }) })],
  ['1 subject too small', withShot(1, { camera: cam.still({ pos: [0, 1.5, 120], look: [0, 1.1, 0], lens: 24 }) })],
  ['1 too fast to see', withShot(1, { camera: (t) => ({ pos: new THREE.Vector3(0, 1.5, 0.5), look: new THREE.Vector3(30 * Math.sin(0.6 * t), 1.1, 0.5 - 30 * Math.cos(0.6 * t)), lens: 35, roll: 0 }) })],
  ['1 hand falls short', withShot(1, { act(t, w) { w.maya.at([0, 0, 0], 90).reach('left', [2, 1, 0]); w.crate.at([2.6, 0, -1.5]); } }, { build(k) { const { person } = k; small().build({ ...k, person: (name) => person(name, { arms: true }) }); } })],
  ['1 named but not seen', withShot(1, { act(t, w) { w.maya.go(path([[-3, 0], [3, 0]]), 1.2 + 1.2 * t); w.crate.show(false); } })],
  ['2 speech too fast', withShot(2, { says: [{ who: 'maya', line: 'Who is there and what do you want from me', at: 1, to: 2 }] })],
  ['2 crossed line', withShot(2, { camera: cam.frame('maya', { size: 'medium close-up', lens: 50, looks: 'left', turn: 40 }) })],
  ['2 twin cut', small({ shots: ([, stop]) => [{ ...stop, id: 'first', says: [] }, { ...stop, camera: cam.frame('maya', { size: 'medium close-up', lens: 50, looks: 'right', turn: 30 }) }] })],
];
for (const [i, [fault, film]] of planted.entries()) test(`the draft checker finds "${fault.slice(2)}" (${i + 1})`, () => assert.ok(faults(film).includes(fault), `found only: ${faults(film).join(', ') || 'nothing'}`));

test('what is hidden is in nobody\'s way', () => {
  const film = withShot(1, { act(t, w) { w.maya.at([0, 0, 0], 90).look(10 * t); w.crate.at([0, 0, 0]).show(false); w.lid.at([0, 1.45, 9]).show(false); } }, {
    build(k) { small().build(k); k.thing('lid').box({ size: [1, 0.1, 1] }); }, cast: { lid: { label: 'the lid', colour: '#ffffff' } } });
  assert.deepEqual(faults(film).filter((f) => f.startsWith('1') && !/named/.test(f)), []);
});

test('a fault can be allowed on purpose', () => {
  const film = withShot(1, { seconds: 0.5, allow: ['too short'] });
  assert.ok(!read(film).stage.film.shots[1].allow);
  const { stage, studies, facts } = read(film);
  assert.equal(check(stage, studies, facts).shots[0].found.find((f) => f.rule === 'too short').level, 'allowed');
});

// ------------------------------------------------------------------------------------------------
// Prompts
// ------------------------------------------------------------------------------------------------
test('tags in a prompt follow the order of the pictures', () => {
  const { film, facts } = read(small());
  const { text, pictures } = compile(film, facts, { shots: [2] });
  assert.deepEqual(pictures.map((p) => p.kind + (p.id ?? p.shot)), ['key2', 'sheetmaya']);
  assert.match(text, /@Image1 is a finished frame/);
  assert.match(text, /the red figure is Maya from @Image2, a woman of thirty in a red work coat/);
  assert.match(text, /@Video1 is a rough draft of this shot, in one continuous take with no cuts\. Take from it the camera/);
  assert.match(text, /Maya says: "Who is there\?"/);
});

test('a stiff figure is not to be copied, a recorded one step by step, and wheels exactly', () => {
  const text = (film, options) => { const { film: done, facts } = read(film); return compile(done, facts, { shots: [1], ...options }).text; };
  assert.match(text(small()), /Do not copy how the red figure moves: it is a stiff stand-in for a living body/);
  const way = path([[-3, 0], [3, 0]]);
  const recorded = small({ build(k) { small().build({ ...k, person: (name) => k.person(name, { captured: true }) }); },
    shots: ([walk, stop]) => [{ ...walk, act(t, w) { w.maya.follow(way, 1.2 + 3 * t, runs); w.crate.at([2.6, 0, -1.5], 20); } }, stop] });
  assert.match(text(recorded), /The movement of the red figure was recorded from a real person: copy every step/);
  assert.doesNotMatch(text(recorded), /stiff/);
  assert.deepEqual(read(recorded).facts.map((f) => f.subjects.find((s) => s.main).recorded), [true, undefined], 'she only stands in the second shot');
  // In a clip of both shots she is recorded once, and that is what there is to copy.
  assert.match(text(recorded, { shots: [1, 2] }), /rough draft of these shots\. Take from it the camera, the framing, the moment of each cut/);
  const alone = withShot(1, { main: 'crate', act(t, w) { w.maya.show(false); w.crate.at([t - 2, 0, 0], 20); }, action: [{ at: 0, does: 'The crate slides along' }] });
  assert.match(text(alone), /@Video1 sets the camera, the framing and every position and movement\. Follow it exactly/);
});

test('without a key picture the place gets its sheet and the light its words', () => {
  const { film, facts } = read(small());
  const { text, pictures } = compile(film, facts, { shots: [2], keys: [], form: 'words' });
  assert.deepEqual(pictures.map((p) => p.id), ['maya', 'yard']);
  assert.match(text, /Low evening sun/);
  assert.match(text, /medium close-up of Maya/i);
  assert.match(text, /at 1 to 2\.2 s: "Who is there\?"/);
  assert.doesNotMatch(text, /@Video/);
});

test('someone the film says nothing about is not described with their own name', () => {
  const { film, facts } = read(small({ cast: { maya: { label: 'Maya', class: 'person', colour: '#c83030' } }, sheets: [] }));
  for (const form of ['draft', 'words']) assert.doesNotMatch(compile(film, facts, { shots: [1], form }).text, /Maya is Maya|undefined/i);
});

test('what stays out of the picture is named only by its light', () => {
  const lamp = { label: 'the truck', colour: '#ddcc44', glow: 'a hard white light', count: false };
  const film = withShot(1, { unseen: ['truck'] }, { cast: { truck: lamp },
    build(k) { small().build(k); k.thing('truck', { tall: 2 }).box({ size: [2, 2, 5], at: [0, 1, 0] }); return {}; },
    act(t, w) { w.truck.at([30, 0, 0]); } });
  const { film: done, facts } = read(film);
  for (const { text } of [compile(done, facts, { shots: [1] }), keyPrompt(done, facts, 1)]) {
    assert.match(text, /A hard white light shines in from beyond the right edge of the picture/);
    assert.doesNotMatch(text, /truck/);
  }
});

test('a key picture is asked for with the draft frame first and the light last', () => {
  const { film, facts } = read(small());
  assert.deepEqual(keyPrompt(film, facts, 1).pictures.map((p) => p.kind + (p.id ?? p.shot)), ['draft1', 'sheetmaya', 'sheetyard']);
  const { text, pictures } = keyPrompt(film, facts, 2, { like: 1 });
  assert.deepEqual(pictures.map((p) => p.kind + (p.id ?? p.shot)), ['draft2', 'sheetmaya', 'key1']);
  assert.match(text, /darkness of the whole picture come from Image 3/);
  // Shot 1 shows all of her and shot 2 only her head and shoulders.
  assert.match(keyPrompt(film, facts, 1).text, /Maya is .+ of the height of the picture from head to feet/);
  assert.match(text, /the head of Maya is .+ of the height of the picture/);
  assert.match(text, /Maya (looks|faces|is seen)/);
});

test('a shot with a light of its own asks for it in its picture', () => {
  const lamp = 'One oil lamp on the ground, the yard around it black';
  const { film, facts } = read(withShot(2, { light: lamp }));
  const { text } = keyPrompt(film, facts, 2, { like: 1 });
  assert.match(text, /The colours and the materials come from Image 3, which is another frame of the same film\. The light is different here\. One oil lamp/);
  assert.doesNotMatch(text, /darkness of the whole picture/);
  // The other way round, the first picture has the odd light and the second must not take it.
  const { film: turned, facts: seen } = read(withShot(1, { light: lamp }));
  assert.match(keyPrompt(turned, seen, 1).text, /One oil lamp/);
  assert.doesNotMatch(keyPrompt(turned, seen, 1).text, /Low evening sun/);
  assert.match(keyPrompt(turned, seen, 2, { like: 1 }).text, /The light is different here\. Low evening sun/);
});

test('the sound of an action is asked for, once', () => {
  const { film, facts } = read(withShot(1, { action: [{ at: 0, does: 'Maya drops a cup', sound: 'a cup breaking' }], sound: ['wind', 'a cup breaking'] }));
  for (const form of ['draft', 'words']) assert.match(compile(film, facts, { shots: [1], form }).text, /Sound: a light wind, wind, a cup breaking\. No music/);
});

test('which way somebody looks is said from the picture\'s point of view', () => {
  assert.deepEqual([0, -45, 90, 130, 178, -178, 190].map((f) => gaze(f).replace(/ (to|towards) the (left|right) .*/, ' $2')),
    ['faces the camera and looks just past it', 'looks left', 'looks right', 'looks away from the camera, towards the right', 'is seen from behind', 'is seen from behind', 'is seen from behind']);
  // Somebody who turns their back between 175 and -175 degrees never faces the camera on the way.
  const film = withShot(1, { act(t, w) { w.maya.at([0, 0, 0], 177 + 2 * t); w.crate.at([2.6, 0, -1.5], 20); } });
  const { film: done, facts } = read(film);
  assert.match(compile(done, facts, { shots: [1] }).text, /Maya is seen from behind\./);
  // Somebody who comes in at the edge is seen more from the front there. The film has to agree with the
  // realistic picture, which shows them where they end up.
  const [shot] = facts;
  const [maya] = shot.subjects;
  Object.assign(maya, { facing: [44, 79], at_key: { ...maya.at_key, facing: 79 } });
  assert.match(compile(done, facts, { shots: [1] }).text, /Maya looks towards the right edge of the picture, in profile\./);
});

test('a camera that stands still is said to, because a clip of it shows nothing about the camera', () => {
  const text = (film, shots) => { const { film: done, facts } = read(film); return compile(done, facts, { shots }).text; };
  const pushing = withShot(1, { camera: cam.between(cam.still({ pos: [0, 1.5, 9], look: [0, 1.1, 0] }), cam.still({ pos: [0, 1.5, 6], look: [0, 1.1, 0] })) });
  assert.match(text(small(), [1]), /never quite still\. The camera stands on a tripod/);
  assert.doesNotMatch(text(pushing, [1]), /tripod/);
  assert.match(text(pushing, [1, 2]), /Shot 2\. The camera stands on a tripod/);
});

test('only scenery that is in the picture is named', () => {
  const build = (k) => { small().build(k); k.set('tower').box({ size: [2, 9, 2], at: [0, 4.5, 12] }); };
  const places = { yard: { is: 'a walled stone yard', shapes: { yard: 'the grey walls are old stone', tower: 'the tall box is a water tower' } } };
  const { film, facts } = read(small({ build, places }));
  assert.deepEqual(facts.map((f) => f.scenery), [['yard'], ['yard']], 'the tower stands behind the camera');
  for (const text of [keyPrompt(film, facts, 1).text, compile(film, facts, { shots: [1] }).text]) {
    assert.match(text, /old stone/);
    assert.doesNotMatch(text, /tower/);
  }
});

test('a shot in another place than the first gets that place\'s sheet', () => {
  const places = { yard: { is: 'a yard' }, lane: { is: 'a lane' } };
  const film = small({ places, sheets: [{ id: 'yard', of: 'yard', kind: 'place' }, { id: 'lane', of: 'lane', kind: 'place' }], shots: (shots) => [shots[0], { ...shots[1], place: 'lane' }, { ...shots[1], id: 'back' }] });
  const { film: f, facts } = read(film);
  const kinds = (i) => keyPrompt(f, facts, i, { like: 1 }).pictures.map((p) => p.id ?? p.kind);
  assert.deepEqual([kinds(2), kinds(3)], [['draft', 'lane', 'key'], ['draft', 'key']]);
});

test('the camera is as high as it is above the ground that its subject stands on', () => {
  const up = (lift) => small({
    build(k) { small().build(k); k.set('hill').box({ size: [12, 0.2, 6], at: [0, lift - 0.1, 0] }); },
    shots: ([walk]) => [{ ...walk, act(t, w) { w.maya.at([0, lift, 0], 90); w.crate.at([2.6, lift, -1.5]); }, camera: cam.still({ pos: [0, lift + 1.5, 9], look: [0, lift + 1.1, 0], lens: 35 }) }],
  });
  for (const lift of [0, -3, 40]) assert.deepEqual(read(up(lift)).facts[0].camera.height, [1.5, 1.5]);
});

test('a share of the picture is said in words', () => {
  assert.deepEqual([0.97, 0.52, 0.17, 0.05].map(shareWords), ['nearly all', 'half', 'a sixth', 'a twentieth']);
});

test('every kind of sheet has a prompt, and an unknown kind is refused', () => {
  const { film } = read(small());
  for (const kind of ['person', 'face', 'prop', 'vehicle', 'animal']) assert.match(sheetPrompt(film, { id: 'x', of: 'maya', kind }), /woman of thirty/);
  assert.match(sheetPrompt(film, { id: 'x', of: 'yard', kind: 'place' }), /walled stone yard/);
  for (const kind of ['person', 'vehicle', 'place']) {
    const text = sheetPrompt(film, { id: 'x', of: kind === 'place' ? 'yard' : 'maya', kind, light: 'grey rain light' });
    assert.match(text, /Grey rain light\./);
    assert.doesNotMatch(text, /soft even light|overcast/i);
  }
});

test('a drawn film never asks for a photograph, and a live-action one still does', () => {
  const PHOTO = /photo|pores|live-action|casting|real (?:things|materials|fur|metal|fabric|wear)|skin/i;
  const all = (look) => {
    const { film, facts } = read(small({ look: { ...small().look, medium: undefined, ...look } }));
    return [...['draft', 'words'].flatMap((form) => [1, 2].map((i) => compile(film, facts, { shots: [i], form }).text)),
      keyPrompt(film, facts, 1).text, keyPrompt(film, facts, 2, { like: 1 }).text,
      ...['person', 'face', 'prop', 'vehicle', 'animal', 'place'].map((kind) => sheetPrompt(film, { id: 'x', of: kind === 'place' ? 'yard' : 'maya', kind }))];
  };
  for (const text of all({ drawn: true })) {
    assert.doesNotMatch(text, PHOTO);
    assert.match(text, /Hand-drawn animation in flat colour/);
  }
  assert.deepEqual(all({}).filter((text) => !PHOTO.test(text)), []);
  assert.deepEqual(all({ drawn: false }), all({}));
  assert.deepEqual(lint(read(small({ look: { drawn: true } })).film), []);
  assert.throws(() => read(small({ look: { drawn: 'yes' } })), /look\.drawn is true for a drawn film/);
});

test('words that harm a prompt are reported', () => {
  assert.deepEqual(lint(small()), []);
  const words = (does) => lint(withShot(1, { action: [{ at: 0, does }] })).map((f) => f.word.toLowerCase());
  assert.deepEqual(words('The camera pans to Maya'), ['camera']);
  assert.deepEqual(words('Maya, a beautiful 3D render, walks'), ['3d', 'beautiful']);
  assert.deepEqual(words('Maya walks to the left'), ['to the left']);
  const twins = lint(small({ cast: { crate: { label: 'the crate', class: 'person', colour: '#c02828' } } }));
  assert.match(twins[0].why, /also describes maya/);
  const where = (film) => lint(film).map((f) => `${f.where}: ${f.word}`);
  assert.deepEqual(where(small({ places: { yard: { is: 'a beautiful yard', shapes: { yard: 'the 3D walls' } } }, sound: { bed: 'soft music' } })), ['places.yard: beautiful', 'places.yard: 3D', 'sound: music']);
  assert.deepEqual(where(small({ sheets: [{ id: 'maya', of: 'maya', kind: 'person', also: 'cinematic' }] })), ['sheet maya: cinematic']);
});

test('a field that nothing reads is reported', () => {
  const where = (film) => lint(film).map((f) => `${f.where}: ${f.word}`);
  assert.deepEqual(where(withShot(2, { dialogue: 'Who is there?' })), ['shot 2: dialogue']);
  assert.deepEqual(where(withShot(1, { action: [{ at: 0, does: 'She walks', sounds: 'steps' }] })), ['shot 1 action: sounds']);
  assert.deepEqual(where(small({ look: { lighting: 'dawn' } })), ['look: lighting']);
  assert.deepEqual(lint(read(small()).film), [], 'what the tool adds itself is known');
});

test('shots put together stay under the limit and ask for whole seconds', () => {
  const { film } = read(small({ shots: ([a, b]) => [a, b, { ...a, id: 'again', seconds: 3.5 }] }));
  assert.deepEqual(pieces(film, { most: 8 }).map((p) => [p.shots, p.ask]), [[[1, 2], 7], [[3], 4]]);
});

test('colours and labels read as plain English', () => {
  assert.deepEqual(['#c83030', '#2f6fb0', '#d9a21e', '#2f5747', '#6f2f2a', '#ffffff', '#8a8a8a'].map(colourName), ['red', 'blue', 'yellow', 'dark green', 'dark red', 'white', 'grey']);
  assert.deepEqual([be({ label: 'the carriages' }), be({ label: 'the bus' }), be({ label: 'the glass' })], ['are', 'is', 'is']);
});

// ------------------------------------------------------------------------------------------------
// The plan for other renderers
// ------------------------------------------------------------------------------------------------
test('a plan played back puts every shape where the scene had it', () => {
  const stage = new Stage(small());
  const plan = JSON.parse(JSON.stringify(planOf(stage)));
  const at = (track, keys, n) => { // the two keys around frame n, as FORMATS.md says to read them
    const i = Math.max(0, track.frames.findLastIndex((f) => f <= n));
    const j = Math.min(i + 1, track.frames.length - 1);
    const pick = (k) => keys[Math.min(k, keys.length - 1)];
    return [pick(i), pick(j), j > i ? (n - track.frames[i]) / (track.frames[j] - track.frames[i]) : 0];
  };
  let worst = 0;
  for (const [index, n] of [[1, 0], [1, 37], [1, 95], [2, 11], [2, 71]]) {
    const shot = stage.film.shots[index - 1];
    stage.at(shot, n / 24);
    const real = collect(stage.scene);
    assert.equal(real.length, plan.objects.length);
    real.forEach((mesh, k) => {
      const track = plan.objects[k].tracks.find((t) => t.shot === index) ?? plan.objects[k].tracks[0];
      const [p, q, u] = at(track, track.pos, n);
      const [a, b, v] = at(track, track.quat, n);
      const [s] = at(track, track.scale, n);
      const played = new THREE.Matrix4().compose(new THREE.Vector3(...p).lerp(new THREE.Vector3(...q), u),
        new THREE.Quaternion(...a).slerp(new THREE.Quaternion(...b), v), new THREE.Vector3(...s));
      for (const corner of [[0.2, 0.2, 0.2], [-0.2, 0.4, 0]]) worst = Math.max(worst, new THREE.Vector3(...corner).applyMatrix4(played).distanceTo(new THREE.Vector3(...corner).applyMatrix4(mesh.matrixWorld)));
    });
  }
  assert.ok(worst < 0.004, `a point is ${worst} m off`);
});

test('measurements agree with a camera worked out by hand', () => {
  const stage = new Stage(withShot(1, { act(t, w) { w.crate.at([0, 0, 0], 0); w.maya.show(false); }, camera: cam.still({ pos: [0, 0.4, 10], look: [0, 0.4, 0], lens: 36 }) }));
  const { crate } = measure(stage, stage.frame(0), 0).objects;
  // The near face is 0.8 m wide at 9.6 m, and a 36 mm lens sees as many metres as it is far away.
  near(crate.full[2] - crate.full[0], 0.8 / 9.6, 1e-3);
  near((crate.full[0] + crate.full[2]) / 2, 0.5, 1e-3);
});
