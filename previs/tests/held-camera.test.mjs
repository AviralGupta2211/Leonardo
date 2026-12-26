// A still can be the first request for a shot. It must agree with the moving picture.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { cam, Stage } from '../kit/index.js';
import { codeOf } from '../lib/drawn.mjs';
import { small } from './small.js';

function yard(camera) {
  return small({
    fps: 4,
    build(k) {
      small().build(k);
      return { offset: 0, times: [], poses: [], made: [] };
    },
    act(story, w, s) {
      w.times.push(story);
      s.once('work', () => w.made.push(s.index));
    },
    shots: (shots) => shots.map((shot, i) => ({
      ...shot, camera, story: 5 * i, speed: 2,
      act(t, w, s) {
        w.poses.push([s.index, t]);
        w.maya.at([w.offset + s.story, 0, 0], 30 * t);
      },
    })),
  });
}

const view = (stage, n) => {
  const { pose } = stage.frame(n);
  return [pose.pos.toArray(), pose.look.toArray(), pose.lens, pose.roll];
};

test('a direct seek holds the opening pose once per shot and per stage', () => {
  const film = yard(cam.frame('maya', { hold: true }));
  const a = new Stage(film);
  const b = new Stage(film);
  b.world.offset = 10;
  const first = view(a, 5);
  assert.equal(a.world.maya.position.x, 2.5);
  const second = view(a, 19);
  const other = view(b, 7);
  assert.notDeepEqual(first, other);
  assert.notDeepEqual(first, second);
  const { pose } = b.at(a.film.shots[0], 1);
  assert.deepEqual(pose.pos.toArray(), other[0]);
  assert.deepEqual(view(a, 1), first);
  assert.deepEqual(view(b, 0), other);
  assert.deepEqual(view(a, 17), second);
  assert.deepEqual(a.world.times, [0, 2.5, 5, 6.5, 0.5, 5.5]);
  assert.deepEqual(a.world.poses, [[1, 0], [1, 1.25], [2, 0], [2, 0.75], [1, 0.25], [2, 0.25]]);
  assert.deepEqual(a.world.made, [1, 2]);
  assert.deepEqual(b.world.times, [0, 3.5, 2, 0]);
  assert.deepEqual(b.world.made, [1]);
  assert.deepEqual(first, view(new Stage(film), 0));
  assert.deepEqual(second, view(new Stage(film), 16));
});

function composed(hold) {
  const framed = cam.frame('maya', { size: 'full', hold });
  const moving = cam.move(framed, { by: [0, 0, -1] });
  const close = cam.zoom(cam.aim(moving, 'maya'), [[0, 35], [4, 55]]);
  return cam.handheld(cam.between(cam.still({ pos: [0, 1, 6], look: [0, 1, 0] }), close));
}

test('a composed rig keeps its move, aim, zoom and shake on a seek', () => {
  const film = yard(composed('close'));
  const stage = new Stage(film);
  const expected = Array.from({ length: 16 }, (_, i) => view(stage, i));
  assert.notDeepEqual(expected[3], expected[12]);
  const fresh = new Stage(film);
  for (let i = 15; i >= 0; i -= 1) assert.deepEqual(view(fresh, i), expected[i]);
  assert.deepEqual(fresh.world.made, [1]);
});

test('starting in a tail keeps existing shot work and frames the opening', () => {
  const rig = cam.between(cam.frame('maya', { hold: 'start' }), cam.frame('maya'), { to: 6 });
  const film = yard(rig);
  const play = new Stage(film);
  const seek = new Stage(film);
  const shot = seek.film.shots[1];
  const last = shot.end + shot.tail;
  const work = shot.once('work', () => ({}));
  play.frame(shot.start);
  const expected = play.frame(last, shot.index).pose;
  assert.deepEqual(seek.frame(last, shot.index).pose, expected);
  assert.deepEqual(seek.world.poses, [[2, 0], [2, 3.75]]);
  assert.deepEqual(seek.world.made, []);
  assert.equal(shot.once('work', () => null), work);
});

test('ordinary cameras seek directly and sequential playback poses each frame once', () => {
  const free = new Stage(yard(composed(false)));
  view(free, 5);
  assert.deepEqual(free.world.poses, [[1, 1.25]]);
  assert.deepEqual(free.world.times, [2.5]);
  const held = new Stage(yard(composed('close')));
  for (let i = 0; i < held.film.frames; ++i) held.frame(i);
  const expected = held.film.shots.flatMap((s) =>
    Array.from({ length: s.frames }, (_, i) => [s.index, i / held.film.fps]));
  assert.deepEqual(held.world.poses, expected);
  assert.equal(held.world.times.length, held.film.frames);
  assert.deepEqual(held.world.made, [1, 2]);
});

const signal = new URL('../films/signal-2/film.js', import.meta.url);
test('Signal 2 agrees on its key, reversed and interleaved frames', async () => {
  const { default: film } = await import(signal);
  const play = new Stage(film);
  const { shots, frames, fps } = play.film;
  const shot = shots.find((s) => s.id === 'swing');
  const key = shot.start + Math.round(shot.key * fps);
  function state(stage, n) {
    const camera = view(stage, n);
    const { keeper, lamp } = stage.world;
    return {
      camera, hips: keeper.middle().toArray(), head: keeper.skull.matrixWorld.toArray(),
      lamp: lamp.node.matrixWorld.toArray(),
    };
  }
  const expected = Array.from({ length: frames }, (_, i) => state(play, i));
  assert.notDeepEqual(expected[key].hips, expected[shot.start].hips);
  const still = new Stage(film);
  const reverse = new Stage(film);
  assert.deepEqual(state(still, key), expected[key], `key frame ${key}`);
  for (let i = 0; i < frames; i += 1) {
    const back = frames - i - 1;
    const n = i % 2 === 0 ? i / 2 : frames - (i + 1) / 2;
    assert.deepEqual(state(reverse, back), expected[back], `reverse frame ${back}`);
    assert.deepEqual(state(still, n), expected[n], `interleaved frame ${n}`);
  }
  assert.equal(codeOf(still, still.film.shots[shot.index - 1]), codeOf(play, shot));
});
