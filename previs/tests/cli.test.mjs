// The commands as somebody types them: what they refuse, and that nothing old is ever used.
import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { after, before, test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { gunzipSync } from 'node:zlib';
import { openFilm } from '../lib/browser.mjs';

const CLI = fileURLToPath(new URL('../cli.mjs', import.meta.url));
const TINY = fileURLToPath(new URL('tiny.film.js', import.meta.url));
const run = (...args) => { const { status, stdout, stderr } = spawnSync(process.execPath, [CLI, ...args], { encoding: 'utf8' }); return { status, said: stdout + stderr }; };
// One code for each picture of a video.
const pictures = (file) => execFileSync('ffmpeg', ['-v', 'error', '-i', file, '-f', 'framemd5', '-'], { encoding: 'utf8' }).split('\n').filter((l) => /^\d/.test(l)).map((l) => l.split(',').at(-1).trim());

let folder;
let trouble = false;
before(async () => {
  folder = mkdtempSync(join(tmpdir(), 'previs-cli-'));
  writeFileSync(join(folder, 'small.js'), readFileSync(new URL('small.js', import.meta.url), 'utf8').replace('../kit/index.js', 'previs'));
  try { await (await openFilm(TINY)).close(); } catch (error) {
    if (process.env.PREVIS_REQUIRE_BROWSER) throw error; // a test that did not run is no pass
    trouble = error.message;
  }
});
after(() => rmSync(folder, { recursive: true }));

// The tiny film with other lengths and another turn of the second camera. It keeps its file name, as
// a film does that somebody goes on writing.
function write({ first = 1, turn = 25, extra = '' } = {}) {
  const file = join(folder, 'film.js');
  writeFileSync(file, `import { cam } from 'previs';\nimport { small } from './small.js';\n${extra}
export default small({ size: [420, 180], shots: ([walk, stop]) => [{ ...walk, seconds: ${first}, action: [] },
  { ...stop, seconds: 0.5, says: [], action: [], camera: cam.frame('maya', { size: 'medium close-up', lens: 50, looks: 'right', turn: ${turn} }) }] });\n`);
  return file;
}

test('what a command cannot do is refused by name', () => {
  const wrong = [
    [['render', TINY, '--width', '400'], /render takes no --width, only --out/],
    [['check', TINY, '--shots', '1'], /check takes no --shots/],
    [['plan', TINY, 'more'], /plan takes no "more"/],
    [['render', TINY, '--shots', '3'], /the film has shots 1 to 2/],
    [['keys', TINY, '--shots', '2-1'], /written like 2,4-6/],
    [['still', TINY, '--at', '1:9'], /shot 1 lasts 1 s/],
    [['plan', TINY, '--most', '1'], /--most 1: give a number, 4 or more/],
    [['paint', TINY], /no command called "paint"/],
    [['check', 'nowhere.js'], /no such film: nowhere.js/],
  ];
  for (const [args, message] of wrong) {
    const { status, said } = run(...args);
    assert.match(said, message);
    assert.equal(status, 2);
  }
});

test('a mistake in a film file is reported with its line', () => {
  assert.match(run('check', write({ extra: 'const a = [1, 2;' })).said, /\(film.js, line 3\)/);
  assert.match(run('check', write({ extra: 'const a = {}; a.b.c;' })).said, /reading 'c'\) \(film.js, line 3\)/);
});

test('both films to copy have no fault, and the upright one asks for an upright clip', () => {
  for (const [name, aspect] of [['template', '21:9'], ['vertical', '9:16']]) {
    const film = fileURLToPath(new URL(`../films/${name}/film.js`, import.meta.url));
    const out = join(folder, name);
    const { status, said } = run('plan', film, '--out', out);
    assert.equal(status, 0, said);
    assert.match(said, /0 to fix, 0 to look at, 0 notes on wording/);
    assert.equal(JSON.parse(readFileSync(join(out, 'prompts/shot-01.draft.json'))).aspect, aspect);
    assert.equal(JSON.parse(readFileSync(join(out, 'spec.json'))).drawn, name === 'vertical' ? true : undefined);
  }
});

test('a film in any folder can play the recorded movement of the toolkit', async (t) => {
  const file = join(folder, 'walker.js');
  writeFileSync(file, `import { path } from 'previs';\nimport walks from 'previs/moves/walk.js';\nimport { small } from './small.js';
const way = path([[-3, 0], [3, 0]]);
export default small({ size: [420, 180], build(k) { small().build({ ...k, person: (name) => k.person(name, { captured: true }) }); },
  shots: ([walk]) => [{ ...walk, seconds: 1, act(t, w) { w.maya.follow(way, 1.2 + 1.1 * t, walks); w.crate.at([2.6, 0, -1.5], 20); } }] });\n`);
  const { status, said } = run('check', file);
  assert.equal(status, 0, said);
  if (trouble) return t.skip(trouble);
  const opened = await openFilm(file);
  try { assert.ok(await opened.pages[0].call('code', 0)); } finally { await opened.close(); }
});

test('after a change nothing old is joined, sent or measured', async (t) => {
  if (trouble) return t.skip(trouble);
  const out = join(folder, 'out');
  const whole = join(out, 'clean.mp4');
  const clip = (i) => pictures(join(out, `shots/shot-0${i}.mp4`));
  const ids = () => gunzipSync(readFileSync(join(out, 'passes/id.u8.gz'))).length;
  const { width, height } = { width: 84, height: 36 };
  assert.equal(run('render', write(), '--out', out).status, 0);
  assert.deepEqual(pictures(whole), [...clip(1), ...clip(2)]);
  const [one, two] = [clip(1), clip(2)];
  const request = () => readFileSync(join(out, 'prompts/key-02.txt'), 'utf8');
  const asked = request();

  const film = write({ turn: 80 }); // the second shot changes, and only its new version may be used
  const refused = run('pieces', film, '--out', out);
  assert.equal(refused.status, 2);
  assert.match(refused.said, /shot 2: not drawn yet, or changed since it was drawn\. Run render with --shots 2/);
  assert.match(run('keys', film, '--out', out, '--shots', '2').said, /measurements of shot 2 are missing or older/);
  assert.notEqual(request(), asked, 'the saved request belongs to the frame that was drawn');
  assert.equal(run('render', film, '--out', out, '--shots', '2').status, 0);
  assert.deepEqual(clip(1), one);
  assert.notDeepEqual(clip(2), two);
  assert.deepEqual(pictures(whole), [...clip(1), ...clip(2)]);
  assert.equal(pictures(join(out, 'review.mp4')).length, 36);
  assert.equal(ids(), 36 * width * height);
  assert.equal(run('pieces', film, '--out', out).status, 0);
  assert.equal(pictures(join(out, 'pieces/shot-02.mp4')).length, 96);

  // Now the first shot has another length, and its old pictures must not stand for it.
  const longer = write({ turn: 80, first: 1.5 });
  assert.match(run('render', longer, '--out', out, '--shots', '2').said, /wait for shot 1: missing, or changed since it was drawn/);
  for (const name of ['clean.mp4', 'review.mp4', 'passes/passes.json']) assert.ok(!existsSync(join(out, name)), name);
  assert.equal(run('render', longer, '--out', out, '--shots', '1', '--no-review').status, 0);
  assert.equal(pictures(whole).length, 48);
  assert.ok(!existsSync(join(out, 'review.mp4')), 'shot 1 has no review picture of its new length');
});

test('a sheet of stills shows only what was asked for', async (t) => {
  if (trouble) return t.skip(trouble);
  const out = join(folder, 'stills');
  const film = write();
  const sheet = (...args) => { assert.equal(run('still', film, '--out', out, '--width', '210', ...args).status, 0); return pictures(join(out, 'stills.png')); };
  const fresh = sheet('--at', '1:0.5,2:0.25');
  sheet('--at', '1:0,1:0.25,1:0.5,1:0.75,2:0');
  assert.deepEqual(sheet('--at', '1:0.5,2:0.25'), fresh);
});
