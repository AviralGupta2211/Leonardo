// Compiles a run of shots into the text a video model gets, in one of two forms:
//
//   draft   the clean draft goes along as a video reference and carries camera, places and timing.
//           The words say who each shape is and describe what shapes cannot show.
//   words   no draft is sent. The words carry everything, with exact times.
//
// Both come from the same facts (research/01-muse-video-2.md and 02-video-models-and-control.md).
import { andList, count, lint, seconds, sentence, shotWords, standIn } from './words.mjs';

// How each model spells its references.
export const TAGS = {
  muse: { image: (n) => `@Image${n}`, video: (n) => `@Video${n}`, audio: (n) => `@Audio${n}` },
  plain: { image: (n) => `Image ${n}`, video: (n) => `Video ${n}`, audio: (n) => `Audio ${n}` },
};

// Put shots into pieces a model can make in one go. A piece ends on a cut, lasts whole seconds and
// stays under `most`, because models follow a draft closely for about ten seconds and then drift.
export function pieces(film, { most = 10, least = 4 } = {}) {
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
    return { shots: shots.map((s) => s.index), start: shots[0].start, frames: shots.reduce((sum, s) => sum + s.frames, 0), seconds: wanted,
      ask: Math.max(least, Math.ceil(wanted - 1e-6)) }; // whole seconds to ask the model for; trim the rest
  });
}

// The sheets a run of shots needs, in the order they are attached.
export function sheetsFor(film, facts, shots) {
  const seen = new Set(shots.flatMap((i) => facts[i - 1].subjects.map((s) => s.name)));
  const places = new Set(shots.map((i) => film.shots[i - 1].place).filter(Boolean));
  return (film.sheets ?? []).filter((sheet) => (sheet.shots ? sheet.shots.some((i) => shots.includes(i)) : seen.has(sheet.of) || places.has(sheet.of)));
}

const speechWords = (film, line, timed) => {
  const who = line.who === 'voice' ? 'An unseen voice' : sentence(film.cast[line.who].label).slice(0, -1);
  const how = [line.manner, line.language && line.language !== 'English' ? `in ${line.language}` : ''].filter(Boolean).join(' ');
  return `${who} says${how ? ` ${how}` : ''}${timed ? ` at ${seconds(line.start)} to ${seconds(line.end)} s` : ''}: "${line.line}"`;
};

const soundWords = (film, shots, facts) => {
  const all = [film.sound?.bed, ...shots.flatMap((i) => facts[i - 1].sound)].filter(Boolean);
  const heard = [...new Set(all)];
  const talk = shots.some((i) => facts[i - 1].speech.length);
  return `Sound: ${heard.length ? `${heard.join(', ')}.` : 'only what the action makes.'} No music, no narration${talk ? ', no other voices' : ', no speech'}, no subtitles.`;
};

function castWords(film, facts, shots, sheets, tags) {
  const seen = [...new Set(shots.flatMap((i) => facts[i - 1].subjects.map((s) => s.name)))];
  return seen.map((name) => {
    const entry = film.cast[name];
    const pictures = sheets.map((sheet, i) => (sheet.of === name ? tags.image(i + 1) : null)).filter(Boolean);
    return { name, entry, pictures };
  });
}

export function compile(film, facts, { shots, form = 'draft', tags = TAGS.muse, style = [] }) {
  const sheets = sheetsFor(film, facts, shots);
  const people = castWords(film, facts, shots, sheets, tags);
  const chosen = shots.map((i) => facts[i - 1]);
  const places = [...new Set(shots.map((i) => film.shots[i - 1].place).filter(Boolean))];
  const placeText = places.map((p) => {
    const pictures = sheets.map((sheet, i) => (sheet.of === p ? tags.image(i + 1) : null)).filter(Boolean);
    return sentence(`${pictures.length ? `the whole scene happens in the place shown in ${andList(pictures)}: ` : ''}${film.places?.[p] ?? p}`);
  });
  const look = [film.look.medium ?? 'Photorealistic live-action footage', film.look.light, film.look.palette, film.look.texture, ...style].map(sentence).filter(Boolean).join(' ');
  const only = people.filter((p) => p.entry.count !== false).map((p) => p.entry.one ?? `one ${p.entry.label.replace(/^(the|a|an) /, '')}`);
  const exactly = only.length ? `In the whole scene there is exactly ${andList(only)}.` : '';
  const start = chosen[0].start;
  const lines = [];
  if (form === 'draft') {
    const key = people.map(({ entry, pictures }) => `${standIn(entry)} is ${entry.label}${pictures.length ? ` from ${andList(pictures)}` : ''}${entry.is ? `, ${entry.is}` : ''}`);
    lines.push(`${tags.video(1)} sets the camera, the framing, every position and movement, and the moment of each cut. Follow it exactly. It shows simple stand-in shapes: ${key.join('; ')}. The grey shapes are the place.`);
    lines.push(placeText.join(' '), look);
    chosen.forEach((f, i) => {
      const action = f.events.map((e) => sentence(e.does)).join(' ');
      lines.push([chosen.length > 1 ? `Shot ${i + 1}.` : '', action, sentence(f.light), ...f.speech.map((s) => speechWords(film, s, false))].filter(Boolean).join(' '));
    });
  } else {
    const cuts = chosen.slice(1).map((f) => seconds(f.start - start));
    const total = seconds(chosen.at(-1).end - start);
    lines.push(chosen.length > 1 ? `${count(chosen.length)[0].toUpperCase()}${count(chosen.length).slice(1)} shots in ${total} seconds, with hard cuts at ${andList(cuts)} s and nowhere else.` : `One continuous shot of ${total} seconds with no cuts.`);
    lines.push(people.map(({ entry, pictures }) => sentence(`${entry.label} is ${pictures.length ? `the one in ${andList(pictures)}${entry.is ? `: ${entry.is}` : ''}` : entry.is ?? entry.label}`)).join(' '));
    lines.push(placeText.join(' '), look);
    chosen.forEach((f, i) => {
      const beats = f.events.map((e, k) => {
        const until = f.events[k + 1]?.at ?? f.seconds;
        return `${seconds(e.at)} to ${seconds(until)} s: ${sentence(e.does)}`;
      }).join(' ');
      lines.push([`Shot ${i + 1}, ${seconds(f.start - start)} to ${seconds(f.end - start)} s (times below count from this cut).`, shotWords(f, film.cast), beats,
        f.ends ? `Ends on: ${sentence(f.ends)}` : '', sentence(f.light), ...f.speech.map((s) => speechWords(film, s, true))].filter(Boolean).join(' '));
    });
  }
  lines.push(exactly, soundWords(film, shots, facts));
  return { text: `${lines.filter(Boolean).join('\n\n')}\n`, sheets: sheets.map((s) => ({ id: s.id, file: s.file ?? null })) };
}

// Text for an image model that makes a reference sheet (research/04-reference-sheets.md).
const SKIN = 'Matte natural skin with pores, fine hairs and uneven tone. Real fabric weave and wear.';
const STUDIO = 'Plain light grey studio wall, soft even light from all sides, no strong shadows, neutral white balance, no text, no labels.';
export function sheetPrompt(film, sheet) {
  const entry = film.cast[sheet.of];
  const what = sheet.is ?? entry?.is ?? film.places?.[sheet.of] ?? sheet.of;
  const by = {
    person: `Casting photographs of one and the same person on one sheet, two rows. Top row, four head-and-shoulders views at the same distance with the eyes level with the lens: front, three-quarter, side profile, back of the head. Bottom row, three full-length standing views from head to boots, arms relaxed, hands empty: front, side, back. The person: ${what}. The same face, hair, clothes and proportions in every view. ${SKIN} ${STUDIO}`,
    face: `One front portrait of one invented adult: ${what}. Head and shoulders, whole head and hair in the picture, eyes level with the lens, mouth closed, calm. ${SKIN} ${STUDIO}`,
    prop: `Product photographs of one object on one sheet: front, side, back and top at the same scale, and one close view of its most detailed part. The object: ${what}. Real materials with wear, dust and small scratches. ${STUDIO}`,
    vehicle: `Reference photographs of one vehicle on one sheet: three-quarter front, side, straight front and three-quarter rear, all at the same scale. The vehicle: ${what}. Real metal, paint, rust, oil and dust. Overcast daylight, plain light grey ground and background, no people, no text.`,
    animal: `Reference photographs of one animal on one sheet: side view, front view, three-quarter rear view, and a close view of the head, at the same scale. The animal: ${what}. Real fur or hide, dry and uneven. ${STUDIO}`,
    // A place is photographed empty, so its light leaves out lamps and vehicles that belong to the story.
    place: `Photograph of an empty place with no people, no animals and no vehicles: ${what}. ${sheet.light ? sentence(sheet.light) : `${sentence(film.look.light)} ${sentence(film.look.palette)}`} Level horizon, everything in focus, real wear and weather.`,
  };
  if (!by[sheet.kind]) throw new Error(`sheet "${sheet.id}": kind must be one of ${Object.keys(by).join(', ')}`);
  return `${by[sheet.kind]}${sheet.also ? ` ${sentence(sheet.also)}` : ''}`;
}

export { lint };
