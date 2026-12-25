// The small film again, a second and a half long, for tests that really draw.
import { small } from './small.js';

export default small({ size: [420, 180],
  shots: ([walk, stop]) => [{ ...walk, seconds: 1, action: [] }, { ...stop, seconds: 0.5, says: [], action: [] }] });
