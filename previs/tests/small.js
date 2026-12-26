// A film small enough to read at a glance: a yard, a woman, a crate. The tests change one thing in it
// at a time. `small()` is a film without a fault.
import { cam, path, ramp } from '../kit/index.js';

const walk = path([[-3, 0], [3, 0]]);

export function small(change = {}) {
  const film = {
    name: 'small', size: [840, 360], fps: 24, seed: 3,
    look: { medium: 'Photorealistic live-action footage', light: 'Low evening sun from behind the wall', palette: 'Warm stone and one red coat', texture: 'Dust in the air, worn cloth' },
    places: { yard: { is: 'a walled stone yard', shapes: 'the grey walls are old stone' } },
    cast: {
      maya: { label: 'Maya', class: 'person', colour: '#c83030', is: 'a woman of thirty in a red work coat' },
      crate: { label: 'the crate', colour: '#2f6fb0', is: 'a blue wooden crate' },
    },
    sheets: [{ id: 'maya', of: 'maya', kind: 'person' }, { id: 'yard', of: 'yard', kind: 'place' }],
    sound: { bed: 'a light wind' },
    build(k) {
      const yard = k.set('yard');
      yard.box({ size: [40, 0.2, 40], at: [0, -0.1, 0], name: 'ground' });
      yard.box({ size: [40, 5, 0.4], at: [0, 2.5, -9], name: 'wall' });
      k.person('maya');
      const crate = k.thing('crate', { tall: 0.8 });
      crate.box({ size: [0.8, 0.8, 0.8], at: [0, 0.4, 0] });
      return {};
    },
    shots: [
      {
        id: 'walk', seconds: 4, main: 'maya', place: 'yard',
        act(t, w) { w.maya.go(walk, 1.2 + 1.2 * t); w.crate.at([2.6, 0, -1.5], 20); },
        camera: cam.still({ pos: [0, 1.5, 9], look: [0, 1.1, 0], lens: 35 }),
        action: [{ at: 0, does: 'Maya crosses the yard towards the crate' }],
        sound: ['footsteps on gravel'],
      },
      {
        id: 'stop', seconds: 3, main: 'maya', place: 'yard',
        act(t, w) { w.maya.at([1.6, 0, 0], 90).lean(3 - 3 * ramp(t, 0.4, 1.4)); w.crate.at([2.6, 0, -1.5], 20); },
        camera: cam.frame('maya', { size: 'medium close-up', lens: 50, looks: 'right', turn: 25 }),
        action: [{ at: 0.5, does: 'She stops and listens' }],
        says: [{ who: 'maya', line: 'Who is there?', at: 1, to: 2.2 }],
      },
    ],
  };
  return { ...film, ...change, cast: { ...film.cast, ...change.cast }, shots: change.shots ? change.shots(film.shots) : film.shots };
}

// The same film with some fields of one shot replaced. `index` counts from 1.
export const withShot = (index, fields, change = {}) => small({ ...change, shots: (shots) => shots.map((s, i) => (i === index - 1 ? { ...s, ...fields } : s)) });
