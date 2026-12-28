#!/usr/bin/env node
// previs: draft a film in 3D, check it, draw it and compile it for a video model.
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { accessSync, constants, lstatSync, mkdtempSync, renameSync, statSync } from 'node:fs';
import { registerHooks } from 'node:module';
import { basename, dirname, join, relative, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';

const HOME = dirname(fileURLToPath(import.meta.url));
const HELP = `usage: node previs/cli.mjs <command> <film.js> [options]

  check     work through every frame without drawing and list the faults (seconds)
  plan      write timeline, spec, plan and prompts, without drawing
  still     draw single frames into one sheet
            --at 1:0.5,2:1 (shot:seconds)  --width 960  --review adds the measuring lines
  render    the same as plan, and draw everything: clean and review films, passes, measurements,
            board  --no-review  --no-passes  --pages 2 (browser pages drawing at once)
  pieces    make the clip of each shot that a video model gets, at least 4 s long
            --most 10 puts shots together into clips of up to 10 s instead
  sheets    print the prompts for the reference sheets
  keys      draw the draft frame of each shot that an image model makes real, and its prompt
  move      turn recorded movement into a move that a person of the film can play:
            move run.bvh [more.bvh ...] --out moves/run.js --credit "whose recording it is"
            --loop finds the stretch that repeats, for a walk or a run  --from 1 --to 4 (seconds)

  --shots 2,4-6 only these shots, for render, pieces and keys
  --out DIR     where to write (default previs/output/<film>)
  --form draft|words   which prompts to write (default both)`;

// What each command listens to. Anything else is refused, because a setting that does nothing looks
// the same as one that works.
const TEXT = ['out', 'form', 'most'];
const TAKES = { check: [], sheets: [], plan: TEXT, still: ['out', 'at', 'width', 'review'],
  render: [...TEXT, 'shots', 'pages', 'review', 'passes'], pieces: [...TEXT, 'shots'], keys: [...TEXT, 'shots'],
  move: ['out', 'credit', 'loop', 'from', 'to'] };

// A film can live anywhere: "previs", "previs/moves/..." and "three" always mean this toolkit's copies.
registerHooks({
  resolve(name, context, next) {
    if (name === 'previs') return next(pathToFileURL(join(HOME, 'kit/index.js')).href, context);
    if (name.startsWith('previs/moves/')) return next(pathToFileURL(join(HOME, name.slice(7))).href, context);
    if (name === 'three' || name.startsWith('three/')) return next(name, { ...context, parentURL: pathToFileURL(join(HOME, 'package.json')).href });
    return next(name, context);
  },
});

// "2,4-6" as numbers, all of them shots of the film.
function shotList(text, film) {
  if (text === undefined) return film.shots.map((s) => s.index);
  return text.split(',').flatMap((part) => {
    const [, a, b = a] = /^(\d+)(?:-(\d+))?$/.exec(part.trim()) ?? [];
    if (!film.shots[a - 1] || !film.shots[b - 1] || Number(a) > Number(b)) throw new Error(`--shots ${text}: the film has shots 1 to ${film.shots.length}, written like 2,4-6`);
    return Array.from({ length: b - a + 1 }, (_, i) => Number(a) + i);
  });
}

// "1:0.5,2:1" as pairs of a shot and a second in it.
const momentList = (text, film) => text.split(',').map((part) => {
  const [index, t] = part.split(':').map(Number);
  const shot = film.shots[index - 1];
  if (!shot || !(t >= 0 && t <= shot.seconds)) throw new Error(`--at ${part}: ${shot ? `shot ${index} lasts ${shot.seconds} s` : `the film has shots 1 to ${film.shots.length}`}, and a moment is written like 2:1.5`);
  return [index, t];
});

function number(name, text, fallback, least) {
  if (text === undefined) return fallback;
  if (!(Number(text) >= least)) throw new Error(`--${name} ${text}: give a number, ${least} or more`);
  return Number(text);
}

async function load(path) {
  if (!path || !existsSync(path)) throw new Error(`no such film: ${path ?? '(none given)'}`);
  const { Stage } = await import('./kit/stage.js');
  const { study, factsOf, brief } = await import('./lib/facts.mjs');
  const film = (await import(pathToFileURL(resolve(path)).href)).default;
  if (!film) throw new Error(`${path} must export the film as its default`);
  const stage = new Stage(film);
  const studies = study(stage);
  const facts = studies.map((s) => { const f = factsOf(stage, s); return { ...f, brief: brief(f) }; });
  return { stage, film: stage.film, studies, facts };
}

const json = (path, data, indent = 1) => writeFileSync(path, `${JSON.stringify(data, null, indent)}\n`);

function timeline(film, facts) {
  return { format: 'previs-timeline/1', name: film.name, fps: film.fps, width: film.width, height: film.height, frames: film.frames, seconds: film.seconds,
    shots: film.shots.map((s, i) => ({ index: s.index, id: s.id, name: s.name, start: s.start, end: s.end, frames: s.frames, start_seconds: s.startSeconds, seconds: s.seconds,
      lens_mm: facts[i].lens_mm[0], story_start: Number(s.story.toFixed(6)), speed: s.speed, note: facts[i].brief, main: facts[i].subjects.find((x) => x.main)?.name ?? null })),
    cuts: film.shots.slice(1).map((s) => s.start) };
}

function specText(film, facts) {
  const lines = [`# ${film.title}`, '', film.logline ? `${film.logline}\n` : '', `${film.shots.length} shots, ${film.seconds} s, ${film.width}x${film.height} at ${film.fps} fps. Every number below was measured from the scene.`, ''];
  for (const f of facts) {
    lines.push(`## Shot ${f.index}: ${f.name} (${f.start} to ${f.end} s)`, '', f.brief, '');
    for (const e of f.events) lines.push(`- ${e.at} s: ${e.does}`);
    for (const s of f.speech) lines.push(`- ${s.start} to ${s.end} s, ${film.cast[s.who]?.label ?? 'voice'} (${s.language}): "${s.line}"`);
    if (f.sound.length) lines.push(`- Sound: ${f.sound.join(', ')}`);
    lines.push('', '| Who | Size | Across the frame | Height of frame | Faces | Distance |', '|---|---|---|---|---|---|');
    for (const s of f.subjects) lines.push(`| ${film.cast[s.name].label} | ${s.size.join(' to ')} | ${s.x.join(' to ')} | ${s.height.join(' to ')} | ${s.facing.map((x) => `${Math.round(x)}°`).join(' to ')} | ${s.depth.map((x) => `${x.toFixed(1)} m`).join(' to ')} |`);
    lines.push('');
  }
  return lines.join('\n');
}

async function writeText({ stage, film, studies, facts }, out, { form, most }) {
  const { check, checkText } = await import('./lib/check.mjs');
  const { compile, keyPrompt, lint, pieces, sheetPrompt } = await import('./lib/prompt.mjs');
  const { planOf } = await import('./lib/plan.mjs');
  rmSync(join(out, 'prompts'), { recursive: true, force: true }); // none may stay from an older version of the film
  mkdirSync(join(out, 'prompts'), { recursive: true });
  json(join(out, 'timeline.json'), timeline(film, facts));
  const cast = Object.fromEntries(Object.entries(film.cast).map(([n, c]) => [n, { label: c.label, class: c.class, colour: c.colour, part: c.part }]));
  json(join(out, 'spec.json'), { format: 'previs-spec/1', film: film.name, ...(film.look.drawn ? { drawn: true } : {}), fps: film.fps, width: film.width, height: film.height, cast, shots: facts });
  writeFileSync(join(out, 'spec.md'), specText(film, facts));
  json(join(out, 'plan.json'), planOf(stage), 0);
  const report = check(stage, studies, facts);
  json(join(out, 'check.json'), report);
  writeFileSync(join(out, 'check.md'), checkText(report));
  const all = film.shots.map((s) => s.index);
  for (const { name, shots, ask } of clips(film, most, pieces)) {
    for (const kind of form ? [form] : ['draft', 'words']) {
      const { text, pictures } = compile(film, facts, { shots, form: kind });
      writeFileSync(join(out, 'prompts', `${name}.${kind}.txt`), text);
      json(join(out, 'prompts', `${name}.${kind}.json`), { shots, form: kind, seconds: ask, aspect: aspectOf(film), pictures, video: kind === 'draft' ? `pieces/${name}.mp4` : null });
    }
  }
  for (const i of all) { // the first key picture sets the light; the others are told to match it
    const { text, pictures } = keyPrompt(film, facts, i, { like: i === 1 ? null : 1 });
    writeFileSync(join(out, 'prompts', `key-${String(i).padStart(2, '0')}.txt`), text);
    json(join(out, 'prompts', `key-${String(i).padStart(2, '0')}.json`), { pictures });
  }
  for (const sheet of film.sheets ?? []) writeFileSync(join(out, 'prompts', `sheet-${sheet.id}.txt`), `${sheetPrompt(film, sheet)}\n`);
  return { report, lint: lint(film) };
}

// The clips to ask a video model for: one for each shot, or runs of shots up to `most` seconds long.
const clips = (film, most, pieces) => (most !== undefined
  ? pieces(film, { most }).map((p, i) => ({ ...p, name: `piece-${i + 1}` }))
  : film.shots.map((s) => ({ name: `shot-${String(s.index).padStart(2, '0')}`, shots: [s.index], seconds: s.seconds, ask: s.seconds + s.tail / film.fps })));

// The nearest of the picture shapes that video models offer.
const aspectOf = (film) => [[21, 9], [16, 9], [4, 3], [1, 1], [3, 4], [9, 16]].map(([w, h]) => ({ name: `${w}:${h}`, off: Math.abs(Math.log((film.width * h) / (film.height * w))) }))
  .sort((a, b) => a.off - b.off)[0].name;

function show({ report, lint: words }) {
  for (const shot of report.shots) for (const f of shot.found) if (f.level !== 'allowed') console.log(`${f.level.padEnd(5)} shot ${shot.index} ${shot.id}${f.at === null ? '' : ` at ${f.at} s`}: ${f.text} [${f.rule}]`);
  for (const w of words) console.log(`words ${w.where}: "${w.word}" ${w.why}`);
  console.log(`${report.fails} to fix, ${report.warnings} to look at, ${words.length} notes on wording. ${report.shots.length} shots, ${report.seconds_a_shot} s each on average`);
}

async function main() {
  const text = { type: 'string' };
  const flag = { type: 'boolean' };
  const { values, positionals } = parseArgs({ allowPositionals: true, allowNegative: true,
    options: { out: text, at: text, shots: text, pages: text, form: text, most: text, width: text, review: flag, passes: flag,
      credit: text, loop: flag, from: text, to: text, help: { ...flag, short: 'h' } } });
  const [command, path, ...rest] = positionals;
  if (values.help || !command) { console.log(HELP); return 0; }
  if (!TAKES[command]) throw new Error(`no command called "${command}"\n\n${HELP}`);
  const deaf = Object.keys(values).find((name) => !TAKES[command].includes(name));
  if (deaf || (rest.length && command !== 'move')) throw new Error(`${command} takes no ${deaf ? `--${deaf}` : `"${rest[0]}"`}${TAKES[command].length ? `, only ${TAKES[command].map((name) => `--${name}`).join(' ')}` : ''}`);
  if (values.form && !['draft', 'words'].includes(values.form)) throw new Error(`--form ${values.form}: it is draft or words`);
  if (command === 'move') return record([path, ...rest], values);
  const loaded = await load(path);
  const { film, facts } = loaded;
  const out = resolve(values.out ?? join(HOME, 'output', film.name));
  const most = number('most', values.most, undefined, 4);
  const wanted = shotList(values.shots, film);
  if (command === 'check') {
    const { check } = await import('./lib/check.mjs');
    const { lint } = await import('./lib/prompt.mjs');
    for (const f of facts) console.log(`${f.index} ${f.name}: ${f.brief}`);
    const report = check(loaded.stage, loaded.studies, facts);
    show({ report, lint: lint(film) });
    return report.fails ? 1 : 0;
  }
  if (command === 'plan' || command === 'render') {
    mkdirSync(out, { recursive: true });
    const written = await writeText(loaded, out, { form: values.form, most });
    show(written);
    if (command === 'render') {
      const { render } = await import('./lib/render.mjs');
      const about = { ...film, names: loaded.stage.things.map((t) => t.name) };
      const { seconds } = await render(path, about, { shots: facts }, out, { shots: wanted, pages: number('pages', values.pages, 2, 1), review: values.review, passes: values.passes, log: console.log });
      console.log(`drawn in ${seconds.toFixed(0)} s`);
    }
    console.log(out);
    return 0;
  }
  if (command === 'still') {
    const { stills } = await import('./lib/render.mjs');
    const at = values.at ? momentList(values.at, film) : film.shots.map((s) => [s.index, s.seconds / 2]);
    mkdirSync(out, { recursive: true });
    const { ffmpeg } = await import('./lib/video.mjs');
    const pictures = await stills(path, film, { shots: facts }, at, { width: number('width', values.width, 960, 16), review: values.review });
    for (const old of readdirSync(out)) if (/^still-\d+\.png$/.test(old)) rmSync(join(out, old)); // or they would get onto this sheet
    pictures.forEach((p, i) => writeFileSync(join(out, `still-${i + 1}.png`), p));
    const across = Math.ceil(Math.sqrt(pictures.length));
    await ffmpeg(['-framerate', '1', '-i', join(out, 'still-%d.png'), '-frames:v', '1', '-vf', `tile=${across}x${Math.ceil(pictures.length / across)}:padding=6:margin=6:color=0x15191d`, join(out, 'stills.png')]).done;
    console.log(join(out, 'stills.png'));
    return 0;
  }
  if (command === 'pieces') {
    const { pieces } = await import('./lib/prompt.mjs');
    const { outdated } = await import('./lib/drawn.mjs');
    const { shotFile, tailFile } = await import('./lib/render.mjs');
    const { join709 } = await import('./lib/video.mjs');
    const runs = clips(film, most, pieces).filter((c) => c.shots.some((i) => wanted.includes(i)))
      .map((c) => ({ ...c, files: [...c.shots.map((i) => shotFile(out, i)), ...(c.shots.length === 1 && film.shots[c.shots[0] - 1].tail ? [tailFile(out, c.shots[0])] : [])] }));
    const old = outdated(out, facts).filter((i) => runs.some((c) => c.shots.includes(i)));
    if (old.length) throw new Error(`shot ${old.join(', ')}: not drawn yet, or changed since it was drawn. Run render with --shots ${old.join(',')} first`);
    await writeText(loaded, out, { form: values.form, most }); // so that every clip has its request beside it
    for (const { name, shots, seconds, ask, files } of runs) {
      const file = join(out, 'pieces', `${name}.mp4`);
      await join709(files, file);
      console.log(`${file}: shot${shots.length > 1 ? 's' : ''} ${shots.join(', ')}, ${seconds} s, ask for ${ask} s`);
    }
    return 0;
  }
  if (command === 'keys') {
    const { stills } = await import('./lib/render.mjs');
    const { keyPrompt } = await import('./lib/prompt.mjs');
    const { outdated } = await import('./lib/drawn.mjs');
    mkdirSync(join(out, 'keys'), { recursive: true });
    await writeText(loaded, out, { form: values.form, most });
    const chosen = wanted.map((i) => facts[i - 1]);
    const drawn = await stills(path, film, { shots: facts }, chosen.map((f) => [f.index, f.key]), { width: film.width });
    chosen.forEach((f, i) => {
      const file = join(out, 'keys', `key-${String(f.index).padStart(2, '0')}.draft.png`);
      writeFileSync(file, drawn[i]);
      const { text, pictures } = keyPrompt(film, facts, f.index, { like: f.index === 1 ? null : 1 });
      console.log(`${file}\nshot ${f.index} at ${f.key} s. Attach: ${pictures.map((p) => (p.kind === 'draft' ? 'this frame' : p.kind === 'key' ? `the finished picture of shot ${p.shot}` : `sheet ${p.id}`)).join(', ')}\n\n${text}`);
    });
    const old = outdated(out, facts).filter((i) => wanted.includes(i));
    if (old.length) console.log(`The clip and the measurements of shot ${old.join(', ')} are missing or older than this: run render with --shots ${old.join(',')} before checking a picture or making a take.`);
    return 0;
  }
  if (command === 'sheets') {
    const { sheetPrompt } = await import('./lib/prompt.mjs');
    for (const sheet of film.sheets ?? []) console.log(`${sheet.id}\n${sheetPrompt(film, sheet)}\n`);
    return 0;
  }
  return 0;
}

// One file of moves out of one or more recordings, for perform() and follow().
async function record(files, { out, credit, loop, from, to }) {
  const { move } = await import('./lib/bvh.mjs');
  if (!out) throw new Error('move needs --out, the file to write, such as --out moves/run.js');
  const [begin, end] = [number('from', from, 0, 0), number('to', to, Infinity, 0)];
  const target = lstatSync(out, { bigint: true, throwIfNoEntry: false });
  if (target && !target.isFile()) throw new Error('move needs a regular output file');
  if (target) {
    // A directory rename alone does not check the existing file's write permissions.
    if ((target.mode & 0o222n) === 0n) throw new Error('the output file is read-only');
    accessSync(out, constants.W_OK);
  }
  const moves = files.map((file) => {
    if (!file || !existsSync(file)) throw new Error(`no such recording: ${file ?? '(none given)'}`);
    const source = statSync(file, { bigint: true });
    if (target && source.dev === target.dev && source.ino === target.ino) {
      throw new Error('move cannot overwrite a source recording');
    }
    try { return move(readFileSync(file, 'utf8'), { name: basename(file).replace(/\.bvh$/i, ''), credit, loop, from: begin, to: end }); } catch (error) { throw new Error(`${basename(file)}: ${error.message}`); }
  });
  mkdirSync(dirname(resolve(out)), { recursive: true });
  // Publish a complete module only after every recording converted successfully.
  const work = mkdtempSync(join(dirname(resolve(out)), '.previs-move-'));
  try {
    const temp = join(work, 'moves.js');
    writeFileSync(temp, `export default ${JSON.stringify(moves)};\n`,
      { flag: 'wx', mode: target ? Number(target.mode & 0o777n) : 0o666 });
    renameSync(temp, out);
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
  for (const m of moves) console.log(`${m.name}: ${m.seconds} s${m.loop ? `, a loop that covers ${m.heights} of the person's height` : ''}`);
  console.log(credit ? out : `${out}\nIt says nothing of whose recording this is: add --credit if you did not make it yourself.`);
  return 0;
}

// Where in the film file, or in a file that it loads, a mistake was met.
function placeIn(error, path) {
  if (error instanceof SyntaxError) { // Node keeps the line of these to itself, unless it is asked to check
    const { stderr } = spawnSync(process.execPath, ['--input-type=module', '--check', '-'], { input: readFileSync(path), encoding: 'utf8' });
    const line = /^\[stdin\]:(\d+)/.exec(stderr)?.[1];
    return line ? ` (${basename(path)}, line ${line})` : '';
  }
  for (const [, url, line] of (error.stack ?? '').matchAll(/(file:\/\/[^\s():]+):(\d+)/g)) {
    const from = relative(HOME, fileURLToPath(url));
    if (!/^(?:cli\.mjs|(?:kit|lib|node_modules)\/)/.test(from)) return ` (${basename(from)}, line ${line})`;
  }
  return '';
}

main().then((code) => { process.exitCode = code; }, (error) => { console.error(`previs: ${error.message}${placeIn(error, process.argv[3])}`); process.exitCode = 2; });
