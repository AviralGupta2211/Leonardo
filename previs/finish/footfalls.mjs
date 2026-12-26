// Run from previs with node finish/footfalls.mjs. Frames are zero-based, shots one-based.
import { pathToFileURL } from 'node:url';
import { Box3 } from 'three';
import signal from '../films/signal-2/film.js';
import { Stage } from '../kit/stage.js';

// The keeper's origin follows the authored walking surface. Measure the lowest corner of
// each rotated boot relative to that surface in world coordinates.
function clearances(stage, frame, shot) {
  stage.frame(frame, shot.index);
  const { keeper } = stage.world;
  if (!keeper?.playing || !keeper.node.visible || keeper.feet?.length !== 2) {
    throw new Error(`Missing captured keeper at frame ${frame}`);
  }
  const floor = keeper.ground().y;
  return keeper.feet.map((foot) => {
    const height = new Box3().setFromObject(foot, true).min.y - floor;
    if (!Number.isFinite(height)) throw new Error(`Invalid boot height at frame ${frame}`);
    return height;
  });
}

function passage(stage, ids, walking = false) {
  const shots = ids.map((id) => {
    const shot = stage.film.shots.find((s) => s.id === id);
    if (!shot) throw new Error(`Missing Signal-2 shot: ${id}`);
    return shot;
  });
  // Walking captures can settle just above the path. A low swing passes through this
  // band briefly. Sprint contacts cross the path and have a shorter stance.
  const threshold = walking ? 0.025 : 0;
  const hold = Math.ceil(stage.film.fps * (walking ? 0.1 : 0.05));
  const events = [];
  // Sample the incoming motion one frame before this cut. An already planted boot is
  // silent, but an actual landing on the first visible frame belongs to the shot.
  const before = clearances(stage, shots[0].start - 1, shots[0]);
  const feet = before.map((height) => ({ lifted: height > threshold, onset: null }));
  for (const [i, shot] of shots.entries()) {
    if (i && shots[i - 1].end + 1 !== shot.start) {
      throw new Error('Expected adjacent run and boots shots');
    }
    for (let frame = shot.start; frame <= shot.end; frame++) {
      clearances(stage, frame, shot).forEach((height, index) => {
        const foot = feet[index];
        if (height > threshold) {
          foot.onset = null;
          if (height > 0.05) foot.lifted = true; // clear the floor before another strike
        } else if (foot.lifted) {
          const side = index === 0 ? 'left' : 'right';
          foot.onset ??= { frame, side, shot: shot.index };
          if (frame - foot.onset.frame + 1 >= hold) {
            events.push(foot.onset);
            foot.lifted = false;
          }
        }
      });
    }
  }
  return events;
}

export function footfalls(film = signal) {
  const stage = new Stage(film);
  const events = [
    ...passage(stage, ['bridge'], true),
    ...passage(stage, ['run', 'boots']), // the same stride continues across this cut
    ...passage(stage, ['against']),
  ];
  return { fps: stage.film.fps, events };
}

if (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url) {
  console.log(JSON.stringify(footfalls()));
}
