// Compiles a run of shots into the text a video model gets, in one of two forms:
//
//   draft   the clean draft goes along as a video reference and carries camera, places and timing.
//           The words say who each shape is and describe what shapes cannot show.
//   words   no draft is sent. The words carry everything, with exact times.
//
// Both come from the same facts (research/01-muse-video-2.md and 02-video-models-and-control.md).
// Each shot can also have a key picture: a draft frame that an image model has made real. It locks
// the look, so the light and the materials do not depend on words.
import { CLIP_MOST, clipSeconds } from '../kit/film.js';
import { alive, andList, be, count, gaze, lint, living, seconds, sentence, shareWords, shotWords, standIn, unseenWords } from './words.mjs';

// How each model spells its references.
export const TAGS = {
  muse: { image: (n) => `@Image${n}`, video: (n) => `@Video${n}`, audio: (n) => `@Audio${n}` },
  plain: { image: (n) => `Image ${n}`, video: (n) => `Video ${n}`, audio: (n) => `Audio ${n}` },
};

// Put shots together into pieces of up to `most` seconds. One clip for each shot is the better way:
// it costs the same and its length is exact, while the cuts inside a piece came up to a second early.
export function pieces(film, { most = CLIP_MOST } = {}) {
  const out = [];
  let run = [];
  const long = () => run.reduce((sum, s) => sum + s.seconds, 0);
  for (const shot of film.shots) {
    if (run.length && long() + shot.seconds > most + 1e-6) { out.push(run); run = []; }
    run.push(shot);
  }
  out.push(run);
  return out.map((shots) => {
    const wanted = shots.reduce((sum, s) => sum + s.seconds, 0);
    return { shots: shots.map((s) => s.index), seconds: wanted, ask: clipSeconds(wanted) }; // trim what comes after
  });
}

// A place is a sentence, or { is, shapes } where `shapes` says what its grey shapes stand for: one
// text, or one for each piece of scenery by its name, of which only those in the picture are said.
// Whatever a prompt names, a model draws.
const placeOf = (film, name, facts = []) => {
  const p = film.places?.[name] ?? name;
  if (typeof p === 'string') return { is: p };
  if (typeof (p.shapes ?? '') === 'string') return p;
  const seen = new Set(facts.flatMap((f) => f.scenery));
  return { ...p, shapes: Object.entries(p.shapes).filter(([set]) => seen.has(set)).map(([, says]) => says).join('; ') };
};
const castOf = (facts, shots) => [...new Set(shots.flatMap((i) => facts[i - 1].subjects.map((s) => s.name)))];
const placesOf = (film, shots) => [...new Set(shots.map((i) => film.shots[i - 1].place).filter(Boolean))];

// The pictures a run of shots needs, in the order they are attached: key pictures first, then a
// sheet for everyone in it, then a sheet for each place that no key picture shows.
export function picturesFor(film, facts, shots, keys) {
  const seen = new Set(castOf(facts, shots));
  const bare = new Set(placesOf(film, shots.filter((i) => !keys.includes(i))));
  return [...shots.filter((i) => keys.includes(i)).map((i) => ({ kind: 'key', shot: i, at: facts[i - 1].key })),
    ...(film.sheets ?? []).filter((s) => (s.shots ? s.shots.some((i) => shots.includes(i)) : seen.has(s.of) || bare.has(s.of))).map((s) => ({ kind: 'sheet', id: s.id, of: s.of }))];
}

const speechWords = (film, line, timed) => {
  const who = line.who === 'voice' ? 'An unseen voice' : sentence(film.cast[line.who].label).slice(0, -1);
  return `${who} ${['says', line.language && line.language !== 'English' && `in ${line.language}`].filter(Boolean).join(' ')}${line.manner ? `, ${line.manner}` : ''}${timed ? `, at ${seconds(line.start)} to ${seconds(line.end)} s` : ''}: "${line.line}"`;
};

const soundWords = (film, shots, facts) => {
  const all = [film.sound?.bed, ...shots.flatMap((i) => [...facts[i - 1].sound, ...facts[i - 1].events.map((e) => e.sound)])].filter(Boolean);
  const heard = [...new Set(all)];
  const talk = shots.some((i) => facts[i - 1].speech.length);
  return `Sound: ${heard.length ? `${heard.join(', ')}.` : 'only what the action makes.'} No music, no narration${talk ? ', no other voices' : ', no speech'}, no subtitles.`;
};

const exactly = (film, names) => {
  const only = names.map((n) => film.cast[n]).filter((c) => c.count !== false).map((c) => c.one ?? `one ${c.label.replace(/^(the|a|an) /, '')}`);
  return only.length ? `In the whole scene there is exactly ${andList(only)}.` : '';
};
const lookWords = (film, light = film.look.light) => [light, film.look.palette, film.look.texture].map(sentence).filter(Boolean).join(' ');
// A film is live action unless its look says `drawn: true`. Then nothing here may ask for a photograph,
// because words that pull against the look are followed too.
const drawn = (film) => film.look.drawn === true;
const medium = (film) => sentence(film.look.medium ?? (drawn(film) ? 'Hand-drawn animation in flat colour with clean even outlines' : 'Photorealistic live-action footage'));
const partOf = (facts) => (facts.key < 0.34 * facts.seconds ? 'the start' : facts.key > 0.66 * facts.seconds ? 'the end' : 'the middle');

const EYES = 'the dark band on the head of a figure marks the eyes';

// Which way everyone looks who is large enough for it to be seen: at the start and at the end, or once
// if they hardly turn. That once is said as the realistic picture shows it, or the two would disagree.
const gazesOf = (film, f) => f.subjects.filter((s) => alive(film.cast[s.name]) && Math.max(...s.height) >= 0.08).map(({ name, facing: [a, b], at_key: there }) => {
  const turned = ((((b - a) % 360) + 540) % 360) - 180;
  const { label } = film.cast[name];
  return sentence(Math.abs(turned) > 40 ? `at the start ${label} ${gaze(a)}, and at the end ${gaze(b)}` : `${label} ${gaze(there?.facing ?? a + turned / 2)}`);
}).join(' ');

// What to take from the clip. A model told to follow it exactly also copies a stiff figure, stride by
// stride. Told that the figure only stands in for a body, it gave the same shot breath and weight and kept
// to the camera as well (README.md). Recorded movement is real, and that is said too.
function followWords(film, chosen, clip, names) {
  const many = chosen.length > 1;
  const once = many ? '' : ', in one continuous take with no cuts';
  const bodies = names.filter((name) => living(film.cast[name]));
  if (!bodies.length) return `${clip} sets the camera, the framing${many ? ', every position and movement, and the moment of each cut' : ' and every position and movement'}. Follow it exactly${once}.`;
  const real = bodies.filter((name) => chosen.some((f) => f.subjects.some((s) => s.name === name && s.recorded)));
  const stiff = bodies.filter((name) => !real.includes(name));
  const who = (some) => andList(some.map((name) => standIn(film.cast[name])));
  return [`${clip} is a rough draft of ${many ? 'these shots' : 'this shot'}${once}. Take from it the camera, the framing${many ? ', the moment of each cut' : ''} and where everything is at every moment.`,
    real.length && `The movement of ${who(real)} was recorded from ${real.length > 1 ? 'real people' : 'a real person'}: copy every step, the swing of the arms, the lean of the body and its rise and fall.`,
    stiff.length && `Do not copy how ${who(stiff)} ${stiff.length > 1 ? 'move' : 'moves'}: ${stiff.length > 1 ? 'they are stiff stand-ins for living bodies, which breathe, shift their weight and are' : 'it is a stiff stand-in for a living body, which breathes, shifts its weight and is'} never quite still.`,
  ].filter(Boolean).join(' ');
}

// A clip of a camera that stands still shows a video model nothing about the camera, so it is said.
const STILL = 'the camera stands on a tripod: it does not move, tilt or zoom at any time';
const isStill = (f) => !f.camera.moves.length && f.camera.steadiness === 'locked';

export function compile(film, facts, { shots, form = 'draft', tags = TAGS.muse, keys = shots }) {
  const pictures = picturesFor(film, facts, shots, keys);
  const tagsOf = (test) => pictures.map((p, i) => (test(p) ? tags.image(i + 1) : null)).filter(Boolean);
  const names = castOf(facts, shots);
  const chosen = shots.map((i) => facts[i - 1]);
  const shown = (name) => tagsOf((p) => p.kind === 'sheet' && p.of === name);
  const many = chosen.length > 1;
  const number = (f) => `shot ${chosen.indexOf(f) + 1}`;

  // Which finished frame belongs to which shot, and where each shot without one happens.
  const keyed = chosen.filter((f) => keys.includes(f.index));
  const finished = keyed.map((f) => `${tagsOf((p) => p.kind === 'key' && p.shot === f.index)[0]} is a finished frame from ${partOf(f)} of ${many ? number(f) : 'the shot'}`);
  const keyText = keyed.length ? `${sentence(andList(finished))} ${keyed.length > 1 ? 'They show' : 'It shows'} how the finished film looks: take the place, the light, the colours and the materials from ${keyed.length > 1 ? 'them' : 'it'}.` : '';
  const where = placesOf(film, shots).map((name) => {
    const here = chosen.filter((f) => f.place === name);
    const from = shown(name);
    const subject = here.length === chosen.length ? 'the whole scene happens' : `${andList(here.map(number))} ${here.length > 1 ? 'happen' : 'happens'}`;
    const { is, shapes } = placeOf(film, name, here);
    return [sentence(`${subject} ${from.length ? `in the place shown in ${andList(from)}` : 'here'}: ${is}`), form === 'draft' ? sentence(shapes ? `there, ${shapes}` : 'the grey shapes are the place') : ''].filter(Boolean).join(' ');
  }).join(' ');
  const opening = keyed.length === chosen.length ? '' : lookWords(film);

  const lines = [];
  if (form === 'draft') {
    const key = names.map((name) => {
      const entry = film.cast[name];
      const from = shown(name);
      return `${standIn(entry)} ${be(entry)} ${entry.label}${from.length ? ` from ${andList(from)}` : ''}${entry.is ? `, ${entry.is}` : ''}`;
    });
    lines.push(medium(film));
    lines.push([followWords(film, chosen, tags.video(1), names), !many && isStill(chosen[0]) ? sentence(STILL) : '',
      `Its plain shapes stand for ${drawn(film) ? 'the drawn things of the film' : 'real things'}: ${key.join('; ')}.`, names.some((name) => film.cast[name].class === 'person') ? sentence(EYES) : ''].filter(Boolean).join(' '));
    lines.push(keyText, where, opening);
    chosen.forEach((f, i) => {
      const action = f.events.map((e) => sentence(e.does)).join(' ');
      lines.push([many ? `Shot ${i + 1}.` : '', many && isStill(f) ? sentence(STILL) : '', action, gazesOf(film, f), unseenWords(f, film.cast), sentence(f.light), ...f.speech.map((s) => speechWords(film, s, false))].filter(Boolean).join(' '));
    });
  } else {
    const start = chosen[0].start;
    const cuts = chosen.slice(1).map((f) => seconds(f.start - start));
    const total = seconds(chosen.at(-1).end - start);
    lines.push(medium(film));
    lines.push(many ? `${sentence(count(chosen.length)).slice(0, -1)} shots in ${total} seconds, with ${cuts.length > 1 ? 'hard cuts' : 'one hard cut'} at ${andList(cuts)} s and nowhere else.` : `One continuous shot of ${total} seconds with no cuts.`);
    lines.push(names.map((name) => {
      const entry = film.cast[name];
      const from = shown(name);
      if (!from.length && !entry.is) return ''; // nothing is known beyond the name, which the action uses anyway
      return sentence(`${entry.label} ${be(entry)} ${from.length ? `from ${andList(from)}${entry.is ? `: ${entry.is}` : ''}` : entry.is}`);
    }).filter(Boolean).join(' '));
    lines.push(keyText, where, opening);
    chosen.forEach((f, i) => {
      const beats = f.events.map((e, k) => {
        const until = f.events[k + 1]?.at ?? f.seconds;
        return `${seconds(e.at)} to ${seconds(until)} s: ${sentence(e.does)}`;
      }).join(' ');
      lines.push([`Shot ${i + 1}, ${seconds(f.start - start)} to ${seconds(f.end - start)} s (times below count from this cut).`, shotWords(f, film.cast), beats,
        f.ends ? `Ends on: ${sentence(f.ends)}` : '', unseenWords(f, film.cast), sentence(f.light), ...f.speech.map((s) => speechWords(film, s, true))].filter(Boolean).join(' '));
    });
  }
  lines.push(exactly(film, names), soundWords(film, shots, facts));
  return { text: `${lines.filter(Boolean).join('\n\n')}\n`, pictures };
}

// Text for an image model that turns one draft frame into a real picture with the same framing.
// Attach, in this order: the draft frame, a sheet for everyone in it, a sheet of the place unless
// `like`, the first finished picture, was taken there, and that picture. It fixes the light, except
// for a shot that has a light of its own.
export function keyPrompt(film, facts, index, { tags = TAGS.plain, like = null } = {}) {
  const f = facts[index - 1];
  const names = f.subjects.filter((s) => (s.enters ?? 0) <= f.key && (s.leaves ?? f.seconds + 1) > f.key).map((s) => s.name);
  const elsewhere = like === null || facts[like - 1].place !== f.place;
  const sheets = (film.sheets ?? []).filter((s) => names.includes(s.of) || (elsewhere && s.of === f.place));
  const pictures = [{ kind: 'draft', shot: index, at: f.key }, ...sheets.map((s) => ({ kind: 'sheet', id: s.id, of: s.of })), ...(like === null ? [] : [{ kind: 'key', shot: like, at: facts[like - 1].key }])];
  const tagsOf = (test) => pictures.map((p, i) => (test(p) ? tags.image(i + 1) : null)).filter(Boolean);
  const draft = tags.image(1);
  const what = names.map((name) => {
    const entry = film.cast[name];
    const from = tagsOf((p) => p.of === name);
    return `${standIn(entry)} ${be(entry)} ${entry.label}${from.length ? ` from ${andList(from)}` : ''}${entry.is ? `, ${entry.is}` : ''}`;
  });
  const sizes = f.subjects.filter((s) => names.includes(s.name) && s.at_key).map(({ name, at_key: { tall, head } }) => (head
    ? `the head of ${film.cast[name].label} is ${shareWords(head)} of the height of the picture`
    : `${film.cast[name].label} ${be(film.cast[name])} ${shareWords(tall)} of the height of the picture${film.cast[name].class === 'person' ? ' from head to feet' : ''}`));
  const looking = f.subjects.filter((s) => names.includes(s.name) && s.at_key && alive(film.cast[s.name])).map((s) => sentence(`${film.cast[s.name].label} ${gaze(s.at_key.facing)}`));
  const place = f.place ? placeOf(film, f.place, [f]) : null;
  if (place?.shapes) what.push(place.shapes);
  const moment = f.events.filter((e) => e.at <= f.key + 1e-6).at(-1) ?? f.events[0];
  const from = tagsOf((p) => p.of === f.place);
  const [light, other] = [f, facts[(like ?? index) - 1]].map((x) => x.light ?? film.look.light);
  const lines = [
    `${drawn(film) ? 'Draw a finished frame of an animated film' : 'Make a real photograph, a frame from a live-action film'}, with exactly the framing, camera height, camera angle and lens of ${draft}, and with everything in the same position, at the same size and in the same pose as in ${draft}.`,
    `What the plain shapes in ${draft} are: ${what.join('; ')}.`,
    sizes.length ? sentence(`everything has to be exactly as large as in ${draft}, not larger: ${andList(sizes)}`) : '',
    looking.length ? `${looking.join(' ')} ${sentence(`in ${draft} ${EYES}`)}` : '',
    place ? `${sentence(`the place${from.length ? ` is the one in ${andList(from)}` : ''}: ${place.is}`)}${from.length ? ` Take only its materials and its weather from there. What stands where is only in ${draft}.` : ''}` : '',
    moment ? `The moment: ${sentence(moment.does)} ${unseenWords(f, film.cast)}`.trim() : '',
    like === null ? `${medium(film)} ${lookWords(film, light)}`
      : `${light === other ? 'The light, the colours and the darkness of the whole picture' : 'The colours and the materials'} come from ${tags.image(pictures.length)}, which is another frame of the same film.${light === other ? '' : ` The light is different here. ${sentence(light)}`} ${medium(film)}`,
    `${exactly(film, names)} No text.`,
  ];
  return { text: `${lines.filter(Boolean).join('\n\n')}\n`, pictures };
}

// Text for an image model that makes a reference sheet (research/04-reference-sheets.md).
const SKIN = 'Matte natural skin with pores, fine hairs and uneven tone. Real fabric weave and wear.';
const STUDIO = 'Plain light grey studio wall, soft even light from all sides, no strong shadows, neutral white balance, no text, no labels.';
// The same sheets for a drawn film: a model sheet, as animators use, and not a casting photograph.
const LINE = 'Drawn exactly as in the finished film: the same outlines, the same few flat colours, every area plain.';
const PAPER = 'Plain light grey background, even light, no shadows on it, no text, no labels.';
function drawnSheet(film, sheet, what) {
  const paper = sheet.light ? `Plain light grey background, no text, no labels. ${sentence(sheet.light)}` : PAPER;
  const by = {
    person: `Model sheet of one and the same drawn character on one sheet, two rows. Top row, four head-and-shoulders views at the same size: front, three-quarter, side profile, back of the head. Bottom row, three full-length standing views from head to feet, arms relaxed, hands empty: front, side, back. The character: ${what}. The same face, hair, clothes and proportions in every view. ${LINE} ${paper}`,
    face: `One drawn front portrait of one invented adult: ${what}. Head and shoulders, whole head and hair in the picture, eyes level, mouth closed, calm. ${LINE} ${paper}`,
    prop: `Model sheet of one drawn object on one sheet: front, side, back and top at the same scale, and one close view of its most detailed part. The object: ${what}. ${LINE} ${paper}`,
    vehicle: `Model sheet of one drawn vehicle on one sheet: three-quarter front, side, straight front and three-quarter rear, all at the same scale. The vehicle: ${what}. ${LINE} ${paper} No people.`,
    animal: `Model sheet of one drawn animal on one sheet: side view, front view, three-quarter rear view, and a close view of the head, at the same scale. The animal: ${what}. ${LINE} ${paper}`,
    place: `Background painting for an animated film, of an empty place with no people, no animals and no vehicles, and with no signs and no writing anywhere: ${what}. ${sheet.light ? sentence(sheet.light) : `${sentence(film.look.light)} ${sentence(film.look.palette)}`} Level horizon. ${LINE}`,
  };
  return by[sheet.kind];
}
export function sheetPrompt(film, sheet) {
  const studio = sheet.light ? `Plain light grey studio wall, no text, no labels. ${sentence(sheet.light)}` : STUDIO;
  const entry = film.cast[sheet.of];
  const what = sheet.is ?? entry?.is ?? placeOf(film, sheet.of).is;
  const also = sheet.also ? ` ${sentence(sheet.also)}` : '';
  if (drawn(film)) return `${medium(film)} ${drawnSheet(film, sheet, what)}${also}`;
  const by = {
    person: `Casting photographs of one and the same person on one sheet, two rows. Top row, four head-and-shoulders views at the same distance with the eyes level with the lens: front, three-quarter, side profile, back of the head. Bottom row, three full-length standing views from head to boots, arms relaxed, hands empty: front, side, back. The person: ${what}. The same face, hair, clothes and proportions in every view. ${SKIN} ${studio}`,
    face: `One front portrait of one invented adult: ${what}. Head and shoulders, whole head and hair in the picture, eyes level with the lens, mouth closed, calm. ${SKIN} ${studio}`,
    prop: `Product photographs of one object on one sheet: front, side, back and top at the same scale, and one close view of its most detailed part. The object: ${what}. Real materials with wear, dust and small scratches. ${studio}`,
    vehicle: `Reference photographs of one vehicle on one sheet: three-quarter front, side, straight front and three-quarter rear, all at the same scale. The vehicle: ${what}. Real metal, paint, rust, oil and dust. ${sheet.light ? `${sentence(sheet.light)} Plain` : 'Overcast daylight, plain'} light grey ground and background, no people, no text.`,
    animal: `Reference photographs of one animal on one sheet: side view, front view, three-quarter rear view, and a close view of the head, at the same scale. The animal: ${what}. Real fur or hide, dry and uneven. ${studio}`,
    // A place is photographed empty, so its light leaves out lamps and vehicles that belong to the story.
    place: `Photograph of an empty place with no people, no animals and no vehicles, and with no signs and no writing anywhere: ${what}. ${sheet.light ? sentence(sheet.light) : `${sentence(film.look.light)} ${sentence(film.look.palette)}`} Level horizon, everything in focus, real wear and weather.`,
  };
  return `${by[sheet.kind]}${also}`;
}

export { lint };
