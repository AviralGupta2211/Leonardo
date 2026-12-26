// Signal, second version. The same story in 17 shots instead of 6, cut on a beat of 120 a minute,
// with recorded human movement in every shot that shows a person.
//
// The world is the one of the first version (../signal/film.js): the line runs along X, the train
// comes from -X, the bridge is broken from x = 0 to x = 14, and the camera stays on the +Z side.
import { Quaternion, Vector3 } from 'three';
import { cam, distance, keyed, ramp, splice } from 'previs';
import first, { beside, carriagesOf, engineOf, railway, run, walkway } from '../signal/film.js';
import haul from '../../moves/haul.js';
import rise from '../../moves/rise.js';
import runs from '../../moves/run.js';
import signal from '../../moves/signal.js';
import startle from '../../moves/startle.js';
import stop from '../../moves/stop.js';
import walks from '../../moves/walk.js';

const LEVER = [-18.9, 0, 3.15]; // the hand lever, 5 m before the bridge
const FOOT = 0.29; // how high that pivot is
const POST = [-35, 0, 3.5]; // the signal it works
const LAMP = 4.35; // how high the signal lamp is

// Beside the line: a hand lever in an iron frame, and the signal whose arm it should raise.
function signalOf(k) {
  const post = k.thing('signal', { tall: 5.4, focus: [0, LAMP, 0] });
  const iron = '#23282b';
  post.box({ size: [0.2, 5.4, 0.2], at: [0, 2.7, 0], colour: iron, name: 'post' });
  post.box({ size: [0.9, 0.08, 0.9], at: [0, 3.5, 0], colour: iron, name: 'stage' });
  for (const side of [-0.2, 0.2]) post.box({ size: [0.05, 5, 0.05], at: [side, 2.5, -0.36], colour: iron });
  for (let y = 0.4; y < 5; y += 0.42) post.box({ size: [0.42, 0.04, 0.04], at: [0, y, -0.36], colour: iron });
  const arm = post.part({ at: [0, LAMP + 0.35, 0.16], colour: '#b3352b' });
  arm.box({ size: [1.5, 0.26, 0.05], at: [0.86, 0, 0], name: 'arm' });
  arm.box({ size: [0.18, 0.265, 0.055], at: [1.3, 0, 0], colour: '#e9e6da', name: 'stripe' });
  post.box({ size: [0.26, 0.36, 0.26], at: [-0.02, LAMP, 0.2], colour: iron, name: 'lamp' });
  post.cylinder({ radius: 0.125, height: 0.06, at: [-0.02, LAMP, 0.35], turn: [90, 0, 0], name: 'green glass' });
  post.at(POST, 90); // its lamp and arm face the train and the lever
  const frame = k.set('lever frame', { tone: 0.3 });
  const [x, , z] = LEVER;
  frame.box({ size: [1.1, 0.1, 0.5], at: [x, 0.08, z] });
  for (const side of [-0.13, 0.13]) {
    frame.box({ size: [0.6, 0.2, 0.05], at: [x, 0.2, z + side] });
    for (const bolt of [-0.2, 0.2]) frame.cylinder({ radius: 0.03, height: 0.05, at: [x + bolt, 0.22, z + side * 1.25], turn: [90, 0, 0], tone: 0.5 });
  }
  frame.cylinder({ radius: 0.045, height: 0.36, at: [x, 0.27, z], turn: [90, 0, 0], tone: 0.55 });
  frame.bar({ from: [x - 0.3, 0.2, z], to: [POST[0], 0.3, POST[2]], width: 0.03, tone: 0.6 });
  const lever = k.thing('lever', { tall: 1.15, focus: [0, 0.6, 0] });
  const shaft = lever.part({ name: 'shaft' });
  shaft.box({ size: [0.075, 0.74, 0.055], at: [0, 0.37, 0] });
  shaft.cylinder({ radius: 0.032, height: 0.44, at: [0, 0.66, 0], turn: [90, 0, 0], name: 'handle' });
  const stump = lever.part({ name: 'stump' });
  stump.box({ size: [0.078, 0.2, 0.058], at: [0, 0.05, 0] });
  lever.at([x, FOOT, z], 0);
  return { arm, shaft, stump };
}

// The river at the bottom, wide and pale enough to say how far down that is.
const riverOf = (k) => k.set('river', { tone: 0.78 }).box({ size: [7, 0.4, 120], at: [8.2, -24.6, 0], turn: 8 });

// Inside the carriage: one window in a wooden wall, seen from the seat beside it.
const PANE = [-12.6, 2.5, 1.12];
function compartmentOf(k) {
  const wall = k.set('compartment', { tone: 0.42 });
  const [x, y, z] = PANE;
  for (const [size, at] of [[[3, 1, 0.1], [x, y - 0.83, z]], [[3, 0.7, 0.1], [x, y + 0.71, z]],
    [[1.1, 2.4, 0.1], [x - 1.06, y, z]], [[1.1, 2.4, 0.1], [x + 1.06, y, z]]]) wall.box({ size, at });
  for (const side of [-0.51, 0.51]) wall.box({ size: [0.07, 0.8, 0.16], at: [x + side, y, z], tone: 0.55 });
  wall.box({ size: [1.1, 0.07, 0.2], at: [x, y - 0.36, z - 0.03], tone: 0.55 });
  return wall;
}

// Stones that lie on the broken edge until somebody, or something, shakes them loose.
function stonesOf(k) {
  const chance = k.rng('loose stones');
  const set = k.set('loose stones', { tone: 0.5 });
  return Array.from({ length: 14 }, (_, i) => {
    const size = 0.05 + 0.1 * chance() ** 2;
    const stone = set.part({ name: `stone ${i + 1}` });
    stone.box({ size: [size * 1.4, size, size * 1.1] });
    return { node: stone.node, size, x: -0.42 + 0.3 * chance(), z: -0.9 + 2.6 * chance(), after: 0.55 * chance(),
      push: 0.25 + 0.7 * chance(), spin: 200 + 500 * chance() };
  });
}
function crumble(stones, t, from, many) {
  stones.forEach((s, i) => {
    const gone = Math.max(0, t - from - s.after);
    s.node.visible = i < many;
    s.node.position.set(s.x + s.push * gone, 0.13 + s.size / 2 - 4.9 * gone * gone, s.z);
    s.node.rotation.set(0.017 * s.spin * gone, i, 0.01 * s.spin * gone);
  });
}

// What hangs from a moving hand lags behind it and swings on. Worked out once for each shot, from a
// second before it begins: `pose(t)` puts the person where they are and says where the hand is.
// `most` is how far it may swing out, in degrees: a quick turn would throw it over the hand.
function hang(w, shot, t, pose, most = 180) {
  const RATE = 96;
  const LONG = 0.3;
  const limit = (most * Math.PI) / 180;
  const bob = shot.once('lantern', () => {
    let last = null;
    let now = null;
    return Array.from({ length: Math.round(12 * RATE) }, (_, n) => {
      const hand = pose(n / RATE - 1);
      const rest = hand.clone().add(new Vector3(0, -LONG, 0));
      if (!now) [last, now] = [rest.clone(), rest];
      const next = now.clone().addScaledVector(now.clone().sub(last), 0.982).add(new Vector3(0, -9.8 / RATE ** 2, 0));
      const wire = next.sub(hand).setLength(LONG);
      const down = new Vector3(0, -LONG, 0);
      if (down.angleTo(wire) > limit) wire.copy(down.applyAxisAngle(down.clone().cross(wire).normalize(), limit));
      [last, now] = [now, wire.clone().add(hand)];
      return now.clone();
    });
  });
  const hand = pose(t);
  const down = bob[Math.round((t + 1) * RATE)].clone().sub(hand).normalize();
  w.lamp.at([hand.x, hand.y, hand.z]);
  w.lamp.node.quaternion.setFromUnitVectors(new Vector3(0, -1, 0), down)
    .multiply(new Quaternion().setFromAxisAngle(new Vector3(0, 1, 0), (w.keeper.body() * Math.PI) / 180));
}

// Take a hand some of the way to a point in the body's own space. The rest stays as recorded.
function guide(who, side, goal, share) {
  const hand = who.limbs[side].hand.clone().lerp(new Vector3(...goal), share);
  return who.reachLocal(side, hand);
}

// The train, with its buffers at x.
function train(w, x) {
  run(w, x);
  w.engine.show(true);
  w.carriages.show(true);
}

// He runs along the line towards the train, with `from` metres of the way behind him at the start.
function sprint(w, s, t, from) {
  hang(w, s, t, (u) => {
    w.keeper.follow(beside, from + 4.9 * u, runs, { seed: 5 });
    return w.keeper.hand('left');
  });
}

// The driver holds on and looks ahead, then hauls on the brake.
const braking = splice([[startle[0], 3.9, 4.6], [haul[0], 1.45, 3.35]], 0.3);

export default {
  ...first,
  name: 'signal-2',
  title: 'Signal',
  logline: 'A railway signalman finds his bridge broken with a train coming. His signal will not work, so he runs to stop it with a red lantern.',

  look: {
    medium: 'A frame from a feature film: live action, shot at night on a real mountain on large-format digital with fast vintage lenses, shallow focus in the close views',
    light: 'Deep blue moonlight through breaking storm cloud. The only warm light comes from the red lantern, the lit carriage windows and fire; the engine\'s headlight is hard and white; everything else stays dark, with deep blacks that still hold some detail',
    palette: 'Blue-black hills, wet grey iron and stone, one strong red, small touches of amber',
    texture: 'Soaked wood and rusted iron that shine, fine drizzle visible in the beams, mist in the ravine, real skin with pores and stubble, worn oilskin with creases and water running off it, coal soot and oil',
  },
  places: {
    line: { is: 'a single-track narrow-gauge mountain railway on a steep forested hillside, with wet wooden sleepers, stone ballast and old wooden telegraph poles',
      shapes: { track: 'the pale bars are wet steel rails on wooden sleepers', wood: 'the cones are dark pine trees on a steep hillside', wall: 'the low grey band is a mossy stone wall', poles: 'the thin posts with one crossbar are telegraph poles' } },
    bridge: { is: 'an old iron railway bridge over a deep black ravine, its middle span fallen away so that bent rails hang over the drop, a steep forested hillside behind',
      shapes: { river: 'the pale band far below is a white mountain river', track: 'the pale bars are wet steel rails on wooden sleepers, bent and hanging where the bridge has broken', bridge: 'the thin grey posts with one bar along the top are the plain rusted iron railing; the thick grey beams and pillars are its girders and stone piers', rocks: 'the round grey shapes far below are boulders', wood: 'the cones are dark pine trees on a steep hillside', 'loose stones': 'the small grey blocks are stones that break off the edge' } },
    crossing: { is: 'the edge of a single-track narrow-gauge mountain railway at night, wet stone ballast and mud beside the rails, dark pine forest behind',
      shapes: { track: 'the pale bars are wet steel rails on wooden sleepers', 'lever frame': 'the low grey plates on the ground are the rusted iron frame that the lever stands in, and the thin line is the wire that runs from it to the signal', wood: 'the cones are dark pine trees on a steep hillside' } },
    inside: { is: 'the inside of an old wooden railway carriage at night, varnished teak panels rubbed dark by hands, one window with rain on the glass',
      shapes: { compartment: 'the grey panels round the window are varnished teak, and the paler bars are the window frame' } },
  },
  cast: {
    keeper: { ...first.cast.keeper },
    lamp: { ...first.cast.lamp, reads: 'the small bright red shape' },
    engine: { ...first.cast.engine },
    carriages: { ...first.cast.carriages },
    driver: { label: 'the driver', class: 'person', colour: '#3f7fd0', height: 1.72,
      is: 'a stocky Indian man of about forty-five with a soot-streaked round face, a short black beard and tired eyes, wearing a faded blue cotton work jacket, a grey neckerchief and a flat black cap', one: 'one driver' },
    child: { label: 'the sleeping boy', colour: '#e88fb0', reads: 'the pink shape in front of the window', is: 'a boy of about six with ruffled black hair, seen from behind and a little from the side, wrapped in a brown wool shawl, fast asleep with his cheek against the glass', still: true, count: false },
    lever: { label: 'the signal lever', colour: '#c06a2c', reads: 'the upright orange bar', is: 'a heavy hand lever of rusted iron, as tall as his chest, with a polished steel grip', still: true, count: false },
    signal: { label: 'the railway signal', colour: '#21c26a', reads: 'the tall dark post with a red arm and a small green disc', is: 'an old iron railway signal, a tall narrow post with a ladder, one red arm with a white stripe hanging down at a slant, and a lamp that shines green', still: true, count: false },
  },
  sheets: [
    ...first.sheets,
    { id: 'driver', of: 'driver', kind: 'person' },
    { id: 'signal', of: 'signal', kind: 'prop', also: 'In one more view a heavy rusted iron hand lever, as tall as a man\'s chest, stands in a low iron frame on the ground' },
  ],

  build(k) {
    railway(k);
    k.person('keeper', { captured: true, build: 1.12 });
    k.person('driver', { captured: true, build: 1.1 });
    const lamp = k.thing('lamp', { tall: 0.32, focus: [0, -0.24, 0] });
    lamp.cylinder({ radius: 0.075, height: 0.2, at: [0, -0.27, 0], name: 'glass' });
    lamp.cylinder({ radius: 0.09, height: 0.05, at: [0, -0.39, 0], colour: '#7d1c16', name: 'base' });
    lamp.cone({ radius: 0.09, height: 0.08, at: [0, -0.13, 0], colour: '#7d1c16', name: 'cap' });
    lamp.box({ size: [0.012, 0.1, 0.012], at: [0, -0.05, 0], colour: '#7d1c16', name: 'handle' });
    const child = k.thing('child', { tall: 0.45, focus: [0, 0.3, 0] });
    child.ellipsoid({ radii: [0.088, 0.115, 0.1], at: [0, 0.32, 0], name: 'head' });
    child.ellipsoid({ radii: [0.2, 0.2, 0.13], at: [0.09, 0.06, -0.02], colour: '#7a5a45', name: 'shawl' });
    riverOf(k);
    return { ...engineOf(k), ...carriagesOf(k), ...signalOf(k), stones: stonesOf(k), compartment: compartmentOf(k) };
  },

  // Where everything is unless a shot says otherwise.
  act(T, w) {
    train(w, -260);
    w.engine.show(false);
    w.carriages.show(false);
    w.driver.show(false);
    w.child.show(false);
    w.compartment.node.visible = false;
    w.lever.show(false);
    w.arm.node.rotation.z = -0.8;
    w.stump.node.visible = false;
    w.shaft.node.position.set(0, 0, 0);
    w.shaft.node.rotation.set(0, 0, -0.3);
    crumble(w.stones, 0, 9, 14);
  },

  shots: [
    {
      id: 'bridge', name: 'The bridge', seconds: 2.5, key: 1.5, main: 'keeper', place: 'bridge',
      act(t, w, s) {
        hang(w, s, t, (u) => { w.keeper.follow(walkway, 32 + 1.05 * u, walks, { seed: 2 }); return w.keeper.hand('right'); });
      },
      camera: cam.between(
        cam.still({ pos: [9.6, -3.6, 29.5], look: [1.4, -1.5, 0], lens: 34 }),
        cam.still({ pos: [8, -2.7, 27], look: [1, -1.2, 0], lens: 34 }), { ease: 'linear', to: 4 }),
      action: [
        { at: 0, does: 'High on the ruined bridge the signalman, small against the dark hillside, walks out along the sleepers with a swinging red lantern, straight towards the gap where the middle of the bridge has fallen away. Mist drifts through the ravine under him' },
      ],
      sound: ['wind over a deep ravine', 'slow boots on wet wood', 'a creak of iron'],
      ends: 'the red light closer to the gap',
      allow: ['named but not seen'], // the lantern is a point of light, and the picture shows it as one
    },
    {
      id: 'edge', name: 'The edge', seconds: 1.5, key: 1.3, main: 'keeper', place: 'bridge',
      act(t, w, s) {
        hang(w, s, t, (u) => {
          w.keeper.at([-1.98, 0.2, 0.15], 90).perform(stop, 0.62 + u);
          guide(w.keeper, 'right', [-0.36, 1.4, 0.42], 0.9 * ramp(u, 0.55, 1.15));
          return w.keeper.hand('right');
        });
        crumble(w.stones, t, 0.85, 10);
      },
      camera: cam.handheld(cam.between(
        cam.still({ pos: [0.1, 4.7, 1.15], look: [0.05, 0, 0.3], lens: 25 }),
        cam.still({ pos: [0.65, 4.35, 1.05], look: [0.6, 0, 0.3], lens: 25 }), { from: 0.4, to: 2 }), { amount: 0.2 }),
      action: [
        { at: 0, does: 'Seen from straight above: the signalman takes his last step along the wet sleepers and stops dead, his boot at the splintered end of the bridge' },
        { at: 0.85, does: 'Stones break away under his toes and drop out of the red light into the black, down towards the thin white river far beneath' },
      ],
      sound: ['a boot that stops on wet wood', 'stones that rattle and fall away'],
      ends: 'the last stones falling into the dark',
      allow: ['subject cut by the frame'],
    },
    {
      id: 'listen', name: 'He hears it', seconds: 2, key: 1.75, main: 'keeper', place: 'bridge',
      act(t, w, s) {
        hang(w, s, t, (u) => {
          const at = keyed(u, [[-1, 1.5], [0.55, 1.9], [1.05, 2.4], [4, 2.56]], 'smooth');
          w.keeper.at([-0.42, 0.18, 0.15], 90 - 24 * ramp(u, 0.5, 1.5)).perform(startle, at);
          guide(w.keeper, 'right', [-0.52, 1.56, 0.3 - 0.12 * ramp(u, 0.5, 1.5)], 0.96);
          return w.keeper.hand('right');
        }, 24);
      },
      camera: cam.handheld(cam.between(
        cam.still({ pos: [-2.7, 1.74, 1.36], look: [0.1, 1.69, 0.2], lens: 52 }),
        cam.still({ pos: [-2.42, 1.74, 1.25], look: [0.1, 1.69, 0.18], lens: 52 }), { ease: 'linear', to: 4 }), { amount: 0.18 }),
      action: [
        { at: 0, does: 'Close behind the signalman\'s shoulder: he stands at the edge and stares down into the black gap, his breath white in the cold, the red lantern raised beside his face and lighting the drizzle' },
        { at: 0.6, does: 'His head snaps round over his right shoulder and we see his face for the first time: he listens, eyes wide, staring at something far behind us, and a faint cold light grows on his wet cheek' },
      ],
      unseen: ['engine'],
      sound: ['his breath', 'a far steam whistle'],
      ends: 'his face turned back, staring at something far behind us',
      allow: ['subject cut by the frame'],
    },
    {
      id: 'light', name: 'The light', seconds: 2, key: 1.9, main: 'keeper', place: 'line',
      act(t, w, s) {
        train(w, -172 + 17 * t);
        hang(w, s, t, (u) => {
          w.keeper.at([-3.1, 0.18, 0.62], -90).perform(startle, 1.5 + 0.3 * u).lookAt(w.engine);
          return w.keeper.hand('right');
        });
      },
      camera: cam.handheld(cam.still({ pos: [-0.1, 1.72, 0.02], look: [-60, 0.9, -0.3], lens: 62 }), { amount: 0.14 }),
      action: [
        { at: 0, does: 'Past the dark shoulder of the signalman, far away down the line, one hard white headlight swings out from behind the black hillside: a steam train comes round the bend towards him, its beam sweeping across the wet trees and lighting up the rain and the rails' },
      ],
      sound: ['the far beat of a steam engine', 'rain'],
      ends: 'the headlight shining straight at us beyond him',
      allow: ['subject cut by the frame'],
    },
    {
      id: 'lever', name: 'The lever', seconds: 2, key: 1.1, main: 'keeper', place: 'crossing',
      act(t, w) {
        const [x, , z] = LEVER;
        w.lever.show(true);
        w.keeper.at([x - 0.62, 0, z], 90).perform(haul, 1.15 + 0.62 * t);
        const grip = w.keeper.hand('left').add(w.keeper.hand('right')).multiplyScalar(0.5);
        const [dx, dy, dz] = [grip.x - x, grip.y - FOOT, grip.z - z];
        w.shaft.node.rotation.set(Math.atan2(dz, dy), 0, -Math.atan2(dx, dy));
        w.lamp.at([x - 1.75, 0.46, z + 0.75], 20);
      },
      camera: cam.handheld(cam.between(
        cam.still({ pos: [-15.5, 0.62, 4.75], look: [-20.2, 1.13, 3.55], lens: 31 }),
        cam.still({ pos: [-15.85, 0.6, 4.65], look: [-20.2, 1.13, 3.55], lens: 31 }), { ease: 'linear', to: 4 }), { amount: 0.4 }),
      action: [
        { at: 0, does: 'The signalman hangs his whole weight on the rusted signal lever with both hands and hauls it towards himself, leaning far back, boots digging into the wet stones, teeth clenched, the tendons of his neck standing out. His red lantern burns on the ground beside him. Behind him, high on its post, the railway signal shines green' },
      ],
      sound: ['a man straining', 'rusted iron groaning', 'boots slipping on stones'],
      ends: 'the lever bent back as far as he can pull it, the lamp behind him still green',
    },
    {
      id: 'crack', name: 'It breaks', seconds: 1, key: 0.4, main: 'lever', place: 'crossing',
      act(t, w) {
        w.keeper.show(false);
        w.lamp.show(false);
        w.lever.show(true);
        const broke = Math.max(0, t - 0.5);
        const strain = 0.012 * Math.sin(61 * t) * ramp(t, 0, 0.5) * (broke ? 0 : 1);
        w.stump.node.visible = true;
        w.stump.node.rotation.z = 0.05;
        w.shaft.node.rotation.z = -0.12 + 0.2 * ramp(t, 0, 0.5) + strain + 5 * broke;
        w.shaft.node.position.set(-3.2 * broke, 0.12 + 0.9 * broke, 0.4 * broke);
      },
      camera: cam.handheld(cam.still({ pos: [-18.2, 0.72, 4.2], look: [-18.96, 0.42, 3.15], lens: 58 }), { amount: 0.35 }),
      action: [
        { at: 0, does: 'Close on the foot of the iron lever, where it is bolted into its frame: the wet rusted iron bends under the strain, a dark crack opens across it and flakes of rust jump off' },
        { at: 0.5, does: 'The iron snaps. The lever tears away out of the picture and leaves a jagged bright stump', sound: 'iron snapping', contact: true },
      ],
      sound: ['iron groaning', 'a hard crack of breaking iron'],
      ends: 'the jagged stump, trembling',
      allow: ['subject cut by the frame', 'headroom'],
    },
    {
      id: 'green', name: 'Still green', seconds: 1, key: 0.5, main: 'signal', place: 'crossing',
      act(t, w) {
        w.keeper.show(false);
        w.lamp.show(false);
        w.arm.node.rotation.z = -0.8 + 0.05 * Math.exp(-3 * t) * Math.sin(24 * t);
      },
      camera: cam.handheld(cam.still({ pos: [-31.4, 1.6, 5], look: [-35, 4.45, 3.1], lens: 44 }), { amount: 0.25 }),
      action: [
        { at: 0, does: 'From below: the old railway signal against torn moonlit cloud. Its red arm shudders once and stays hanging down, and its lamp goes on shining a steady green through the rain, which is the sign for a train to come on' },
      ],
      sound: ['a slack wire rattling against iron', 'rain on metal'],
      ends: 'the green lamp, unchanged',
      allow: ['subject cut by the frame', 'headroom'],
    },
    {
      id: 'run', name: 'He runs', seconds: 2, key: 1, main: 'keeper', place: 'line',
      act(t, w, s) {
        sprint(w, s, t, 41);
        train(w, -170 + 12 * t);
      },
      camera: cam.handheld(cam.ride('keeper', { ahead: 1.6, left: 5.3, up: 1.2, lens: 40, x: 0.6, y: 0.21 }), { amount: 0.35, steps: 2.4 }),
      action: [
        { at: 0, does: 'The signalman runs as hard as he can beside the rails. Each foot lands hard, the knee gives, and the wet coat follows a moment later and slaps against his thighs. The red lantern swings in his left hand, his breath bursts out white' },
      ],
      unseen: ['engine'],
      sound: ['running boots on wet stones', 'hard breathing'],
      ends: 'the signalman still running, lit white from the front',
    },
    {
      id: 'boots', name: 'Boots', seconds: 1, key: 0.42, main: 'keeper', place: 'line',
      act(t, w, s) { sprint(w, s, t, 41 + 9.8); },
      camera: cam.handheld(cam.ride('keeper', { ahead: 0.55, left: 2.1, up: 0.26, lens: 40, look: (t, w) => w.keeper.point([0, 0.36, 0.1]), x: 0.56, y: 0.5 }), { amount: 0.5, steps: 2.8 }),
      action: [
        { at: 0, does: 'Low beside the rails, moving with him: black rubber boots pound through puddles on the stones, water bursts up in sheets, and the red light of the lantern swings across the wet ground and the hem of the yellow coat' },
      ],
      sound: ['boots hitting puddles and loose stones'],
      ends: 'a boot landing',
      allow: ['subject cut by the frame', 'headroom'],
    },
    {
      id: 'train', name: 'It comes on', seconds: 1.5, key: 0.7, main: 'engine', place: 'line',
      act(t, w) {
        w.keeper.show(false);
        w.lamp.show(false);
        train(w, -112 + 17 * t);
      },
      camera: (t, w, s) => cam.handheld(cam.still({ pos: [-79.5, 0.75, 2.75], look: [-96, 1.75, -0.1], lens: 40 }), { amount: 0.25 + 0.9 * ramp(t, 0.6, 1.9) })(t, w, s),
      action: [
        { at: 0, does: 'The steam locomotive storms towards us through the rain at full speed, headlight glaring, black smoke and white steam torn back over the maroon carriages, rods flashing round, the ground shaking as it comes past' },
      ],
      sound: ['a steam engine at full speed, very close', 'the rails humming'],
      ends: 'the engine rushing past us',
      allow: ['subject cut by the frame', 'headroom'],
    },
    {
      id: 'against', name: 'Against the light', seconds: 2, key: 1, main: 'keeper', place: 'line',
      act(t, w, s) {
        sprint(w, s, t, 46);
        train(w, -104 + 14 * t);
      },
      camera: cam.handheld(cam.ride('keeper', { ahead: -3.5, left: -0.32, up: 0.95, lens: 38, x: 0.44, y: 0.33 }), { amount: 0.6, steps: 2.8 }),
      action: [
        { at: 0, does: 'We run close behind the signalman. He is a black shape against the white headlight of the steam locomotive that comes straight at him down the line, his coat flapping, the red lantern swinging wide, rain streaming through the beam, his long shadow leaping over the stones towards us' },
      ],
      sound: ['his boots and his breath', 'a steam engine coming closer', 'a long steam whistle'],
      ends: 'the light much larger, the man still running into it',
    },
    {
      id: 'swing', name: 'The warning', seconds: 2.5, key: 1.35, main: 'keeper', place: 'line',
      act(t, w, s) {
        hang(w, s, t, (u) => {
          w.keeper.at([-60, 0.11, 1.75], -84).perform(signal, 0.42 + u);
          return w.keeper.hand('left');
        });
        train(w, -118 + distance(t, [[0, 13], [4, 12]]));
      },
      camera: cam.handheld(cam.between(
        cam.frame('keeper', { size: { share: 1.05 }, lens: 35, looks: 'left', turn: 30, height: 1.05, x: 0.47, y: 0.84, hold: 'wide' }),
        cam.frame('keeper', { size: { share: 1.2 }, lens: 35, looks: 'left', turn: 25, height: 1.1, x: 0.47, y: 0.9, hold: 'near' }), { ease: 'linear', to: 4 }), { amount: 0.35 }),
      action: [
        { at: 0, does: 'The signalman stands his ground beside the track and throws both arms up over his head again and again, the red lantern whipping round in his left hand, his whole body behind every swing, squinting into the glare, red and white light jumping across his wet face. Behind him the line runs away empty into the dark' },
        { at: 0.5, does: 'He shouts with all his strength, his eyes fixed on what is coming' },
      ],
      unseen: ['engine'],
      says: [{ who: 'keeper', line: 'रोको! रोको!', language: 'Hindi', at: 0.6, to: 2, manner: 'shouting hoarsely at the top of his voice' }],
      sound: ['the roar of an unseen steam engine coming closer', 'a long steam whistle'],
      ends: 'the lantern high above his head',
      allow: ['headroom', 'subject cut by the frame'],
    },
    {
      id: 'cab', name: 'The driver', seconds: 1.5, key: 0.55, main: 'driver', place: 'line',
      act(t, w) {
        w.keeper.show(false);
        w.lamp.show(false);
        train(w, -96 + 15 * t);
        const back = ramp(t, 0.5, 1);
        const foot = w.engine.point([-1.55 - 0.1 * back, 1.2, -1.75 - 0.18 * back]);
        w.driver.show(true).at(foot.toArray(), w.engine.body())
          .perform(braking, keyed(t, [[0, 0], [0.5, 0.42], [1.1, 1.3], [4, 2.25]], 'linear'));
        w.driver.look(-4 * (1 - back), 3 + 12 * back);
      },
      camera: cam.handheld(cam.ride('engine', { ahead: 1.15, left: -2.3, up: 2.95, lens: 50, look: (t, w) => w.engine.point([-1.3, 2.58, -1.8]), x: 0.45, y: 0.42 }), { amount: 0.55 }),
      action: [
        { at: 0, does: 'The driver leans out of the side of the speeding engine\'s cab into rain and flying steam, squinting ahead. A red light flickers over his sooty face and his eyes go wide' },
        { at: 0.5, does: 'He throws himself back inside and hauls on the brake with both hands and all his weight' },
      ],
      unseen: ['lamp'],
      sound: ['wind and a steam engine at full speed', 'an iron lever slammed over'],
      ends: 'the driver hanging on the brake',
      allow: ['subject cut by the frame', 'headroom'],
    },
    {
      id: 'wheels', name: 'The wheels', seconds: 1.5, key: 0.5, main: 'engine', place: 'line',
      act(t, w) {
        train(w, -45.9 + distance(t, [[0, 7.4], [4, 4]]));
        for (const wheel of w.wheels) wheel.rotation.x = 0.4 + 4.5 * Math.min(0, t - 0.25);
        w.keeper.show(false);
        w.lamp.show(false);
      },
      camera: cam.handheld(cam.still({ pos: [-41.4, 0.52, 2.35], look: [-45.6, 0.92, 0.45], lens: 32 }), { amount: 0.6 }),
      action: [
        { at: 0, does: 'Low beside the rail as the brakes bite: the locomotive\'s iron wheels lock and slide along the wet rails, throwing long sheets of orange sparks towards us, steam bursting from the cylinders, the sparks lighting the undersides of the engine and the wet stones' },
      ],
      sound: ['a deafening scream of iron brakes', 'bursting steam'],
      ends: 'the locked driving wheels sliding past in a shower of sparks',
      allow: ['subject cut by the frame', 'headroom'],
    },
    {
      id: 'slide', name: 'It slides', seconds: 2, key: 0.9, main: 'engine', place: 'bridge',
      act(t, w) {
        train(w, -13.8 + distance(t, [[0, 6.6], [2.6, 3.4], [4, 0.6]]));
        for (const wheel of w.wheels) wheel.rotation.x = 0.4;
        w.keeper.show(false);
        w.lamp.show(false);
      },
      camera: cam.handheld(cam.still({ pos: [2.7, 0.62, 0.72], look: [-8, 1.5, 0.05], lens: 30 }), { amount: 0.5 }),
      action: [
        { at: 0, does: 'From out over the gap, looking back along the bridge past the torn ends of the rails: the steam locomotive slides straight towards us on locked wheels, headlight blazing, fans of orange sparks from both rails, steam rolling out on both sides and filling the bridge' },
      ],
      sound: ['screaming brakes', 'iron girders groaning', 'steam'],
      ends: 'the engine huge, white light and steam filling the picture',
      allow: ['subject cut by the frame', 'headroom'],
    },
    {
      id: 'brink', name: 'The brink', seconds: 3, key: 2.3, main: 'engine', place: 'bridge',
      act(t, w) {
        const rest = Math.max(0, t - 2);
        train(w, 1 - 4.6 + distance(t, [[0, 3.5], [1.45, 1.75], [2, 0]]) + 0.05 * Math.exp(-3 * rest) * Math.sin(9 * rest));
        for (const wheel of w.wheels) wheel.rotation.x = 0.4;
        w.keeper.show(false);
        w.lamp.show(false);
        crumble(w.stones, t, 1.35, 14);
      },
      camera: cam.handheld(cam.between(
        cam.still({ pos: [4.2, 0.35, 11.6], look: [-1.7, 1.15, 0], lens: 30 }),
        cam.still({ pos: [3.5, 0.2, 10.4], look: [-1.3, 1.05, 0], lens: 30 }), { ease: 'linear', to: 4 }), { amount: 0.25 }),
      action: [
        { at: 0, does: 'The locomotive slides the last few metres along the bridge on locked wheels, slower and slower, sparks dying under it, its headlight reaching out over the empty gap' },
        { at: 2, does: 'It stops with its front wheels at the broken edge and its red buffer beam hanging over the drop, rocks back a little and stands still. Stones drop away into the dark, and steam rolls slowly out over the ravine' },
      ],
      sound: ['brakes that scream and die away', 'a heavy iron clank', 'stones falling a long way down', 'a long sigh of steam'],
      ends: 'the engine standing still over the drop, steam drifting',
      allow: ['subject cut by the frame', 'headroom'],
    },
    {
      id: 'after', name: 'Nobody woke', seconds: 4, key: 1.9, main: 'keeper', place: 'inside',
      act(t, w, s) {
        w.compartment.node.visible = true;
        const [x, y, z] = PANE;
        w.child.show(true).at([x + 0.33, y - 0.42 + 0.003 * Math.sin(1.9 * t), z - 0.2], 0);
        w.child.node.rotation.z = 0.34;
        hang(w, s, t, (u) => {
          const up = ramp(u, 0.2, 1.5);
          w.keeper.at([x - 0.33, 0.28 + 0.42 * up, z + 0.95], 166)
            .perform(rise, keyed(u, [[-1, 0], [0.3, 0.1], [1.7, 1.62], [4, 1.9], [8, 2.1]], 'smooth'))
            .lookAt(w.child, { most: 40 });
          guide(w.keeper, 'right', [-0.16, 1.7 - 0.5 * ramp(u, 2.3, 3.6), 0.42], 0.95);
          return w.keeper.hand('right');
        });
      },
      camera: cam.handheld(cam.between(
        cam.still({ pos: [-12.5, 2.62, -0.28], look: [-12.64, 2.46, 1.5], lens: 42 }),
        cam.still({ pos: [-12.52, 2.61, -0.1], look: [-12.66, 2.46, 1.5], lens: 42 }), { ease: 'linear' }), { amount: 0.1 }),
      action: [
        { at: 0, does: 'Inside the warm dim carriage a small boy sleeps with his cheek against the window, the glass beaded with rain. Outside, out of the dark, the signalman climbs into view, soaked and gasping, and lifts his red lantern to see in. His breath clouds the glass, and red light falls on his wet face and on the child' },
        { at: 2.2, does: 'He sees that the child is asleep and at once lowers the lantern, so that the light will not wake him. The red glow sinks out of the picture. His breathing slows and his face softens' },
      ],
      light: 'One weak amber lamp inside the wooden carriage. Outside it is night, and the old man\'s face is lit red from below by his lantern',
      sound: ['a sleeping child breathing', 'a clock ticking', 'soft rain on glass', 'muffled: hot iron ticking, a man\'s breath'],
      ends: 'the old man looking through the glass at the sleeping child, the red light gone, only the amber lamp left',
      allow: ['subject cut by the frame', 'stands on nothing', 'view blocked'],
    },
  ],
};
