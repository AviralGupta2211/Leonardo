// The drawing itself, in a real browser: right frames, right colours, right places, right files.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, statSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { after, before, test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { gunzipSync } from 'node:zlib';
import { Stage } from '../kit/stage.js';
import { openFilm } from '../lib/browser.mjs';
import { factsOf, study } from '../lib/facts.mjs';
import { render, shotFile, tailFile } from '../lib/render.mjs';
import film from './tiny.film.js';

const FILM = fileURLToPath(new URL('tiny.film.js', import.meta.url));
const count = (file) => Number(execFileSync('ffprobe', ['-v', 'error', '-count_frames', '-select_streams', 'v', '-show_entries', 'stream=nb_read_frames', '-of', 'csv=p=0', file]));
const pixels = (file, n) => execFileSync('ffmpeg', ['-v', 'error', '-i', file, '-vf', `select=eq(n\\,${n})`, '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-']);

let folder;
let trouble = false;
before(async () => {
  folder = mkdtempSync(join(tmpdir(), 'previs-'));
  try { await (await openFilm(FILM)).close(); } catch (error) {
    if (process.env.PREVIS_REQUIRE_BROWSER) throw error; // a test that did not run is no pass
    trouble = error.message;
  }
});
after(() => rmSync(folder, { recursive: true }));

test('a frame is the same on every page and in every order', async (t) => {
  if (trouble) return t.skip(trouble);
  const opened = await openFilm(FILM, { pages: 2 });
  try {
    const codes = await Promise.all(opened.pages.map(async ({ call }, i) => {
      const order = i ? [30, 12, 0] : [0, 12, 30];
      const out = {};
      for (const n of order) out[n] = await call('code', n);
      return out;
    }));
    assert.deepEqual(codes[0], codes.at(-1));
    assert.notEqual(codes[0][0], codes[0][12]);
  } finally { await opened.close(); }
});

test('a film of the toolkit can build on the film next door', async (t) => {
  if (trouble) return t.skip(trouble);
  const opened = await openFilm(fileURLToPath(new URL('../films/signal-2/film.js', import.meta.url)));
  try { assert.ok(await opened.pages[0].call('code', 0)); } finally { await opened.close(); }
});

test('a render writes every file, and the picture agrees with the measurements', async (t) => {
  if (trouble) return t.skip(trouble);
  const stage = new Stage(film);
  const facts = study(stage).map((s) => factsOf(stage, s));
  await render(FILM, { ...stage.film, names: stage.things.map((x) => x.name) }, { shots: facts }, folder, { review: false });
  assert.deepEqual([shotFile(folder, 1), shotFile(folder, 2), tailFile(folder, 1), tailFile(folder, 2), join(folder, 'clean.mp4')].map(count), [24, 12, 72, 84, 36]);
  assert.ok(statSync(join(folder, 'board.png')).size > 1000);

  const lines = readFileSync(join(folder, 'metrics-shot-01.jsonl'), 'utf8').trim().split('\n').map((line) => JSON.parse(line));
  assert.equal(lines.length, 24);
  const [x0, y0, x1, y1] = lines[12].objects.maya.box;
  const picture = pixels(join(folder, 'clean.mp4'), 12);
  const at = 3 * (Math.round(((y0 + y1) / 2) * 180) * 420 + Math.round(((x0 + x1) / 2) * 420));
  const [r, g, b] = picture.subarray(at, at + 3);
  assert.ok(r > 1.8 * g && r > 1.8 * b, `the middle of the red figure is ${r}, ${g}, ${b}`);

  const { id, depth, width, height, frames } = JSON.parse(readFileSync(join(folder, 'passes/passes.json'), 'utf8'));
  const ids = gunzipSync(readFileSync(join(folder, 'passes', id.file)));
  assert.equal(ids.length, width * height * frames);
  const far = gunzipSync(readFileSync(join(folder, 'passes', depth.file)));
  assert.equal(far.length, 2 * ids.length);
  const wall = far.readUInt16LE(2 * (12 * width * height + Math.floor(0.15 * height) * width + Math.floor(0.1 * width)));
  assert.ok(wall > 1700 && wall < 1900, `behind the awning is the wall, 18 m away, not something at ${wall} cm`);
  const seen = ids[12 * width * height + Math.floor(((y0 + y1) / 2) * height) * width + Math.floor(((x0 + x1) / 2) * width)];
  assert.equal(id.names[seen], 'maya');
});
