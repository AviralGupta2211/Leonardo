// Signal. Thirty seconds, six shots: a railway signalman finds his bridge broken with a train
// coming, and runs to stop it with a red lantern.
//
// The line runs along X. The train comes from -X, the bridge is broken from x = 0 to x = 14, and
// the camera stays on the +Z side, so the train always travels to the right of the frame and the
// signalman always runs against it.
import { cam, clamp, distance, field, keyed, path, ramp } from 'previs';

export const RAIL = 0.35; // height of the rail tops
const EDGE = 0; // where the bridge ends
const FAR = 14; // where it begins again

// The line bends into the hill west of x = -130, which hides the train until it is close.
const lineZ = (x) => (x < -130 ? -((x + 130) ** 2) / 200 : 0);
const step = (u) => { const c = clamp(u); return c * c * (3 - 2 * c); };
const ground = (x, z) => {
  const d = z - lineZ(x);
  const hill = Math.max(0, -6 - d) * 0.72 - Math.max(0, d - 11) * 0.7;
  const ravine = -26 * (step((x + 13) / 10) - step((x - 22) / 12));
  const rough = 1.6 * field(x / 9, z / 9, 'rough') * clamp((Math.abs(d) - 4) / 8);
  return Math.min(hill, hill * 0.6 + ravine + Math.max(0, -ravine - 26)) + rough;
};

export const line = path(Array.from({ length: 60 }, (_, i) => { const x = -300 + i * 5.3; return [x, RAIL, lineZ(x)]; }));
const along = (x) => { // metres of line behind the point at x
  let [low, high] = [0, line.length + 60];
  for (let i = 0; i < 40; i += 1) { const mid = (low + high) / 2; if (line.at(mid).pos.x < x) low = mid; else high = mid; }
  return low;
};

export function railway(k) {
  const land = k.set('land', { tone: 0.3 });
  land.terrain({ width: 110, depth: 120, height: ground, cells: 88, at: [15, 0, 0], tone: 0.27 });
  land.terrain({ width: 280, depth: 200, height: ground, cells: 90, at: [-180, 0, -20] });
  const wood = k.set('wood', { tone: 0.2 });
  const random = k.rng('trees');
  const trees = [];
  while (trees.length < 230) {
    const x = -290 + random() * 330;
    const d = -9 - random() ** 1.4 * 62;
    const z = d + lineZ(x);
    if (x > -10 && x < 32) continue;
    const s = 0.7 + random() * 0.7;
    trees.push({ at: [x, ground(x, z) + 3.6 * s, z], turn: random() * 360, scale: s });
  }
  wood.many('cone', { radius: 1.7, height: 8 }, trees);

  const track = k.set('track', { tone: 0.4 });
  const sleepers = [];
  for (let s = 0; s < line.length + 60; s += 0.66) {
    const { pos, yaw } = line.at(s);
    if (pos.x > EDGE - 0.3 && pos.x < FAR + 0.3) continue;
    sleepers.push({ at: [pos.x, RAIL - 0.2, pos.z], turn: yaw });
  }
  track.many('box', { size: [2, 0.14, 0.24] }, sleepers, { tone: 0.24 });
  const rail = (from, to, side) => {
    for (let s = along(from); s < along(to) - 0.01; s += 6) {
      const [a, b] = [line.at(s), line.at(Math.min(s + 6, along(to)))];
      track.bar({ from: [a.pos.x, RAIL - 0.06, a.pos.z + side], to: [b.pos.x, RAIL - 0.06, b.pos.z + side], width: 0.07, depth: 0.13, tone: 0.72 });
    }
  };
  for (const side of [-0.5, 0.5]) {
    rail(-295, EDGE, side);
    rail(FAR, 50, side);
    // The torn rails hang into the gap from both ends.
    track.bar({ from: [EDGE, RAIL - 0.06, side], to: [EDGE + 2.2, RAIL - 0.7 - side * 0.5, side * 1.1], width: 0.07, depth: 0.13, tone: 0.72 });
    track.bar({ from: [EDGE + 2.2, RAIL - 0.7 - side * 0.5, side * 1.1], to: [EDGE + 3.3, RAIL - 2.3, side * 1.5], width: 0.07, depth: 0.13, tone: 0.72 });
    track.bar({ from: [FAR, RAIL - 0.06, side], to: [FAR - 2.4, RAIL - 1.1, side * 1.2], width: 0.07, depth: 0.13, tone: 0.72 });
  }
  track.terrain({ width: 250, depth: 3.4, height: () => 0.12, cells: 60, at: [-137, 0, 0], tone: 0.36 });

  // The bridge: girders under the deck, crossed ironwork, stone piers.
  const bridge = k.set('bridge', { tone: 0.33 });
  const span = (from, to) => {
    for (const [z, fence] of [[-1.15, -1.4], [1.15, 2.7]]) {
      bridge.box({ size: [to - from, 0.9, 0.18], at: [(from + to) / 2, -0.35, z] });
      bridge.box({ size: [to - from, 0.06, 0.06], at: [(from + to) / 2, 1.25, fence], tone: 0.45 });
      for (let x = from; x <= to + 0.01; x += 2) bridge.box({ size: [0.07, 1.2, 0.07], at: [x, 0.68, fence], tone: 0.45 });
      for (let x = from; x < to - 1.9; x += 2) bridge.bar({ from: [x, -0.8, z], to: [x + 2, 0.1, z], width: 0.08, tone: 0.42 });
    }
    // The deck is wider on the near side, where a plank walkway runs inside the railing.
    bridge.box({ size: [to - from, 0.1, 4.1], at: [(from + to) / 2, 0.04, 0.65], tone: 0.27 });
  };
  span(-14, EDGE - 0.4);
  span(FAR + 0.6, 36);
  for (const [x, h] of [[-5.5, 25], [FAR + 7, 25], [-15, 8], [36, 8]]) bridge.box({ size: [1.7, h, 2.9], at: [x, -0.8 - h / 2, 0], tone: 0.46 });
  // The fallen span lies broken at the bottom.
  bridge.box({ size: [8, 0.8, 0.3], at: [5, -23.4, 2.4], turn: [0, 24, 17], tone: 0.4 });
  bridge.box({ size: [7, 0.8, 0.3], at: [9, -23.8, -1.6], turn: [0, -31, -12], tone: 0.4 });
  bridge.bar({ from: [EDGE - 0.4, -0.2, 1.1], to: [EDGE + 1.8, -1.9, 1.3], width: 0.16 });
  bridge.bar({ from: [EDGE - 0.4, -0.2, -1.1], to: [EDGE + 1.1, -2.4, -1.2], width: 0.16 });

  // Things that pass behind the running man, and a river that shows how far down the ravine goes.
  const wall = k.set('wall', { tone: 0.36 });
  wall.box({ size: [96, 1.5, 0.5], at: [-64, 0.7, -5.5] });
  wall.many('box', { size: [0.5, 1.8, 0.3] }, Array.from({ length: 33 }, (_, i) => ({ at: [-111 + i * 3, 0.85, -5.2] })), { tone: 0.46 });
  const stones = k.rng('stones');
  const rocks = k.set('rocks', { tone: 0.42 });
  rocks.many('sphere', { radius: 1 }, Array.from({ length: 90 }, () => {
    const [x, z] = stones() < 0.5 ? [-6 + stones() * 36, -24 + stones() * 48] : [-110 + stones() * 100, (stones() < 0.5 ? -4.9 : 5) + stones() * 4];
    const s = 0.25 + stones() ** 3 * (x > -6 ? 1.9 : 0.5);
    return { at: [x, ground(x, z), z], turn: stones() * 360, scale: [s * 1.3, s * 0.8, s] };
  }));
  rocks.box({ size: [5, 0.2, 110], at: [6.5, -26.2, 0], turn: 8, tone: 0.62, name: 'river' });

  const poles = k.set('poles', { tone: 0.26 });
  for (let x = -120; x < -16; x += 21) {
    poles.cylinder({ radius: 0.1, height: 7, at: [x, 3.4, -4.3] });
    poles.box({ size: [0.1, 0.1, 1.5], at: [x, 6.4, -4.3] });
  }
}

// A metre-gauge tank engine about nine metres long. It faces its own +Z; its origin is on the
// rails, under its middle, and its buffers are 4.7 m ahead of that.
export const NOSE = 4.7;
export function engineOf(k) {
  const e = k.thing('engine', { tall: 3.5, focus: [0, 2, 2.5] });
  const dark = '#1e2624';
  e.box({ size: [1.9, 0.3, 8.8], at: [0, 0.95, 0], colour: dark });
  e.cylinder({ radius: 0.74, height: 5.2, at: [0, 1.95, 1.6], turn: [90, 0, 0], name: 'boiler' });
  e.cylinder({ radius: 0.79, height: 0.6, at: [0, 1.95, 4.15], turn: [90, 0, 0], colour: dark, name: 'smokebox' });
  e.cylinder({ radius: 0.2, height: 1, at: [0, 3.05, 3.95], colour: dark, name: 'chimney' });
  e.sphere({ radius: 0.4, at: [0, 2.75, 1.7], name: 'dome' });
  for (const x of [-0.98, 0.98]) e.box({ size: [0.5, 1.05, 3.4], at: [x, 1.65, 0.7], name: 'tank' });
  e.box({ size: [2.3, 1.1, 1.9], at: [0, 1.65, -2.1], name: 'cab' });
  for (const x of [-1.05, 1.05]) for (const z of [-1.25, -2.95]) e.box({ size: [0.14, 1.1, 0.14], at: [x, 2.7, z] });
  e.box({ size: [2.6, 0.12, 2.5], at: [0, 3.3, -2.1], colour: dark, name: 'roof' });
  e.box({ size: [2.1, 1.3, 1.4], at: [0, 1.75, -3.75], name: 'bunker' });
  e.box({ size: [2.3, 0.42, 0.16], at: [0, 0.95, 4.5], colour: '#a02a22', name: 'buffer beam' });
  for (const x of [-0.7, 0.7]) e.cylinder({ radius: 0.17, height: 0.3, at: [x, 0.95, NOSE - 0.12], turn: [90, 0, 0], colour: dark, name: 'buffer' });
  e.cylinder({ radius: 0.3, height: 0.34, at: [0, 2.95, 4.5], turn: [90, 0, 0], colour: '#fff1c4', name: 'headlight' });
  const wheels = [];
  for (const x of [-0.62, 0.62]) {
    for (const z of [-1.1, 0.35, 1.8]) {
      const w = e.part({ at: [x, 0.55, z], colour: '#59605f' });
      w.cylinder({ radius: 0.55, height: 0.13, turn: [0, 0, 90], colour: '#39403f' });
      for (const a of [0, 60, 120]) w.box({ size: [0.16, 1.02, 0.09], turn: [a, 0, 0] });
      wheels.push(w.node);
    }
    e.box({ size: [0.08, 0.12, 3.2], at: [x * 1.28, 0.45, 0.35], colour: '#8d9593', name: 'rod' });
    e.box({ size: [0.42, 0.5, 0.95], at: [x * 1.62, 0.8, 3.1], colour: dark, name: 'cylinder' });
    e.cylinder({ radius: 0.36, height: 0.12, at: [x, 0.36, 3.2], turn: [0, 0, 90], colour: '#39403f', name: 'small wheel' });
  }
  return { engine: e, wheels };
}

export function carriagesOf(k) {
  const c = k.thing('carriages', { tall: 3.3, focus: [0, 2, 0] });
  const cars = [0, 1].map(() => {
    const car = c.part();
    car.box({ size: [2.3, 1.9, 9.6], at: [0, 2, 0], name: 'body' });
    car.box({ size: [2.5, 0.22, 9.9], at: [0, 3.06, 0], colour: '#3c3f41', name: 'roof' });
    car.box({ size: [1.9, 0.3, 9.4], at: [0, 0.9, 0], colour: '#2a2e30', name: 'frame' });
    for (const x of [-1.16, 1.16]) for (let z = -3.9; z < 4; z += 1.3) car.box({ size: [0.04, 0.66, 0.86], at: [x, 2.3, z], colour: '#f3cf84', name: 'window' });
    for (const x of [-0.6, 0.6]) for (const z of [-3.6, -2.5, 2.5, 3.6]) car.cylinder({ radius: 0.38, height: 0.12, at: [x, 0.38, z], turn: [0, 0, 90], colour: '#39403f', name: 'wheel' });
    return car.node;
  });
  return { carriages: c, cars };
}

// Put the whole train on the line with its buffers at x.
export function run(w, x) {
  const nose = along(x);
  w.engine.along(line, nose - NOSE);
  for (const wheel of w.wheels) wheel.rotation.x = nose / 0.55;
  w.cars.forEach((car, i) => {
    const { pos, yaw } = line.at(nose - 2 * NOSE - 5.4 - i * 10.3);
    car.position.copy(pos);
    car.rotation.set(0, (yaw * Math.PI) / 180, 0);
  });
}

// The lantern hangs from the left hand. `swing` tips it out along the arm, in degrees from down.
function carry(w, tip = 0) {
  const hand = w.keeper.hand('left');
  w.lamp.at([hand.x, hand.y, hand.z], w.keeper.body());
  w.lamp.node.rotateZ((tip * Math.PI) / 180);
}

export const walkway = path([[-40, 0.22, 0.1], [2, 0.22, 0.1]]); // between the rails, towards the gap
export const beside = path([[2, 0.14, 1.75], [-90, 0.14, 1.75]]); // the near side of the line, towards the train
const back = path([[-60, 0.3, 1.95], [2, 0.3, 1.95]]); // the same way back, along the bridge

export default {
  name: 'signal',
  title: 'Signal',
  logline: 'A railway signalman finds his bridge broken with a train coming, and runs to stop it with a red lantern.',
  size: [1680, 720],
  fps: 24,
  seed: 19,
  draft: { sky: '#5d6a76', key: [-0.4, 1, 0.7], strength: 0.42, fog: 0.004 },

  look: {
    medium: 'Photorealistic live-action footage, shot on a real mountain location at night',
    light: 'Deep blue moonlight through breaking storm cloud. The only warm light comes from the red lantern, the engine\'s white headlight and the lit carriage windows; everything else stays dark, with deep blacks',
    palette: 'Blue-black hills, wet grey iron and stone, one strong red, small touches of amber',
    texture: 'Soaked wood and rusted iron that shine, fine drizzle visible in the beams, mist in the ravine, real skin with pores and stubble, worn oilskin, coal soot and oil',
  },
  places: {
    line: { is: 'a single-track narrow-gauge mountain railway on a steep forested hillside, with wet wooden sleepers, stone ballast and old wooden telegraph poles',
      shapes: 'the pale bars are wet steel rails on wooden sleepers; the cones are dark pine trees on a steep hillside' },
    bridge: { is: 'an old iron railway bridge over a deep black ravine, its middle span fallen away so that bent rails hang over the drop, a steep forested hillside behind',
      shapes: 'the pale bars are wet steel rails, bent and hanging where the bridge has broken; the thin grey posts with one bar along the top are the plain rusted iron railing on both sides of the bridge; the thick grey beams and pillars are its girders and stone piers; the dark grey ground far below is the bottom of the ravine' },
  },
  cast: {
    keeper: { label: 'the signalman', class: 'person', colour: '#d9a21e', height: 1.74,
      is: 'a lean Indian man of about sixty with a grey moustache, short grey stubble and deep lines, wearing a mustard yellow oilskin raincoat to the knee, dark trousers, black rubber boots and a dark blue wool cap',
      one: 'one man' },
    lamp: { label: 'the red lantern', colour: '#e3261b', reads: 'the small bright red shape in his hand', is: 'an old railway hand lantern with a red glass and a wire handle, thirty centimetres tall', still: true, one: 'one red lantern' },
    engine: { label: 'the steam locomotive', class: 'train', colour: '#2f5747', is: 'a small old narrow-gauge steam engine in dark green and black with a red buffer beam, one big round headlight in front of the chimney, brass rims and heavy soot', one: 'one steam train', glow: 'a strong white beam of light' },
    carriages: { label: 'the carriages', part: 'engine', colour: '#6f2f2a', reads: 'the long dark red boxes', is: 'two old wooden maroon passenger carriages with warm lit windows', count: false, still: true },
  },
  sheets: [
    { id: 'keeper', of: 'keeper', kind: 'person' },
    { id: 'engine', of: 'engine', kind: 'vehicle', also: 'Behind the engine in one view stand two old wooden maroon passenger carriages' },
    { id: 'bridge', of: 'bridge', kind: 'place', light: 'Night, lit only by dim blue moonlight through breaking storm cloud. Deep blacks, wet iron and stone that catch a little light, mist rising from the ravine' },
    { id: 'line', of: 'line', kind: 'place', light: 'Night, lit only by dim blue moonlight through breaking storm cloud. Deep blacks, wet rails that catch a little light, fine drizzle and thin mist between the trees' },
  ],
  sound: { bed: 'wind in wet trees and dripping water' },

  build(k) {
    railway(k);
    k.person('keeper', { arms: true, build: 1.12, hat: null });
    const lamp = k.thing('lamp', { tall: 0.32, focus: [0, -0.24, 0] });
    lamp.cylinder({ radius: 0.075, height: 0.2, at: [0, -0.27, 0], name: 'glass' });
    lamp.cylinder({ radius: 0.09, height: 0.05, at: [0, -0.39, 0], colour: '#7d1c16', name: 'base' });
    lamp.cone({ radius: 0.09, height: 0.08, at: [0, -0.13, 0], colour: '#7d1c16', name: 'cap' });
    lamp.box({ size: [0.012, 0.1, 0.012], at: [0, -0.05, 0], colour: '#7d1c16', name: 'handle' });
    return { ...engineOf(k), ...carriagesOf(k) };
  },

  act(T, w) { run(w, -260); },

  shots: [
    {
      id: 'gap', name: 'The gap', seconds: 6, key: 5.9, main: 'keeper', place: 'bridge',
      act(t, w) {
        const s = distance(t, [[0, 1.45], [2.9, 1.45], [3.7, 0]]);
        w.keeper.go(walkway, 40 - 6.35 + s, { lean: keyed(t, [[2.9, 3], [3.5, -5], [4.4, 7], [6, 7]], 'smooth') });
        if (t > 3.7) w.keeper.trunk.node.position.y = 0;
        w.keeper.look(125 * ramp(t, 5.05, 5.5), 24 * ramp(t, 3.5, 4.2) - 24 * ramp(t, 5, 5.4));
        w.keeper.reachLocal('left', [0.36, 0.86 + 0.3 * ramp(t, 3.6, 4.4), 0.12 + 0.3 * ramp(t, 3.6, 4.4)]);
        carry(w);
      },
      camera: cam.through([
        { at: 0, pos: [-11.6, 1.75, 0.9], look: [-4, 1.25, 0.1], lens: 26 },
        { at: 2.6, pos: [-9.6, 3.4, 3.4], look: [-0.6, 0.3, 0.1], lens: 26 },
        { at: 6, pos: [-6.4, 6.3, 9.6], look: [4.8, -0.7, -0.4], lens: 26 },
      ], { ease: (u) => clamp(u) * (2 - clamp(u)) * 0.5 + clamp(u) * 0.5 }),
      action: [
        { at: 0, does: 'The signalman walks out along the wet sleepers of the iron bridge with his red lantern held low' },
        { at: 3.2, does: 'He stops dead and lifts the lantern: one step ahead the bridge has fallen away, and its bent rails hang over a black ravine' },
        { at: 5, does: 'His head snaps round and he listens', sound: 'a distant steam whistle' },
      ],
      sound: ['boots on wet wood', 'a creak of iron', 'a distant steam whistle'],
      ends: 'the signalman looking back over his shoulder at the edge of the drop',
    },
    {
      id: 'light', name: 'The light', seconds: 4, key: 3.6, main: 'keeper', place: 'line',
      act(t, w) {
        w.keeper.at([-3.1, 0.22, 0.62], -90).lean(3);
        w.keeper.reachLocal('left', [0.34, 0.86, 0.1]);
        w.keeper.trunk.node.position.y = 0.006 * Math.sin(t * 5.2);
        carry(w);
        run(w, -196 + distance(t, [[0, 17], [4, 17]]));
      },
      camera: cam.handheld(cam.still({ pos: [-0.1, 1.72, 0.02], look: [-60, 0.9, -0.3], lens: 62 }), { amount: 0.12 }),
      action: [
        { at: 0, does: 'The signalman stares back along the line, breathing hard, his breath white in the cold' },
        { at: 1.2, does: 'Far away a single white headlight swings out from behind the black hillside: a steam train is coming round the bend towards him, its beam lighting the rain and the wet rails' },
      ],
      sound: ['heavy breathing', 'the far beat of a steam engine'],
      ends: 'the headlight shining straight at us beyond him',
    },
    {
      id: 'run', name: 'The run', seconds: 6, key: 3, main: 'keeper', place: 'line',
      act(t, w) {
        const s = 20 + distance(t, [[0, 4.4], [1, 4.9], [6, 4.9]]);
        w.keeper.go(beside, s, { gait: 'run' });
        const beat = Math.sin((2 * Math.PI * s) / 2.26);
        w.keeper.reachLocal('left', [0.38, 0.93 + 0.06 * beat, 0.2 + 0.26 * beat]);
        carry(w);
        w.lamp.node.rotateX(-0.5 * beat);
        run(w, -170 + distance(t, [[0, 12], [6, 12]]));
      },
      camera: cam.handheld(cam.ride('keeper', { ahead: 1.6, left: 5.3, up: 1.2, lens: 40, x: 0.6, y: 0.21 }), { amount: 0.35, steps: 2.4 }),
      action: [
        { at: 0, does: 'The signalman runs as hard as he can beside the rails, coat flying, boots splashing through puddles, the red lantern swinging in his left hand' },
        { at: 4, does: 'White light catches his face and the front of his coat and throws his shadow back along the wet stones' },
      ],
      unseen: ['engine'],
      sound: ['running boots on wet stones', 'hard breathing', 'an unseen steam engine getting louder'],
      ends: 'the signalman still running, lit white from the front',
    },
    {
      id: 'warning', name: 'The warning', seconds: 4, key: 0.45, main: 'keeper', place: 'line',
      act(t, w) {
        w.keeper.at([-52, 0.14, 1.75], -90).lean(-3 + 3 * Math.sin(t * 3.1));
        // Wide arcs on his left, so the lantern never covers his face.
        const angle = 33 + 41 * Math.sin(2 * Math.PI * 0.62 * t + 0.4);
        const a = (angle * Math.PI) / 180;
        w.keeper.reachLocal('left', [0.36 + 0.44 * Math.sin(a), 1.6 + 0.44 * Math.cos(a), 0.16]);
        w.keeper.reachLocal('right', [-0.42, 1.12, 0.26]);
        carry(w, 0.7 * angle);
        run(w, -118 + distance(t, [[0, 13], [4, 12]]));
      },
      camera: cam.handheld(cam.between(
        cam.frame('keeper', { size: 'medium wide', lens: 40, looks: 'left', turn: 32, height: 1.21, x: 0.47, y: 0.46 }),
        cam.frame('keeper', { size: 'medium', lens: 40, looks: 'left', turn: 26, height: 1.31, x: 0.44, y: 0.5 })), { amount: 0.25 }),
      action: [
        { at: 0, does: 'The signalman stands with his feet planted beside the track and swings the red lantern in wide arcs at the end of his raised left arm, squinting into the glare, red light sweeping across his wet face. Behind him the line runs away empty into the dark' },
        { at: 1.5, does: 'He shouts with all his strength, his eyes fixed on what is coming' },
      ],
      unseen: ['engine'],
      says: [{ who: 'keeper', line: 'रुको! रुको!', language: 'Hindi', at: 1.6, to: 2.9, manner: 'shouting hoarsely at the top of his voice' }],
      sound: ['the roar of an unseen steam engine coming closer', 'a long steam whistle'],
      ends: 'the lantern at the top of its swing',
      allow: ['headroom', 'subject cut by the frame'], // the empty space is where the lantern swings
    },
    {
      id: 'brakes', name: 'The brakes', seconds: 3, key: 0.3, main: 'engine', place: 'line',
      act(t, w) {
        run(w, -30.2 + distance(t, [[0, 6.4], [3, 3]]));
        for (const wheel of w.wheels) wheel.rotation.x = 0.4; // the brakes have locked them
        w.keeper.show(false);
        w.lamp.show(false);
      },
      camera: cam.handheld(cam.still({ pos: [-21.6, 0.62, 3.1], look: [-25.6, 1.12, 0.3], lens: 28 }), { amount: 0.3 }),
      action: [
        { at: 0, does: 'The brakes lock. The locomotive\'s iron wheels stop turning and slide along the wet rails, throwing long sheets of orange sparks, while steam bursts from the cylinders and the red buffer beam sweeps past' },
      ],
      sound: ['a deafening scream of iron brakes', 'bursting steam'],
      ends: 'the driving wheels sliding past in a shower of sparks',
    },
    {
      id: 'brink', name: 'The brink', seconds: 7, key: 6.6, main: 'engine', place: 'bridge',
      act(t, w) {
        run(w, -12.5 + distance(t, [[0, 5.75], [4.45, 0]]));
        for (const wheel of w.wheels) wheel.rotation.x = 0.4;
        const s = 47 + distance(t, [[0, 3.5], [2.6, 2.8], [4.9, 0]]);
        const still = ramp(t, 4.3, 5);
        w.keeper.go(back, s, { gait: 'run', lean: 9 + 15 * still * (1 - 0.35 * ramp(t, 5.4, 6.4)) });
        w.keeper.trunk.node.position.y *= 1 - still;
        const lift = ramp(t, 4.4, 5) * (1 - ramp(t, 5.6, 6.6));
        w.keeper.reachLocal('left', [0.36, 0.9 + 0.62 * lift, 0.16 + 0.34 * lift]);
        carry(w);
      },
      camera: cam.through([
        { at: 0, pos: [-6.4, 1.7, 12.6], look: [-5.4, 1.5, 0], lens: 27 },
        { at: 7, pos: [2.2, 5.2, 21.5], look: [0.9, -0.6, 0], lens: 27 },
      ]),
      action: [
        { at: 0, does: 'The locomotive slides out along the bridge on locked wheels, sparks pouring from the rails, while the signalman runs beside it' },
        { at: 4.4, does: 'It stops with its buffers over the broken edge. Loose stones drop away into the dark' },
        { at: 5.2, does: 'Steam rolls across the bridge. The signalman, bent over and out of breath, slowly lowers the red lantern. Faces press to the lit carriage windows' },
      ],
      sound: ['screaming brakes that die away', 'stones falling a long way down', 'a long sigh of steam', 'then quiet'],
      ends: 'the engine standing still at the edge of the drop with the small red light beside it',
      allow: ['stands on nothing'], // he runs a hand's breadth above the deck, which no model copied
    },
  ],
};
