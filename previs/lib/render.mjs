// Draws a draft: one clean and one review file for each shot, the passes and the measurements.
import { once } from 'node:events';
import { createReadStream, createWriteStream, existsSync, mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { finished, pipeline } from 'node:stream/promises';
import { createGzip } from 'node:zlib';
import { openFilm } from './browser.mjs';
import { note, outdated } from './drawn.mjs';
import { encoder, join709 } from './video.mjs';

const two = (n) => String(n).padStart(2, '0');

function gzipped(path) {
  const gzip = createGzip({ level: 6 });
  const done = pipeline(gzip, createWriteStream(path));
  return { write: (data) => new Promise((ok) => (gzip.write(data) ? ok() : gzip.once('drain', ok))), close: async () => { gzip.end(); await done; } };
}

// Add files to the end of an open stream. A pipeline for each would leave its listeners behind.
async function append(files, target) {
  for (const file of files) for await (const part of createReadStream(file)) if (!target.write(part)) await once(target, 'drain');
  target.end();
  await finished(target);
}

export const shotFile = (out, index, kind = 'shots') => join(out, kind, `shot-${two(index)}.mp4`);
export const tailFile = (out, index) => join(out, 'shots', `tail-${two(index)}.mp4`);
const passFile = (out, index, name) => join(out, 'passes', `${name}-${two(index)}.gz`);

// Draw the given shots (all by default) into `out`. Several pages share the shots between them.
export async function render(filmPath, film, facts, out, { shots, pages = 2, review = true, passes = true, log = () => {} } = {}) {
  const chosen = film.shots.filter((s) => !shots || shots.includes(s.index));
  for (const folder of ['shots', 'review', 'passes']) mkdirSync(join(out, folder), { recursive: true });
  const small = { width: Math.round(film.width / 5 / 2) * 2, height: Math.round(film.height / 5 / 2) * 2 };
  const opened = await openFilm(filmPath, { pages: Math.min(pages, chosen.length) });
  const started = Date.now();
  try {
    const queue = [...chosen].sort((a, b) => b.frames - a.frames);
    await Promise.all(opened.pages.map(async (page) => {
      for (let shot = queue.shift(); shot; shot = queue.shift()) {
        const key = two(shot.index);
        note(out, shot.index, null); // if this run is stopped, nobody takes half a file for a whole one
        for (const file of [shotFile(out, shot.index, 'review'), passFile(out, shot.index, 'id'), passFile(out, shot.index, 'depth'), tailFile(out, shot.index)]) rmSync(file, { force: true });
        const clean = encoder(shotFile(out, shot.index), { ...film, flip: true });
        const notes = review ? encoder(shotFile(out, shot.index, 'review'), { width: 1920, height: 1080, fps: film.fps, crf: 20 }) : null;
        const ids = passes ? gzipped(passFile(out, shot.index, 'id')) : null;
        const depth = passes ? gzipped(passFile(out, shot.index, 'depth')) : null;
        const streams = { [`clean-${key}`]: clean, [`review-${key}`]: notes, [`id-${key}`]: ids, [`depth-${key}`]: depth };
        for (const [name, stream] of Object.entries(streams)) if (stream) opened.sinks.set(name, (data) => stream.write(data));
        const records = await page.call('run', { from: shot.start, to: shot.end, clean: `clean-${key}`, review: review && `review-${key}`,
          passes: passes && { ...small, id: `id-${key}`, depth: `depth-${key}` }, facts });
        await Promise.all(Object.values(streams).filter(Boolean).map((s) => s.close()));
        if (shot.tail) {
          const tail = encoder(tailFile(out, shot.index), { ...film, flip: true });
          opened.sinks.set(`tail-${key}`, (data) => tail.write(data));
          await page.call('tail', { index: shot.index, clean: `tail-${key}` });
          await tail.close();
        }
        writeFileSync(join(out, `metrics-shot-${key}.jsonl`), records.map((r) => `${JSON.stringify(r)}\n`).join(''));
        note(out, shot.index, facts.shots[shot.index - 1].code);
        log(`shot ${shot.index} of ${film.shots.length}: ${shot.frames} frames, ${((Date.now() - started) / 1000).toFixed(0)} s since the start`);
      }
    }));
    const board = await opened.pages[0].call('board', facts);
    writeFileSync(join(out, 'board.png'), Buffer.from(board.split(',')[1], 'base64'));
  } finally { await opened.close(); }
  await joinAll(out, film, facts, small, log);
  return { seconds: (Date.now() - started) / 1000 };
}

// The files that show the whole film are joined again after every drawing. While a shot is missing or
// older than the film file there are none, because nothing in them would say which shot is wrong.
async function joinAll(out, film, facts, small, log) {
  for (const name of ['clean.mp4', 'review.mp4', 'passes/passes.json', 'passes/id.u8.gz', 'passes/depth.u16.gz']) rmSync(join(out, name), { force: true });
  const old = outdated(out, facts.shots);
  if (old.length) { log(`clean.mp4, review.mp4 and the passes wait for shot ${old.join(', ')}: missing, or changed since it was drawn. Draw it with --shots ${old.join(',')}`); return; }
  const every = (file) => film.shots.map((s) => file(s.index));
  await join709(every((i) => shotFile(out, i)), join(out, 'clean.mp4'));
  if (every((i) => shotFile(out, i, 'review')).every(existsSync)) await join709(every((i) => shotFile(out, i, 'review')), join(out, 'review.mp4'));
  if (every((i) => passFile(out, i, 'depth')).every(existsSync)) await joinPasses(out, film, small);
}

// Gzip files can be joined end to end and still read as one, so no pass is unpacked here.
async function joinPasses(out, film, { width, height }) {
  for (const [name, file] of [['id', 'id.u8.gz'], ['depth', 'depth.u16.gz']]) {
    await append(film.shots.map((shot) => passFile(out, shot.index, name)), createWriteStream(join(out, 'passes', file)));
  }
  const names = Object.fromEntries(film.names.map((n, i) => [i + 1, n]));
  writeFileSync(join(out, 'passes/passes.json'), `${JSON.stringify({ width, height, frames: film.frames, fps: film.fps,
    id: { file: 'id.u8.gz', names }, depth: { file: 'depth.u16.gz', unit_m: 0.01, none: 65535 } }, null, 1)}\n`);
}

// Quick pictures of single frames, side by side. `at` is a list of [shot index, seconds].
export async function stills(filmPath, film, facts, at, { width = 640, review = false } = {}) {
  const opened = await openFilm(filmPath);
  try {
    const pictures = [];
    for (const [index, t] of at) {
      const shot = film.shots[index - 1];
      const n = Math.min(shot.end, shot.start + Math.round(t * film.fps));
      const url = await opened.pages[0].call('still', n, { width, review, facts });
      pictures.push(Buffer.from(url.split(',')[1], 'base64'));
    }
    return pictures;
  } finally { await opened.close(); }
}
