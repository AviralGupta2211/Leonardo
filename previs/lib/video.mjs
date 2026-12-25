// Sends raw frames to ffmpeg, and joins and cuts files without encoding them again.
import { spawn } from 'node:child_process';
import { mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';

const QUIET = ['-hide_banner', '-nostdin', '-loglevel', 'error', '-y'];
// Without these tags players guess the colour matrix, and saturated colours shift.
export const BT709 = ['-pix_fmt', 'yuv420p', '-color_range', 'tv', '-colorspace', 'bt709',
  '-color_primaries', 'bt709', '-color_trc', 'bt709', '-movflags', '+faststart'];

export function ffmpeg(args, { input = false } = {}) {
  const child = spawn('ffmpeg', [...QUIET, ...args], { stdio: [input ? 'pipe' : 'ignore', 'pipe', 'pipe'] });
  let message = '';
  child.stderr.on('data', (d) => { message += d; });
  const out = [];
  child.stdout.on('data', (d) => out.push(d));
  const done = new Promise((good, bad) => {
    child.on('error', (error) => bad(new Error(error.code === 'ENOENT' ? 'ffmpeg is not installed or not on PATH' : error.message)));
    child.on('close', (code) => (code ? bad(new Error(`ffmpeg failed: ${message.trim().split('\n').slice(-3).join(' | ')}`)) : good(Buffer.concat(out))));
  });
  return { child, done };
}

// A video file that takes raw RGBA frames. `flip` for frames whose bottom row comes first.
export function encoder(path, { width, height, fps, flip = false, crf = 14 }) {
  mkdirSync(dirname(path), { recursive: true });
  const filters = [...(flip ? ['vflip'] : []), 'scale=out_color_matrix=bt709:out_range=tv'];
  const { child, done } = ffmpeg(['-f', 'rawvideo', '-pixel_format', 'rgba', '-video_size', `${width}x${height}`,
    '-framerate', String(fps), '-i', '-', '-vf', filters.join(','), '-c:v', 'libx264', '-preset', 'medium',
    '-crf', String(crf), ...BT709, resolve(path)], { input: true });
  done.catch(() => {}); // reported by write() or close()
  const size = width * height * 4;
  return {
    async write(frame) {
      if (frame.length !== size) throw new Error(`a frame has ${frame.length} bytes, expected ${size}`);
      if (!child.stdin.write(frame)) await Promise.race([new Promise((ok) => child.stdin.once('drain', ok)), done]);
    },
    async close() { child.stdin.end(); await done; },
  };
}

// Join files that were encoded alike. The pictures are copied, not encoded again.
export async function join709(files, out) {
  mkdirSync(dirname(out), { recursive: true });
  const list = join(tmpdir(), `previs-${process.pid}-${Math.random().toString(36).slice(2)}.txt`);
  writeFileSync(list, files.map((f) => `file '${resolve(f).replaceAll("'", "'\\''")}'\n`).join(''));
  await ffmpeg(['-f', 'concat', '-safe', '0', '-i', list, '-c', 'copy', '-movflags', '+faststart', resolve(out)]).done;
}
