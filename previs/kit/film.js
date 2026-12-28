// Checks a film description and works out when everything happens.

const SHOT_WORDS = /^[a-z0-9][a-z0-9-]*$/;
// The video model we know best makes clips of 4 to 30 whole seconds, but the longer one runs, the less
// closely it follows its draft, so 10 is the most it is given. A shot that does not fill its clip gets
// a tail, the moments after its cut, so that the draft and the take are equally long. The tail is cut
// away when the film is joined.
export const CLIP_LEAST = 4;
export const CLIP_MOST = 10;
export const clipSeconds = (seconds) => Math.max(CLIP_LEAST, Math.ceil(seconds - 1e-6));

const SHEETS = ['person', 'face', 'prop', 'vehicle', 'animal', 'place'];

// Fill in defaults, give every shot its frames and its stretch of story time. Mistakes an author
// can make are reported here, by name, before anything is drawn.
export function layout(film) {
  const wrong = (text) => { throw new Error(`film "${film.name ?? '?'}": ${text}`); };
  if (!SHOT_WORDS.test(film.name ?? '')) wrong('needs a name of small letters, digits and dashes');
  if (typeof film.build !== 'function') wrong('needs a build(kit) function');
  if (!film.shots?.length) wrong('needs at least one shot');
  const [width, height] = film.size ?? [1280, 720];
  const fps = film.fps ?? 24;
  if (width % 2 || height % 2) wrong(`its size ${width}x${height} must be even numbers`);
  if (![undefined, true, false].includes(film.look?.drawn)) wrong('look.drawn is true for a drawn film, or left out');
  const cast = {};
  for (const [name, entry] of Object.entries(film.cast ?? {})) {
    if (!/^#[0-9a-f]{6}$/i.test(entry.colour ?? '')) wrong(`${name} needs a colour like #c83030`);
    if (entry.part && !film.cast[entry.part]) wrong(`${name} is part of "${entry.part}", which is not in the cast`);
    if (film.places?.[name]) wrong(`"${name}" is a place and also in the cast: give one of them another name, or their sheets get mixed up`);
    cast[name] = { label: name, class: null, ...entry };
  }
  for (const sheet of film.sheets ?? []) {
    if (!SHOT_WORDS.test(sheet.id ?? '')) wrong(`a sheet needs an id of small letters, digits and dashes, not "${sheet.id}"`);
    if (!cast[sheet.of] && !film.places?.[sheet.of]) wrong(`sheet "${sheet.id}" is of "${sheet.of}", which is neither in the cast nor a place`);
    if (!SHEETS.includes(sheet.kind)) wrong(`sheet "${sheet.id}": its kind must be one of ${SHEETS.join(', ')}`);
  }
  let start = 0;
  let story = 0;
  const shots = film.shots.map((given, i) => {
    const id = given.id ?? `shot-${i + 1}`;
    const at = `shot ${i + 1} (${id})`;
    if (!SHOT_WORDS.test(id)) wrong(`${at}: an id has small letters, digits and dashes`);
    if (!(given.seconds > 0)) wrong(`${at} needs seconds`);
    const frames = given.seconds * fps;
    if (Math.abs(frames - Math.round(frames)) > 1e-6) wrong(`${at}: ${given.seconds} s is not a whole number of frames`);
    if (typeof given.camera !== 'function') wrong(`${at} needs a camera, such as cam.frame(...)`);
    if (film.places && given.place && !film.places[given.place] && !/\s/.test(given.place)) wrong(`${at}: there is no place called "${given.place}"`);
    for (const line of given.says ?? []) {
      if (!cast[line.who] && line.who !== 'voice') wrong(`${at}: "${line.who}" speaks but is not in the cast`);
      if (!(line.to > line.at) || line.to > given.seconds + 1e-6) wrong(`${at}: a line must end after it starts and inside the shot`);
    }
    for (const beat of given.action ?? []) {
      if (!beat.does || !Number.isFinite(beat.at)) wrong(`${at}: each action needs does, and at: the second it begins`);
      if (beat.at < 0 || beat.at > given.seconds) wrong(`${at}: "${beat.does}" is outside the shot`);
    }
    if (given.main && !cast[given.main]) wrong(`${at}: main "${given.main}" is not in the cast`);
    for (const name of given.unseen ?? []) if (!cast[name]) wrong(`${at}: unseen "${name}" is not in the cast`);
    if (given.key !== undefined && !(given.key >= 0 && given.key <= given.seconds)) wrong(`${at}: its key moment must be inside the shot`);
    const shot = { speed: 1, action: [], says: [], sound: [], ...given, id, index: i + 1, name: given.name ?? id,
      frames: Math.round(frames), tail: Math.round((clipSeconds(given.seconds) - given.seconds) * fps),
      start, end: start + Math.round(frames) - 1, startSeconds: start / fps,
      story: given.story ?? story, aspect: width / height, fps };
    start += shot.frames;
    story = shot.story + shot.seconds * shot.speed;
    return shot;
  });
  const ids = shots.map((s) => s.id);
  if (new Set(ids).size !== ids.length) wrong('two shots have the same id');
  return { title: film.name, seed: 1, look: {}, draft: {}, ...film, cast, shots, width, height, fps,
    aspect: width / height, frames: start, seconds: start / fps };
}
