#!/usr/bin/env node
// previs: draft a film in 3D, check it, draw it and compile it for a video model.
import { existsSync, mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { registerHooks } from 'node:module';
import { basename, dirname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';

const HOME = dirname(fileURLToPath(import.meta.url));
const HELP = `usage: node previs/cli.mjs <command> <film.js> [options]

  check     work through every frame without drawing and list the faults (seconds)
  plan      write timeline, spec, plan and prompts, without drawing
  still     draw single frames into one sheet
            --at 1:0.5,2:1 (shot:seconds)  --width 960  --review adds the measuring lines
  render    draw everything: clean and review films, passes, measurements, board  --no-review
  pieces    make the clip of each shot that a video model gets, at least 4 s long
            --most 10 puts shots together into clips of up to 10 s instead
  sheets    print the prompts for the reference sheets
  keys      draw the draft frame of each shot that an image model makes real, and its prompt

  --shots 2,4-6 only these shots, for render, pieces and keys
  --out DIR     where to write (default previs/output/<film>)
  --pages N     browser pages drawing at once (default 2)
  --form draft|words   which prompts to write (default both)`;

// A film can live anywhere: "previs" and "three" always mean this toolkit's copies.
registerHooks({
  resolve(name, context, next) {
    if (name === 'previs') return next(pathToFileURL(join(HOME, 'kit/index.js')).href, context);
    if (name === 'three' || name.startsWith('three/')) return next(name, { ...context, parentURL: pathToFileURL(join(HOME, 'package.json')).href });
    return next(name, context);
  },
});

const shotList = (text) => text?.split(',').flatMap((part) => {
  const [a, b = a] = part.split('-').map(Number);
  return Array.from({ length: b - a + 1 }, (_, i) => a + i);
});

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
  json(join(out, 'spec.json'), { format: 'previs-spec/1', film: film.name, fps: film.fps, width: film.width, height: film.height, cast, shots: facts });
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
const clips = (film, most, pieces) => (most
  ? pieces(film, { most }).map((p, i) => ({ ...p, name: `piece-${i + 1}` }))
  : film.shots.map((s) => ({ name: `shot-${String(s.index).padStart(2, '0')}`, shots: [s.index], seconds: s.seconds, ask: s.seconds + s.tail / film.fps })));

// The nearest of the picture shapes that video models offer.
const aspectOf = (film) => [[21, 9], [16, 9], [4, 3], [1, 1], [3, 4], [9, 16]].map(([w, h]) => ({ name: `${w}:${h}`, off: Math.abs(Math.log((film.width * h) / (film.height * w))) }))
  .sort((a, b) => a.off - b.off)[0].name;

function show({ report, lint: words }) {
  for (const shot of report.shots) for (const f of shot.found) if (f.level !== 'allowed') console.log(`${f.level.padEnd(5)} shot ${shot.index} ${shot.id}${f.at === null ? '' : ` at ${f.at} s`}: ${f.text} [${f.rule}]`);
  for (const w of words) console.log(`words ${w.where}: "${w.word}" ${w.why}`);
  console.log(`${report.fails} to fix, ${report.warnings} to look at, ${words.length} notes on wording`);
}

async function main() {
  const { values, positionals } = parseArgs({ allowPositionals: true, allowNegative: true, options: { out: { type: 'string' }, at: { type: 'string' }, shots: { type: 'string' }, pages: { type: 'string', default: '2' },
    form: { type: 'string' }, most: { type: 'string' }, review: { type: 'boolean' }, passes: { type: 'boolean', default: true }, width: { type: 'string', default: '960' }, help: { type: 'boolean', short: 'h' } } });
  const [command, path] = positionals;
  if (values.help || !command) { console.log(HELP); return 0; }
  const loaded = await load(path);
  const { film, facts } = loaded;
  const out = resolve(values.out ?? join(HOME, 'output', film.name));
  const most = Number(values.most);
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
      const { seconds } = await render(path, about, { shots: facts }, out, { shots: shotList(values.shots), pages: Number(values.pages), review: values.review ?? true, passes: values.passes, log: console.log });
      console.log(`drawn in ${seconds.toFixed(0)} s`);
    }
    console.log(out);
    return 0;
  }
  if (command === 'still') {
    const { stills } = await import('./lib/render.mjs');
    const at = values.at ? values.at.split(',').map((x) => x.split(':').map(Number)) : film.shots.map((s) => [s.index, s.seconds / 2]);
    mkdirSync(out, { recursive: true });
    const { ffmpeg } = await import('./lib/video.mjs');
    const pictures = await stills(path, film, { shots: facts }, at, { width: Number(values.width), review: values.review });
    pictures.forEach((p, i) => writeFileSync(join(out, `still-${i + 1}.png`), p));
    const across = Math.ceil(Math.sqrt(pictures.length));
    await ffmpeg(['-framerate', '1', '-i', join(out, 'still-%d.png'), '-frames:v', '1', '-vf', `tile=${across}x${Math.ceil(pictures.length / across)}:padding=6:margin=6:color=0x15191d`, join(out, 'stills.png')]).done;
    console.log(join(out, 'stills.png'));
    return 0;
  }
  if (command === 'pieces') {
    const { pieces } = await import('./lib/prompt.mjs');
    const { shotFile, tailFile } = await import('./lib/render.mjs');
    const { join709 } = await import('./lib/video.mjs');
    const wanted = shotList(values.shots);
    const runs = clips(film, most, pieces).filter((c) => !wanted || c.shots.some((i) => wanted.includes(i)))
      .map((c) => ({ ...c, files: [...c.shots.map((i) => shotFile(out, i)), ...(c.shots.length === 1 && film.shots[c.shots[0] - 1].tail ? [tailFile(out, c.shots[0])] : [])] }));
    const missing = runs.flatMap((c) => c.files).filter((file) => !existsSync(file));
    if (missing.length) throw new Error(`${missing.length > 1 ? 'these files are' : 'this file is'} not drawn yet, so run "render" first: ${missing.map((file) => basename(file)).join(', ')}`);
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
    mkdirSync(join(out, 'keys'), { recursive: true });
    const wanted = facts.filter((f) => !values.shots || shotList(values.shots).includes(f.index));
    const drawn = await stills(path, film, { shots: facts }, wanted.map((f) => [f.index, f.key]), { width: film.width });
    wanted.forEach((f, i) => {
      const file = join(out, 'keys', `key-${String(f.index).padStart(2, '0')}.draft.png`);
      writeFileSync(file, drawn[i]);
      const { text, pictures } = keyPrompt(film, facts, f.index, { like: f.index === 1 ? null : 1 });
      console.log(`${file}\nshot ${f.index} at ${f.key} s. Attach: ${pictures.map((p) => (p.kind === 'draft' ? 'this frame' : p.kind === 'key' ? `the finished picture of shot ${p.shot}` : `sheet ${p.id}`)).join(', ')}\n\n${text}`);
    });
    return 0;
  }
  if (command === 'sheets') {
    const { sheetPrompt } = await import('./lib/prompt.mjs');
    for (const sheet of film.sheets ?? []) console.log(`${sheet.id}\n${sheetPrompt(film, sheet)}\n`);
    return 0;
  }
  throw new Error(`no command called "${command}"\n\n${HELP}`);
}

main().then((code) => { process.exitCode = code; }, (error) => { console.error(`previs: ${error.message}`); process.exitCode = 2; });
