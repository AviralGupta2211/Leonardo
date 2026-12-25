// Draws a draft: one clean and one review file for each shot, the passes and the measurements.
import { once } from 'node:events';
import { createReadStream, createWriteStream, mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { finished, pipeline } from 'node:stream/promises';
import { createGzip } from 'node:zlib';
import { openFilm } from './browser.mjs';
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
        const clean = encoder(shotFile(out, shot.index), { ...film, flip: true });
        const notes = review ? encoder(shotFile(out, shot.index, 'review'), { width: 1920, height: 1080, fps: film.fps, crf: 20 }) : null;
        const ids = passes ? gzipped(join(out, 'passes', `id-${key}.gz`)) : null;
        const depth = passes ? gzipped(join(out, 'passes', `depth-${key}.gz`)) : null;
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
        log(`shot ${shot.index} of ${film.shots.length}: ${shot.frames} frames, ${((Date.now() - started) / 1000).toFixed(0)} s since the start`);
      }
    }));
    const board = await opened.pages[0].call('board', facts);
    writeFileSync(join(out, 'board.png'), Buffer.from(board.split(',')[1], 'base64'));
  } finally { await opened.close(); }
  const every = film.shots.map((s) => s.index);
  if (chosen.length === every.length) {
    await join709(every.map((i) => shotFile(out, i)), join(out, 'clean.mp4'));
    if (review) { await join709(every.map((i) => shotFile(out, i, 'review')), join(out, 'review.mp4')); rmSync(join(out, 'review'), { recursive: true }); }
    if (passes) await joinPasses(out, film, small);
  }
  return { seconds: (Date.now() - started) / 1000 };
}

// Gzip files can be joined end to end and still read as one, so no pass is unpacked here.
async function joinPasses(out, film, { width, height }) {
  for (const [name, file] of [['id', 'id.u8.gz'], ['depth', 'depth.u16.gz']]) {
    const parts = film.shots.map((shot) => join(out, 'passes', `${name}-${two(shot.index)}.gz`));
    await append(parts, createWriteStream(join(out, 'passes', file)));
    for (const part of parts) rmSync(part);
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
