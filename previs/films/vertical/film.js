// Tea on the terrace. Fourteen seconds, four shots, upright for a phone and drawn in flat colour.
//
//   node previs/cli.mjs check previs/films/vertical/film.js
//   node previs/cli.mjs render previs/films/vertical/film.js
//
// Three things differ from films/template: `size` is 9:16, `look.drawn` asks for a drawing and not a
// photograph, and the walk is a recording, imported by a name that works from any folder.
// An upright picture is narrow. Stack things: ground, subject, house, hill, sky. Let the camera rise
// and sink more than it slides, and bring people towards it or away from it instead of across.
import { cam, distance, path, ramp } from 'previs';
import walks from 'previs/moves/walk.js';

const terrace = path([[-2.6, 2.2], [0.2, 2.5], [2.2, 3.4]]);
const RAIL = 5.2; // how far out the railing stands, in metres from the wall

export default {
  name: 'vertical',
  title: 'Tea on the terrace',
  logline: 'Early morning at a small house in the hills: she carries the tea out and the sun comes up.',
  size: [720, 1280], // 9:16, the size at which video models make upright clips
  fps: 24,

  look: {
    drawn: true,
    medium: 'Hand-drawn 2D animation in flat colour with thin dark outlines, like a picture book',
    light: 'Early morning, a pale yellow sky and long soft shapes of shade in one darker tone',
    palette: 'Cream walls, a brick red roof, dark green hills, one bright orange shawl',
    texture: 'Plain areas of colour, a little paper grain',
  },
  places: {
    terrace: {
      is: 'the stone terrace of a small two-storey house with a pitched roof, high above a valley of wooded hills',
      shapes: {
        house: 'the pale block with the slanted top is the house, and its darker squares are wooden windows and a door',
        floor: 'the flat ground is a terrace of large stone slabs',
        rail: 'the thin posts with one bar along the top are a plain wooden railing',
        hills: 'the large rounded shapes far behind are wooded hills, one behind the other, and the flat ground deep below is the valley',
      },
    },
  },
  cast: {
    mira: { label: 'the woman', class: 'person', colour: '#e0741c', height: 1.64, one: 'one woman',
      is: 'an Indian woman of about thirty with a long black plait, in a bright orange shawl over a dark blue kurta' },
    tray: { label: 'the tray', colour: '#2b6fb3', count: false, reads: 'the small blue shape',
      is: 'a round steel tray with one kettle and two glasses of tea' },
  },
  sheets: [
    { id: 'mira', of: 'mira', kind: 'person' },
    { id: 'terrace', of: 'terrace', kind: 'place' },
  ],
  sound: { bed: 'birds waking up in the trees and a light wind' },

  build(k) {
    const floor = k.set('floor', { tone: 0.42 });
    floor.box({ size: [16, 0.3, RAIL + 5], at: [0, -0.15, (RAIL - 5) / 2] });
    const house = k.set('house', { tone: 0.78 });
    house.box({ size: [7, 5.2, 4], at: [0, 2.6, -2] });
    for (const side of [-1, 1]) house.box({ size: [4.4, 0.24, 5], at: [side * 1.95, 5.95, -2], turn: [0, 0, side * -24], tone: 0.3 });
    const gable = new k.THREE.Shape([[-3.5, 5.2], [3.5, 5.2], [0, 6.65]].map(([x, y]) => new k.THREE.Vector2(x, y)));
    house.mesh({ geometry: new k.THREE.ExtrudeGeometry(gable, { depth: 4, bevelEnabled: false }), at: [0, 0, -4] });
    house.box({ size: [1.1, 2.2, 0.12], at: [-1.9, 1.1, 0.02], tone: 0.34 });
    for (const [x, y] of [[0.5, 1.6], [2.3, 1.6], [-1.9, 4], [0.5, 4], [2.3, 4]]) house.box({ size: [1.1, 1.2, 0.12], at: [x, y, 0.02], tone: 0.34 });
    const rail = k.set('rail', { tone: 0.22 });
    for (let x = -7.5; x <= 7.5; x += 1.5) rail.box({ size: [0.09, 1, 0.09], at: [x, 0.5, RAIL - 0.2] });
    rail.bar({ from: [-7.6, 1, RAIL - 0.2], to: [7.6, 1, RAIL - 0.2], width: 0.12 });
    const hills = k.set('hills', { tone: 0.5 });
    hills.box({ size: [600, 1, 600], at: [0, -16, 0], tone: 0.4 }); // or the terrace floats in the sky
    for (const [x, z, r, tone] of [[-26, 60, 24, 0.44], [20, 74, 30, 0.52], [-4, 110, 42, 0.62], [48, 120, 44, 0.66], [-60, 118, 44, 0.66],
      [-24, -46, 24, 0.44], [22, -60, 30, 0.52], [0, -96, 42, 0.62], [-62, 8, 30, 0.52], [-100, -30, 44, 0.62], [62, 10, 30, 0.52]]) {
      hills.ellipsoid({ radii: [r, r * 0.8, r * 0.7], at: [x, -15, z], tone });
    }
    k.person('mira', { captured: true });
    const tray = k.thing('tray', { tall: 0.3 });
    tray.cylinder({ radius: 0.2, height: 0.03, at: [0, 0, 0] });
    tray.lathe({ profile: [[0.07, 0.015], [0.09, 0.08], [0.05, 0.17], [0.015, 0.2]], at: [-0.05, 0, 0] });
    for (const x of [0.07, 0.13]) tray.cylinder({ radius: 0.03, height: 0.09, at: [x, 0.06, 0.05] });
  },

  shots: [
    {
      id: 'house', name: 'The house in the hills', seconds: 4, main: 'mira', place: 'terrace', key: 2.5,
      act(t, w) { walkOut(w, 0.5 + distance(t, [[0, 0.75], [4, 0.75]])); },
      camera: cam.through([
        { at: 0, pos: [3.4, 7.6, 19], look: [0, 4.9, 0], lens: 30 },
        { at: 4, pos: [2.2, 3.2, 14.5], look: [0, 2.7, 0], lens: 30 },
      ]),
      action: [{ at: 0, does: 'The woman comes along the terrace of the quiet house carrying a tray, and mist lifts off the hills behind the roof' }],
      sound: ['soft steps on stone'],
    },
    {
      id: 'walk', name: 'She carries the tea', seconds: 3.5, main: 'mira', place: 'terrace', key: 1.6,
      act(t, w) { walkOut(w, 1.6 + distance(t, [[0, 0.8], [3.5, 0.8]])); },
      camera: cam.ride('mira', { ahead: 3, left: 0.9, up: 1.35, lens: 42, y: 0.36 }),
      action: [{ at: 0, does: 'She walks with small careful steps, her eyes on the full glasses, and the end of the shawl swings behind her' }],
      sound: ['glasses touching', 'soft steps on stone'],
    },
    {
      id: 'glasses', name: 'Steam', seconds: 2.5, main: 'tray', place: 'terrace', key: 1,
      act(t, w) { w.mira.show(false); w.tray.at([1.6, 1.09, RAIL - 0.2], 20 + 5 * ramp(t, 0, 0.5)); },
      camera: cam.through([
        { at: 0, pos: [1.15, 1.62, RAIL - 1.5], look: [1.6, 1.2, RAIL - 0.2], lens: 55 },
        { at: 2.5, pos: [1.35, 1.42, RAIL - 1.25], look: [1.6, 1.2, RAIL - 0.2], lens: 55 },
      ]),
      action: [{ at: 0, does: 'The tray settles on the wooden railing, the tea rocks in the glasses and steam curls up from it' }],
      sound: ['a tray set down on wood'],
    },
    {
      id: 'sun', name: 'The sun comes up', seconds: 4, main: 'mira', place: 'terrace', key: 2.4,
      act(t, w) {
        w.mira.at([2.25, 0, RAIL - 0.75], 0).lean(4 - 3 * ramp(t, 0.3, 2.2), 1.5 * Math.sin(1.3 * t)).look(-10 + 16 * ramp(t, 0.6, 2.6), 8 - 14 * ramp(t, 0.4, 2));
        w.tray.at([1.6, 1.09, RAIL - 0.2], 25);
      },
      camera: cam.through([
        { at: 0, pos: [1.7, 1.5, 1.7], look: [1.8, 1.3, RAIL + 2], lens: 30 },
        { at: 4, pos: [1.5, 2.2, 0.7], look: [1.7, 1.75, RAIL + 6], lens: 30 },
      ]),
      action: [
        { at: 0, does: 'She stands at the railing beside the tray and breathes out slowly' },
        { at: 1.8, does: 'The rim of the sun comes up behind the hills and the valley turns from blue to gold' },
      ],
      sound: ['a cock crowing far below'],
    },
  ],
};

// She walks as somebody really walked, and holds the tray in front of her with both hands.
function walkOut(w, metres) {
  w.mira.follow(terrace, metres, walks, { seed: 2 });
  const [left, right] = [1, -1].map((side) => w.mira.point([side * 0.17, 1.04, 0.3]));
  w.tray.at(left.clone().lerp(right, 0.5).toArray(), w.mira.body());
  w.mira.reach('left', left).reach('right', right);
}
