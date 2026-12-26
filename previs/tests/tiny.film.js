// The small film again, a second and a half long, for tests that really draw. An awning hangs across
// the yard at a height of 2.5 m. It has an upper side only, so nobody in the yard can see it.
import { small } from './small.js';

const film = small({ size: [420, 180],
  shots: ([walk, stop]) => [{ ...walk, seconds: 1, action: [] }, { ...stop, seconds: 0.5, says: [], action: [] }] });

export default { ...film,
  build(k) {
    k.set('awning').terrain({ width: 20, depth: 4, height: () => 2.5, cells: 2 });
    return film.build(k);
  } };
