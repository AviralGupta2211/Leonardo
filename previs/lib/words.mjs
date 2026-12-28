// Turns measured facts into plain English for a prompt. Sides, sizes, moves and times come from the
// facts; people, action, light and sound come from the film file.
import { cutPoint, facingWords, paceWords, side } from './facts.mjs';

export const sentence = (text) => {
  const t = String(text ?? '').trim();
  return t ? `${t[0].toUpperCase()}${t.slice(1)}${/[.!?"”]$/.test(t) ? '' : '.'}` : '';
};
export const andList = (items) => (items.length < 2 ? items.join('') : `${items.slice(0, -1).join(', ')} and ${items.at(-1)}`);
export const seconds = (x) => String(Number(x.toFixed(1)));
const NUMBERS = ['no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'eleven', 'twelve'];
export const count = (n) => NUMBERS[n] ?? String(n);

// A share of the picture in words. Image models follow "a sixth of the height" and not "17 %".
const SHARES = [[0.95, 'nearly all'], [3 / 4, 'three quarters'], [2 / 3, 'two thirds'], [1 / 2, 'half'], [2 / 5, 'two fifths'], [1 / 3, 'a third'], [1 / 4, 'a quarter'], [1 / 5, 'a fifth'],
  [1 / 6, 'a sixth'], [1 / 7, 'a seventh'], [1 / 8, 'an eighth'], [1 / 10, 'a tenth'], [1 / 12, 'a twelfth'], [1 / 15, 'a fifteenth'], [1 / 20, 'a twentieth']];
export const shareWords = (x) => SHARES.reduce((best, one) => (Math.abs(Math.log(one[0] / x)) < Math.abs(Math.log(best[0] / x)) ? one : best))[1];

// The everyday name of a colour, so a prompt can say which shape is whom.
export function colourName(hex) {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const top = Math.max(r, g, b);
  const low = Math.min(r, g, b);
  const depth = top - low;
  const light = (top + low) / 2;
  if (depth < 0.09) return light < 0.18 ? 'black' : light > 0.86 ? 'white' : light < 0.4 ? 'dark grey' : light > 0.65 ? 'light grey' : 'grey';
  const hue = (60 * (top === r ? (g - b) / depth : top === g ? 2 + (b - r) / depth : 4 + (r - g) / depth) + 360) % 360;
  const full = depth / (1 - Math.abs(2 * light - 1) + 1e-9);
  if (hue >= 14 && hue < 48 && light < 0.42 && full < 0.8) return light < 0.22 ? 'dark brown' : 'brown';
  const name = [[14, 'red'], [42, 'orange'], [68, 'yellow'], [160, 'green'], [195, 'teal'], [255, 'blue'], [290, 'purple'], [340, 'pink'], [361, 'red']].find(([end]) => hue < end)[1];
  return light < 0.34 ? `dark ${name}` : light > 0.78 ? `pale ${name}` : name;
}

// Classes of the COCO data set with a face that looks somewhere.
const LIVING = new Set(['person', 'bird', 'cat', 'dog', 'horse', 'sheep', 'cow', 'elephant', 'bear', 'zebra', 'giraffe']);

// What a thing looks like in the draft: "the yellow figure".
export const standIn = (entry) => entry.reads ?? `the ${colourName(entry.colour)} ${['person', 'figure'].includes(entry.class) ? 'figure' : 'shape'}`;

// "the carriages" are, "the signalman" is. A label that only looks plural can say `many: false`.
export const be = (entry) => (entry.many ?? /[^su]s$/.test(entry.label) ? 'are' : 'is');

export function viewWords(hfov) {
  if (hfov > 65) return 'a wide view with strong perspective';
  if (hfov >= 40) return 'a natural view';
  return hfov >= 25 ? 'a slightly long lens' : 'a long lens that flattens the background';
}

function heightWords(height, main, cast) {
  const tall = main && cast[main].class === 'person' ? cast[main].height ?? 1.7 : null;
  if (tall && Math.abs(height - 0.935 * tall) < 0.18) return 'at eye level';
  if (height < 0.35) return 'just above the ground';
  if (height < 0.7) return 'at knee height';
  if (height < 1.15) return 'at hip height';
  if (height < 1.8) return 'at the height of a standing person';
  return height < 6 ? 'above head height' : 'high in the air';
}
const pitchWords = (p) => (p > 45 ? 'looking steeply up' : p > 8 ? 'looking up' : p < -50 ? 'looking straight down' : p < -8 ? 'looking down' : 'looking straight ahead');

const MOVES = { 'push in': 'pushes in', 'pull out': 'pulls back', 'truck left': 'slides to the left', 'truck right': 'slides to the right',
  'pan left': 'pans left', 'pan right': 'pans right', 'whip pan left': 'whips to the left', 'whip pan right': 'whips to the right',
  'tilt up': 'tilts up', 'tilt down': 'tilts down', 'crane up': 'cranes up', 'crane down': 'cranes down', 'pedestal up': 'rises straight up',
  'pedestal down': 'sinks straight down', 'zoom in': 'zooms in', 'zoom out': 'zooms out', 'dolly zoom': 'does a dolly zoom',
  'orbit to the left': 'circles to the left', 'orbit to the right': 'circles to the right', 'short arc to the left': 'arcs a little to the left',
  'short arc to the right': 'arcs a little to the right', 'roll clockwise': 'rolls clockwise', 'roll counterclockwise': 'rolls counterclockwise' };

export function moveWords(facts, cast) {
  const { moves, steadiness } = facts.camera;
  const main = facts.subjects.find((s) => s.main);
  const label = main ? cast[main.name].label : 'the subject';
  const hand = steadiness === 'locked' ? '' : steadiness === 'subtle handheld' ? ', with the slight sway of a steady hand' : steadiness === 'violent shake' ? ', shaking hard' : ', handheld, with the bounce of footsteps';
  if (!moves.length) return `The camera holds still${hand}.`;
  const said = moves.map((m) => {
    if (m.name === 'track alongside') return `tracks alongside ${label} ${paceWords(m.pace)}`;
    if (m.name === 'lead, moving backward') return `moves backward ahead of ${label} ${paceWords(m.pace)}`;
    if (m.name === 'follow from behind') return `follows behind ${label} ${paceWords(m.pace)}`;
    return [MOVES[m.name] ?? m.name, m.amplitude && `with ${m.amplitude} amplitude`, m.speed && `at ${m.speed} speed`].filter(Boolean).join(' ');
  });
  const grown = main && main.size[0] !== main.size[1] && !moves[0].pace ? ` until it is ${/^[aeiou]/.test(main.size[1]) ? 'an' : 'a'} ${main.size[1]}${cutPoint(main.size[1]) ? `, ${cutPoint(main.size[1])}` : ''}` : '';
  return `The camera ${said.join(' and ')}${grown}${hand}.`;
}

// Light from something outside the picture. Its name stays out of the sentence, because a video
// model draws what it reads; the side comes from the scene, so light and story agree.
export function unseenWords(facts, cast) {
  const main = facts.subjects.find((s) => s.main);
  return facts.unseen.filter((u) => cast[u.name].glow).map((u) => {
    const nearer = u.away[1] < 0.9 * u.away[0] ? ', and grows stronger' : u.away[1] > 1.1 * u.away[0] ? ', and fades' : '';
    const onto = main ? `, onto ${cast[main.name].label}` : '';
    return sentence(`${cast[u.name].glow} shines ${u.behind ? `from behind the camera on the ${u.side}${onto}` : `in from beyond the ${u.side} edge of the picture${onto}`}${nearer}; what makes it stays out of the picture`);
  }).join(' ');
}

// Which way somebody looks. A smooth head hardly shows it, and a model that has to guess turns the
// face to whatever is brightest in the picture.
const GAZES = [[25, () => 'faces the camera and looks just past it'], [65, (to) => `looks towards the ${to} edge of the picture, three-quarters to the camera`],
  [115, (to) => `looks towards the ${to} edge of the picture, in profile`], [155, (to) => `looks away from the camera, towards the ${to}`], [181, () => 'is seen from behind']];
export const gaze = (facing) => {
  const f = ((((facing + 180) % 360) + 360) % 360) - 180;
  return GAZES.find(([most]) => Math.abs(f) < most)[1](f > 0 ? 'right' : 'left');
};
export const living = (entry) => LIVING.has(entry.class);
export const alive = (entry) => living(entry) && !entry.still;

const far = (depth) => (depth < 3 ? 'close to the camera' : depth < 12 ? '' : depth < 45 ? 'in the middle distance' : 'far away');
const place = (x) => ({ left: 'on the left of the frame', centre: 'in the centre of the frame', right: 'on the right of the frame' })[side(x)];

// Who is where: "The signalman is on the left of the frame, in profile, facing frame right."
export function placeWords(facts, cast, { most = 4 } = {}) {
  return facts.subjects.filter((s) => s.main || s.seen > 0.25).slice(0, most).map((s) => {
    const { label } = cast[s.name];
    const parts = [];
    if (s.enters !== null) parts.push(`comes into view at ${seconds(s.enters)} s ${place(s.x[0])}`);
    else parts.push(`${be(cast[s.name])} ${place(s.x[0])}`);
    parts.push(far(s.depth[0]), cast[s.name].class && !cast[s.name].still ? facingWords(s.facing[0]) : '');
    if (Math.abs(s.travel) > 0.12 && s.leaves === null) parts.push(`moves ${side(s.x[0]) === side(s.x[1]) ? `towards frame ${s.travel > 0 ? 'right' : 'left'}` : `to ${{ left: 'the left', centre: 'the centre', right: 'the right' }[side(s.x[1])]} of the frame`}`);
    if (s.leaves !== null) parts.push(`leaves the picture at ${seconds(s.leaves)} s`);
    return sentence(`${label} ${parts.filter(Boolean).join(', ')}`);
  }).join(' ');
}

export function shotWords(facts, cast) {
  const main = facts.subjects.find((s) => s.main);
  const size = main ? main.size[0] : 'wide shot';
  const cut = cutPoint(size);
  const [wide] = facts.hfov;
  const angle = pitchWords(facts.camera.pitch[0]);
  const lens = Math.abs(facts.lens_mm[1] - facts.lens_mm[0]) < 1 ? `${Math.round(facts.lens_mm[0])} mm` : `${Math.round(facts.lens_mm[0])} to ${Math.round(facts.lens_mm[1])} mm`;
  return [sentence(`${/^[aeiou]/.test(size) ? 'an' : 'a'} ${size}${main ? ` of ${cast[main.name].label}` : ''}${cut && cast[main.name].class === 'person' ? `, ${cut}` : ''}`),
    sentence(`${viewWords(wide)}, ${lens} on full frame, ${Math.round(wide)} degrees wide`),
    sentence(`the camera is ${heightWords(facts.camera.height[0], main?.name, cast)}, ${angle}`), moveWords(facts, cast), placeWords(facts, cast)].filter(Boolean).join(' ');
}

// Words an author should leave to the compiler or leave out. Meta says naming a mannequin or a
// render brings one; the others have no visible meaning or can contradict the scene.
const TRAPS = [
  [/\b(blender|render(?:ed|ing)?|mannequins?|placeholders?|cgi|3d|previs|animatic)\b/i, 'names the draft; describe the real thing instead'],
  [/\b(camera|close-?up|wide shot|medium shot|dolly|crane shot|zooms?|pans?|tilts?|handheld|tracking shot|lens|\d+ ?mm)\b/i, 'describes the camera; the compiler adds that from the scene'],
  [/\b(?:frame|screen|on the|to the|from the)[ -](left|right)\b/i, 'names a side; the compiler adds sides from the scene'],
  [/\b(?:at|after|for) \d+(?:\.\d+)? ?(?:s|sec|seconds?)\b/i, 'names a time; use `at` on the action'],
  [/\b(cinematic|epic|stunning|breathtaking|beautiful|masterpiece|award-winning|8k|4k|hyper-?realistic)\b/i, 'is praise, not a picture; say what can be seen'],
];
const MUSIC = [/\b(music|songs?|soundtrack|melody|theme tune)\b/i, 'is refused by every request ("no music"); lay it under the film when it is joined'];
// Every field that something here reads, with those that layout() adds.
const FIELDS = Object.fromEntries(Object.entries({
  film: 'name title logline size fps seed look places cast sheets sound draft build act shots width height aspect frames seconds',
  shot: 'id name seconds main place act camera action says sound key ends unseen light story speed allow index frames tail start end startSeconds aspect fps once',
  look: 'medium light palette texture drawn', draft: 'sky key strength fog shadow', place: 'is shapes', sheet: 'id of kind is also light shots',
  'member of the cast': 'label is class colour one count reads part glow height still many', line: 'who line language at to manner', action: 'at does sound contact',
}).map(([kind, names]) => [kind, names.split(' ')]));

export function lint(film) {
  const found = [];
  const read = (where, text, traps = TRAPS) => { for (const [pattern, why] of traps) { const hit = pattern.exec(text ?? ''); if (hit) found.push({ where, word: hit[0], why }); } };
  const fields = (where, kind, given) => {
    for (const name of Object.keys(given ?? {})) if (!FIELDS[kind].includes(name)) found.push({ where, word: name, why: `is no field of a ${kind}, so nothing but your own act() can use it` });
  };
  fields('film', 'film', film);
  fields('look', 'look', film.look);
  fields('draft', 'draft', film.draft);
  for (const [name, entry] of Object.entries(film.look)) read(`look.${name}`, entry);
  for (const [name, entry] of Object.entries(film.places ?? {})) {
    if (typeof entry === 'string') { read(`places.${name}`, entry); continue; }
    fields(`places.${name}`, 'place', entry);
    for (const text of [entry.is, ...(typeof entry.shapes === 'object' ? Object.values(entry.shapes) : [entry.shapes])]) read(`places.${name}`, text);
  }
  for (const sheet of film.sheets ?? []) {
    fields(`sheet ${sheet.id}`, 'sheet', sheet);
    for (const text of [sheet.is, sheet.also, sheet.light]) read(`sheet ${sheet.id}`, text);
  }
  read('sound', film.sound?.bed, [MUSIC]);
  const looks = {};
  for (const [name, entry] of Object.entries(film.cast)) {
    fields(`cast.${name}`, 'member of the cast', entry);
    for (const text of [entry.is, entry.glow]) read(`cast.${name}`, text);
    const seen = standIn(entry);
    if (looks[seen]) found.push({ where: `cast.${name}`, word: seen, why: `also describes ${looks[seen]}; give one of them another colour, or say how it \`reads\`` });
    looks[seen] = name;
  }
  film.shots.forEach((shot, i) => {
    const at = `shot ${i + 1}`;
    fields(at, 'shot', shot);
    for (const beat of shot.action ?? []) { fields(`${at} action`, 'action', beat); read(`${at} action`, beat.does); read(`${at} sound`, beat.sound, [MUSIC]); }
    for (const line of shot.says ?? []) { fields(`${at} says`, 'line', line); read(`${at} says`, line.manner); }
    for (const text of shot.sound ?? []) read(`${at} sound`, text, [MUSIC]);
    read(`${at} light`, shot.light);
    read(`${at} ends`, shot.ends);
  });
  return found;
}
