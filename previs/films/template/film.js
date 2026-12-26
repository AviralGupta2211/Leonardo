// The dog comes home. Thirteen seconds, three shots: a small film to copy and change.
//
//   node previs/cli.mjs check previs/films/template/film.js      faults, in a second
//   node previs/cli.mjs still previs/films/template/film.js      one frame of each shot
//   node previs/cli.mjs render previs/films/template/film.js     everything
//
// The street runs along X. She walks to the right of the picture and the dog comes from the right,
// so the camera stays on the +Z side of the street in every shot.
import { cam, distance, path, ramp } from 'previs';

const walk = path([[-8, 0.6], [4, 0.6]]);
const home = path([[17, -1.6], [9, -1], [3.2, 0.5]]);

export default {
  name: 'template',
  title: 'The dog comes home',
  logline: 'A woman calls for her lost dog in an empty street at dawn, and he comes.',
  size: [1680, 720], // 21:9
  fps: 24,

  // How the finished film looks. Say what a camera would see, not how it should feel.
  look: {
    medium: 'Photorealistic live-action footage, shot on location in an old Indian hill town',
    light: 'Dawn before the sun is up: soft blue light from the sky, one warm bulb over a shop door',
    palette: 'Faded blue and ochre walls, wet grey stone, one strong red',
    texture: 'Peeling paint, wet cobbles that shine, thin mist, real skin with pores, worn wool',
  },
  places: {
    street: {
      is: 'a narrow cobbled street of two-storey houses with wooden shutters, wet from the night',
      shapes: 'the grey boxes are old plastered houses with closed wooden shutters',
    },
  },

  // Everyone and everything that matters gets one flat colour that nothing else has.
  cast: {
    asha: { label: 'the woman', class: 'person', colour: '#c8322b', height: 1.62, one: 'one woman',
      is: 'an Indian woman of about seventy with white hair in a bun, in a long red wool shawl over a grey salwar kameez' },
    moti: { label: 'the dog', class: 'dog', colour: '#d9a21e', one: 'one dog',
      is: 'a thin, scruffy, sand-coloured street dog with one bent ear' },
  },
  sheets: [
    { id: 'asha', of: 'asha', kind: 'person' },
    { id: 'moti', of: 'moti', kind: 'animal' },
  ],
  sound: { bed: 'dripping gutters and far-off crows' },

  // The world, in metres. +Y is up. Scenery is grey; `tone` runs from 0 (black) to 1 (white).
  build(k) {
    const ground = k.set('street', { tone: 0.34 });
    ground.box({ size: [90, 0.2, 40], at: [4, -0.1, 16] });
    const houses = k.set('houses', { tone: 0.55 });
    const random = k.rng('houses');
    for (let x = -22; x < 32; x += 5) {
      const high = 5.4 + 1.6 * random();
      houses.box({ size: [4.9, high, 4], at: [x, high / 2, -4.6], tone: 0.46 + 0.16 * random() });
      for (const y of [1.6, 4.2]) houses.box({ size: [1.1, 1.3, 0.12], at: [x + 0.8, y, -2.56], tone: 0.3 });
    }
    k.person('asha', { arms: true, legs: true });
    k.animal('moti', { height: 0.52 });
  },

  shots: [
    {
      id: 'street', name: 'The empty street', seconds: 5, main: 'asha', place: 'street', key: 1.5,
      act(t, w) {
        w.asha.go(walk, distance(t, [[0, 0.9], [3.6, 0.9], [4.6, 0]]));
        w.moti.show(false);
      },
      camera: cam.through([
        { at: 0, pos: [-13.2, 1.5, 3.3], look: [-5, 1.55, -0.5], lens: 32 },
        { at: 5, pos: [-10.6, 1.5, 3.1], look: [-2.4, 1.5, -0.5], lens: 32 },
      ]),
      action: [
        { at: 0, does: 'The woman walks slowly along the empty street, looking into every doorway' },
        { at: 3.8, does: 'She stops and pulls the shawl round her shoulders' },
      ],
      sound: ['slow steps on wet stone'],
    },
    {
      id: 'call', name: 'The call', seconds: 3, main: 'asha', place: 'street', key: 1.4,
      act(t, w) {
        w.asha.at([-4.1, 0, 0.6], 90).look(-14 * ramp(t, 0.2, 0.8), 6 - 10 * ramp(t, 0.2, 0.8));
        w.moti.show(false);
      },
      camera: cam.handheld(cam.frame('asha', { size: 'medium close-up', lens: 50, looks: 'right', turn: 38 }), { amount: 0.15 }),
      action: [
        { at: 0, does: 'She looks up along the street, her breath white in the cold' },
        { at: 0.9, does: 'She calls the name softly, then listens' },
      ],
      says: [{ who: 'asha', line: 'Moti? Moti!', language: 'Hindi', at: 1, to: 2.2, manner: 'softly, not hoping for much' }],
      sound: ['far away, one bark'],
    },
    {
      id: 'home', name: 'Home', seconds: 5, main: 'moti', place: 'street', key: 3,
      act(t, w) {
        w.moti.go(home, distance(t, [[0, 5.1], [2.1, 5.1], [3.4, 0]]));
        const down = ramp(t, 2.4, 3.6);
        w.asha.at([2, 0, 0.6], 90).crouch(0.7 * down).lean(35 * down).look(0, 25 * ramp(t, 1.2, 2.4) - 20 * down);
        w.asha.reach('left', w.asha.hand('left').lerp(w.moti.focus(), ramp(t, 2.6, 3.8)));
      },
      camera: cam.between(
        cam.still({ pos: [0.2, 1.15, 5.4], look: [6.4, 0.9, -1.2], lens: 30 }),
        cam.still({ pos: [2.2, 0.8, 4.4], look: [2.7, 0.75, 0.5], lens: 34 })),
      action: [
        { at: 0, does: 'The dog races down the wet street towards her, ears flat' },
        { at: 3, does: 'He reaches her, wagging his whole body, and she crouches down to him laughing' },
      ],
      sound: ['claws on stone', 'a happy whine', 'the woman laughing'],
    },
  ],
};
