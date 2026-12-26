// Camera rigs. A rig is a function (t, world, shot) that returns where the camera is:
//
//   { pos: Vector3, look: Vector3, lens: millimetres on a 36 mm wide sensor, roll: degrees }
//
// `t` is seconds since the start of the shot. Rigs combine: handheld(between(a, b)) and so on.
// Angles are degrees. Positive roll tips the horizon clockwise on screen.
import { Vector3 } from 'three';
import { clamp, deg, easing, keyed, lerp, only, rad } from './ease.js';
import { fractal } from './random.js';

export const GAUGE = 36;

export const vec = (p) => (Array.isArray(p) ? new Vector3(...p) : p.clone());
const value = (x, ...args) => (typeof x === 'function' ? x(...args) : x);

// A held frame needs the world at the start of the shot. Carry that requirement through
// composed rigs, but keep the actual position in the shot's own cache. Stages can share rigs.
function withStart(needed, rig) {
  if (needed) rig.needsStart = true;
  return rig;
}

// The used part of the sensor in millimetres. The long side is always 36 mm.
export const sensor = (aspect) =>
  (aspect >= 1 ? { w: GAUGE, h: GAUGE / aspect } : { w: GAUGE * aspect, h: GAUGE });
export const viewAngle = (millimetres, lens) => deg(2 * Math.atan(millimetres / (2 * lens)));

// Shot sizes as head height over frame height, and how far down the picture the eyes sit. A thing
// without a head is framed around its middle, as large as a person of its height would be.
export const SIZES = {
  'extreme close-up': { head: 1.35, eyes: 0.42 },
  'close-up': { head: 0.66, eyes: 0.36 },
  'medium close-up': { head: 0.43, eyes: 0.31 },
  medium: { head: 0.29, eyes: 0.27 },
  'medium wide': { head: 0.185, eyes: 0.24 },
  full: { head: 0.105, eyes: 0.2 },
  wide: { head: 0.052, eyes: 0.42 },
  'extreme wide': { head: 0.022, eyes: 0.5 },
};

// The look point that puts `target` at (x, y) of the frame, seen from `pos` without roll.
export function aimed(pos, target, x, y, lens, aspect) {
  const { w, h } = sensor(aspect);
  const to = target.clone().sub(pos);
  const far = to.length();
  to.divideScalar(far);
  const c = new Vector3((2 * x - 1) * (w / 2 / lens), (1 - 2 * y) * (h / 2 / lens), 1).normalize();
  const across = Math.hypot(c.z, c.y);
  const tilt = Math.asin(clamp(to.y / across, -1, 1)) - Math.atan2(c.y, c.z);
  const ahead = c.z * Math.cos(tilt) - c.y * Math.sin(tilt);
  const turn = Math.atan2(to.x, to.z) + Math.atan2(c.x, ahead);
  const look = new Vector3(Math.sin(turn) * Math.cos(tilt), Math.sin(tilt),
    Math.cos(turn) * Math.cos(tilt));
  return look.multiplyScalar(far).add(pos);
}

// What a rig is asked to look at: the name of a thing, a point, or a function giving either.
function subjectOf(subject, t, w) {
  const found = typeof subject === 'function' ? subject(t, w) : subject;
  if (typeof found !== 'string') return found;
  if (!w[found]) throw new Error(`the camera looks for "${found}", which the world does not have`);
  return w[found];
}
const pointOf = (subject, t, w) => {
  const found = subjectOf(subject, t, w);
  return found.focus ? found.focus() : vec(found);
};

// A place and what it looks at. Both are needed, and a mistake is best found where it was made.
function viewpoint(what, given, names) {
  only(what, given, [...names, 'pos', 'look', 'lens', 'roll']);
  for (const name of ['pos', 'look']) if (!given[name]) throw new Error(`${what} needs ${name}: [x, y, z]`);
}

// A camera that does not move.
export function still(options) {
  viewpoint('cam.still', options, []);
  const { pos, look, lens = 35, roll = 0 } = options;
  return () => ({ pos: vec(pos), look: vec(look), lens, roll });
}

// A camera through keys [{ at: seconds, pos, look, lens, roll }, ...]. With more than two keys the
// path bends smoothly through the middle ones.
export function through(keys, options = {}) {
  only('cam.through', options, ['ease']);
  if (keys.length < 2) throw new Error('cam.through needs two keys or more');
  for (const key of keys) viewpoint('a key of cam.through', key, ['at']);
  const { ease } = options;
  const at = keys.map((k) => k.at);
  const curve = (pick) => (u, i) => {
    const p = (j) => vec(keys[clamp(j, 0, keys.length - 1)][pick]);
    const [a, b, c, d] = [p(i - 1), p(i), p(i + 1), p(i + 2)];
    const span = at[i + 1] - at[i];
    const into = i > 0 ? c.clone().sub(a).multiplyScalar(span / (at[i + 1] - at[i - 1])) : null;
    const out = i + 2 < keys.length ? d.clone().sub(b).multiplyScalar(span / (at[i + 2] - at[i])) : null;
    const m0 = into ?? c.clone().sub(b);
    const m1 = out ?? c.clone().sub(b);
    const u2 = u * u;
    const u3 = u2 * u;
    return b.multiplyScalar(2 * u3 - 3 * u2 + 1).addScaledVector(m0, u3 - 2 * u2 + u)
      .addScaledVector(c, -2 * u3 + 3 * u2).addScaledVector(m1, u3 - u2);
  };
  const pos = curve('pos');
  const look = curve('look');
  return (t) => {
    const whole = easing(ease ?? 'smooth')((t - at[0]) / (at[at.length - 1] - at[0]));
    const time = lerp(at[0], at[at.length - 1], whole);
    let i = 0;
    while (i < keys.length - 2 && time > at[i + 1]) i += 1;
    const u = clamp((time - at[i]) / (at[i + 1] - at[i]));
    const mix = (name, fallback) =>
      lerp(keys[i][name] ?? fallback, keys[i + 1][name] ?? fallback, u);
    return { pos: pos(u, i), look: look(u, i), lens: mix('lens', 35), roll: mix('roll', 0) };
  };
}

// Go from one rig to another over the shot, or between `from` and `to` seconds.
export function between(a, b, options = {}) {
  only('cam.between', options, ['ease', 'from', 'to']);
  const { ease = 'smooth', from = 0, to } = options;
  return withStart(a.needsStart || b.needsStart, (t, w, s) => {
    const p = a(t, w, s);
    const q = b(t, w, s);
    const u = easing(ease)((t - from) / ((to ?? s.seconds) - from));
    const pd = p.look.clone().sub(p.pos);
    const qd = q.look.clone().sub(q.pos);
    const reach = lerp(pd.length(), qd.length(), u);
    const aim = pd.normalize().lerp(qd.normalize(), u).normalize().multiplyScalar(reach);
    const pos = p.pos.lerp(q.pos, u);
    return { pos, look: aim.add(pos), lens: p.lens * (q.lens / p.lens) ** u,
      roll: lerp(p.roll, q.roll, u) };
  });
}

// Compose a shot the way a director asks for it. The rig works out where the camera must stand.
//
//   frame('maya', { size: 'medium close-up', lens: 50, looks: 'right', turn: 35 })
//
//   size    a name from SIZES, or { share: 0.6 } for the whole subject's height over the frame's
//   looks   'left' or 'right': which way the subject's body faces on screen
//   turn    degrees between their front and the camera: 0 straight on, 90 profile, 180 from behind
//   x, y    where the eyes (or the middle of a thing) sit in the frame; x leaves room to look into
//   height  camera height in metres above the ground they stand on, or `rise`: degrees above their eyes
//   hold    true keeps the camera where it stood at the start of the shot
export function frame(subject, options = {}) {
  only('cam.frame', options, ['size', 'lens', 'looks', 'turn', 'x', 'y', 'height', 'rise', 'hold', 'roll']);
  const { size = 'medium', lens = 50, looks = 'right', turn = 30, roll = 0 } = options;
  if (typeof size === 'string' && !SIZES[size]) throw new Error(`no shot size called "${size}": there are ${Object.keys(SIZES).join(', ')}`);
  if (!['left', 'right'].includes(looks)) throw new Error(`cam.frame: looks is 'left' or 'right', not "${looks}"`);
  const place = (t, w, s) => {
    const who = subjectOf(subject, t, w);
    if (!who.focus) throw new Error('cam.frame frames a person, an animal or a thing by its name');
    const mm = value(lens, t);
    const preset = typeof size === 'string' ? SIZES[size] : null;
    const target = preset || size.share === undefined || !who.middle ? who.focus() : who.middle();
    const measure = preset ? who.headHeight * mm / preset.head : who.tall * mm / size.share;
    const far = measure / sensor(s.aspect).h;
    const facing = rad(who.body() + (looks === 'left' ? 1 : -1) * value(turn, t));
    const rise = options.height === undefined ? rad(options.rise ?? 0)
      : Math.asin(clamp((who.ground().y + value(options.height, t) - target.y) / far, -0.99, 0.99));
    const pos = new Vector3(Math.sin(facing) * Math.cos(rise), Math.sin(rise),
      Math.cos(facing) * Math.cos(rise)).multiplyScalar(far).add(target);
    const roomy = Math.abs(Math.sin(rad(value(turn, t)))) * 0.13;
    const x = options.x ?? 0.5 + (looks === 'left' ? 1 : -1) * roomy;
    const y = options.y ?? (preset && who.skull ? preset.eyes : 0.5);
    return { pos, target, x, y, mm };
  };
  return withStart(options.hold, (t, w, s) => {
    const p = options.hold ? s.once(`frame/${options.hold}`, () => place(0, w, s)) : place(t, w, s);
    return { pos: p.pos.clone(), roll, lens: p.mm,
      look: aimed(p.pos, p.target, p.x, p.y, p.mm, s.aspect) };
  });
}

// Keep a rig's position but turn it so the subject stays at (x, y) of the frame.
export function aim(rig, subject, options = {}) {
  only('cam.aim', options, ['x', 'y']);
  const { x = 0.5, y = 0.45 } = options;
  return withStart(rig.needsStart, (t, w, s) => {
    const p = rig(t, w, s);
    return { ...p, look: aimed(p.pos, pointOf(subject, t, w), value(x, t), value(y, t), p.lens, s.aspect) };
  });
}

// Circle a point or a thing. Angles are compass degrees seen from above, 0 being +Z.
export function orbit(centre, options = {}) {
  only('cam.orbit', options, ['radius', 'from', 'to', 'height', 'lens', 'ease', 'x', 'y', 'start', 'end']);
  for (const name of ['radius', 'from', 'to']) if (options[name] === undefined) throw new Error(`cam.orbit needs ${name}`);
  const { radius, from, to, height = 0, lens = 35, ease = 'smooth', x = 0.5, y = 0.5, start = 0, end } = options;
  return (t, w, s) => {
    const u = easing(ease)((t - start) / ((end ?? s.seconds) - start));
    const mid = pointOf(centre, t, w);
    const angle = rad(lerp(from, to, u));
    const r = Array.isArray(radius) ? lerp(...radius, u) : radius;
    const up = Array.isArray(height) ? lerp(...height, u) : height;
    const mm = Array.isArray(lens) ? lerp(...lens, u) : lens;
    const pos = new Vector3(mid.x + r * Math.sin(angle), mid.y + up, mid.z + r * Math.cos(angle));
    return { pos, look: aimed(pos, mid, x, y, mm, s.aspect), lens: mm, roll: 0 };
  };
}

// Ride along with a subject, at an offset in the subject's own directions: `ahead` of it (negative
// is behind), to its `left` (negative is its right), and `up` from the ground under it.
export function ride(subject, options = {}) {
  only('cam.ride', options, ['ahead', 'left', 'up', 'lens', 'x', 'y', 'look', 'heading']);
  const { ahead = 0, left = 0, up = 1.6, lens = 35, x = 0.5, y = 0.42, look, heading } = options;
  return (t, w, s) => {
    const who = subjectOf(subject, t, w);
    const yaw = rad(heading ?? who.body());
    const base = who.ground ? who.ground() : vec(who.position);
    const [f, l, h] = [value(ahead, t), value(left, t), value(up, t)];
    const pos = new Vector3(base.x + Math.sin(yaw) * f + Math.cos(yaw) * l, base.y + h,
      base.z + Math.cos(yaw) * f - Math.sin(yaw) * l);
    const mm = value(lens, t);
    const point = look ? pointOf(look, t, w) : who.focus();
    return { pos, look: aimed(pos, point, value(x, t), value(y, t), mm, s.aspect), lens: mm, roll: 0 };
  };
}

// Move a rig by [x, y, z] metres in the world over the shot. `carry` moves the look point too.
export function move(rig, options) {
  only('cam.move', options, ['by', 'from', 'to', 'ease', 'carry']);
  const { by, from = 0, to, ease = 'smooth', carry = true } = options;
  return withStart(rig.needsStart, (t, w, s) => {
    const p = rig(t, w, s);
    const step = vec(by).multiplyScalar(easing(ease)((t - from) / ((to ?? s.seconds) - from)));
    return { ...p, pos: p.pos.add(step), look: carry ? p.look.add(step) : p.look };
  });
}

// Change the lens during the shot: zoom(rig, [[0, 35], [4, 70]]).
export const zoom = (rig, keys, ease = 'smooth') => withStart(rig.needsStart, (t, w, s) => ({
  ...rig(t, w, s), lens: keyed(t, keys, ease),
}));

// Hold the camera in the hand. `amount` is the shake in degrees (root mean square) on each axis:
// 0.2 is a calm operator, 0.6 someone walking, 1.5 a search. `steps` adds footfalls per second.
export function handheld(rig, options = {}) {
  only('cam.handheld', options, ['amount', 'steps', 'seed']);
  const { amount = 0.2, steps = 0, seed = 0 } = options;
  // This recipe's noise has a root mean square of 0.30 before scaling.
  const wobble = (t, name) => (amount / 0.304) * fractal(t, `${seed}/${name}`);
  const held = (t, w, s) => {
    const p = rig(t, w, s);
    const clock = t + s.index * 31.7;
    const beat = 2 * Math.PI * steps * t;
    const pan = wobble(clock, 'pan');
    const tilt = wobble(clock, 'tilt') + (steps ? amount * 0.77 * Math.sin(beat) : 0);
    const roll = wobble(clock, 'roll') + (steps ? amount * 0.94 * Math.sin(beat / 2) : 0);
    const dir = p.look.clone().sub(p.pos);
    const far = dir.length();
    const yaw = Math.atan2(dir.x, dir.z) - rad(pan);
    const pitch = Math.asin(clamp(dir.y / far, -1, 1)) + rad(tilt);
    const look = new Vector3(Math.sin(yaw) * Math.cos(pitch), Math.sin(pitch),
      Math.cos(yaw) * Math.cos(pitch)).multiplyScalar(far).add(p.pos);
    return { ...p, look, roll: p.roll + roll };
  };
  held.smooth = rig.smooth ?? rig; // the intended path, which the shot spec describes
  held.shake = amount;
  return withStart(rig.needsStart, held);
}
