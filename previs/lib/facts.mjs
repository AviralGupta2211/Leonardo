// What each shot is, measured from the scene: lens, height, shot size, moves, who stands where.
// Every number and side in a prompt comes from here, so words and draft cannot disagree. The names
// and thresholds are those of research/05-shot-language.md.
import * as THREE from 'three';
import { sensor, viewAngle } from '../kit/camera.js';
import { deg } from '../kit/ease.js';
import { collect, measure, sceneryIn } from '../kit/measure.js';
import { codeOf } from './drawn.mjs';

const HEAD_SIZES = [[1.0, 'extreme close-up'], [0.52, 'close-up'], [0.36, 'medium close-up'], [0.24, 'medium shot'],
  [0.14, 'medium wide shot'], [0.08, 'full shot'], [0.033, 'wide shot'], [0, 'extreme wide shot']];
const BODY_SIZES = [[1.05, 'close shot'], [0.6, 'full shot'], [0.25, 'wide shot'], [0, 'extreme wide shot']];
const CUT_AT = { 'extreme close-up': 'part of the face', 'close-up': 'face and collar', 'medium close-up': 'mid chest up',
  'medium shot': 'waist up', 'medium wide shot': 'knees up', 'full shot': 'head to feet', 'wide shot': 'the whole body small in the place',
  'extreme wide shot': 'tiny in the place' };

export const sizeName = (record) => {
  const [table, share] = record.head ? [HEAD_SIZES, record.head[3] - record.head[1]] : [BODY_SIZES, record.full[3] - record.full[1]];
  return table.find(([least]) => share >= least)[1];
};
export const cutPoint = (size) => CUT_AT[size];
export const side = (x) => (x < 0.4 ? 'left' : x > 0.6 ? 'right' : 'centre');
export const facingWords = (f) => {
  const to = f > 0 ? 'right' : 'left';
  const a = Math.abs(f);
  if (a < 25) return 'facing the camera';
  if (a < 65) return `turned three-quarters to frame ${to}`;
  if (a <= 115) return `in profile, facing frame ${to}`;
  if (a <= 155) return `turned away towards frame ${to}`;
  return 'seen from behind';
};

const unwrap = (list) => {
  const out = [list[0]];
  for (let i = 1; i < list.length; i += 1) out.push(out[i - 1] + ((((list[i] - list[i - 1] + 180) % 360) + 360) % 360) - 180);
  return out;
};
const rms = (list) => Math.sqrt(list.reduce((sum, v) => sum + v * v, 0) / Math.max(1, list.length));
const high = (list, share) => [...list].sort((a, b) => a - b)[Math.min(list.length - 1, Math.floor(share * list.length))] ?? 0;
const size = (p) => (p < 25 ? 'small' : p > 70 ? 'large' : '');
const speed = (perSecond) => (perSecond < 6 ? 'slow' : perSecond > 14 ? 'fast' : '');

// Name what the camera does. `path` holds one { pos, yaw, pitch, roll, lens } for each frame of
// the intended path, `subject` one ground position for each frame, or null.
export function moves(path, subject, fps, aspect) {
  const a = path[0];
  const b = path[path.length - 1];
  const seconds = Math.max(path.length - 1, 1) / fps;
  const { w: W, h: H } = sensor(aspect);
  const mm = (a.lens + b.lens) / 2;
  const flat = (yaw) => [Math.sin((yaw * Math.PI) / 180), Math.cos((yaw * Math.PI) / 180)];
  const [fx, fz] = flat(a.yaw);
  const go = [b.pos.x - a.pos.x, b.pos.y - a.pos.y, b.pos.z - a.pos.z];
  const ahead = go[0] * fx + go[2] * fz;
  const right = -go[0] * fz + go[2] * fx;
  const s0 = subject?.[0];
  const s1 = subject?.[subject.length - 1];
  const gap = (p, q) => Math.hypot(p.x - q.x, p.y - q.y, p.z - q.z);
  const d = Math.max(0.3, s0 ? gap(a.pos, s0) : a.reach);
  const found = [];
  const add = (name, percent) => {
    const p = Math.abs(percent);
    found.push({ name, percent: Number(p.toFixed(1)), amplitude: size(p), speed: speed(p / seconds) });
  };
  const zoom = 100 * Math.log(b.lens / a.lens);
  const push = 100 * Math.log(d / Math.max(0.05, s0 ? gap(b.pos, s0) : d - ahead));
  const grow = (b.lens / a.lens) * (s0 && s1 ? gap(a.pos, s0) / gap(b.pos, s1) : 1);
  const travel = s0 && s1 ? [s1.x - s0.x, s1.z - s0.z] : [0, 0];
  const gone = Math.hypot(...travel);
  const along = gone ? (go[0] * travel[0] + go[2] * travel[1]) / gone : 0;
  const goneShare = (100 * gone * mm) / (d * W);

  if (gone > 0.5 && gone > 0.15 * d && along > gone / 2 && grow > 0.7 && grow < 1.4) {
    const view = [s0.x - a.pos.x, s0.z - a.pos.z];
    const angle = deg(Math.acos(Math.min(1, Math.max(-1, (view[0] * travel[0] + view[1] * travel[1]) / (Math.hypot(...view) * gone)))));
    add(angle < 45 ? 'follow from behind' : angle > 135 ? 'lead, moving backward' : 'track alongside', goneShare);
    // How fast a tracking shot feels is the speed of the subject, not of a frame edge.
    const pace = gone / seconds;
    Object.assign(found[0], { amplitude: '', speed: pace < 0.6 ? 'slow' : pace > 7 ? 'fast' : '', pace: Number(pace.toFixed(2)) });
  } else {
    if (Math.abs(zoom) > 20 && Math.abs(push) > 20 && Math.abs(zoom + push) < 10) add('dolly zoom', zoom);
    else {
      const turned = s0 ? unwrap(path.map((p, i) => deg(Math.atan2(p.pos.x - subject[i].x, p.pos.z - subject[i].z)))) : [0];
      const swung = turned[turned.length - 1] - turned[0];
      const yaw = unwrap(path.map((p) => p.yaw));
      // Going round somebody means covering the ground and turning on the way. A camera that stands
      // still while they walk past does not, nor does one that slides past them in a straight line.
      const covered = path.slice(1).reduce((sum, p, i) => sum + gap(p.pos, path[i].pos), 0);
      const round = covered > 0.5 * d * Math.abs(swung) * (Math.PI / 180) && Math.abs(yaw[yaw.length - 1] - yaw[0]) > 0.5 * Math.abs(swung);
      const steady = s0 && s1 && Math.abs(gap(b.pos, s1) / gap(a.pos, s0) - 1) < 0.25;
      if (steady && round && Math.abs(swung) >= 15) add(`${Math.abs(swung) >= 45 ? 'orbit' : 'short arc'} to the ${swung > 0 ? 'right' : 'left'}`, (100 * Math.abs(swung)) / viewAngle(W, mm));
      else {
        if (Math.abs(push) >= 5) add(push > 0 ? 'push in' : 'pull out', push);
        const truck = (100 * right * mm) / (d * W);
        if (Math.abs(truck) >= 5) add(`truck ${truck > 0 ? 'right' : 'left'}`, truck);
        const rates = yaw.slice(1).map((v, i) => Math.abs(v - yaw[i]) * fps);
        const pan = (-100 * (yaw[yaw.length - 1] - yaw[0])) / viewAngle(W, mm);
        const whip = high(rates, 0.95) > viewAngle(W, mm);
        if (Math.abs(pan) >= 5) add(`${whip ? 'whip pan' : 'pan'} ${pan > 0 ? 'right' : 'left'}`, pan);
      }
      if (Math.abs(zoom) >= 5) add(zoom > 0 ? 'zoom in' : 'zoom out', zoom);
      const rise = (100 * go[1] * mm) / (d * H);
      if (Math.abs(rise) >= 5) add(`${Math.abs(go[1]) >= 1.2 ? 'crane' : 'pedestal'} ${rise > 0 ? 'up' : 'down'}`, rise);
      const tilt = (100 * (b.pitch - a.pitch)) / viewAngle(H, mm);
      if (Math.abs(tilt) >= 5) add(`tilt ${tilt > 0 ? 'up' : 'down'}`, tilt);
    }
  }
  if (Math.abs(b.roll - a.roll) >= 3) add(`roll ${b.roll > a.roll ? 'clockwise' : 'counterclockwise'}`, (100 * (b.roll - a.roll)) / 45);
  return found.sort((x, y) => y.percent - x.percent).slice(0, 2);
}

// How the camera is held, read from the roll that nobody asked for. A rig that is not known to shake
// may roll on purpose: that turns round once or never, and a hand does it several times a second.
export const steadiness = (rolls, fps, shaken = false) => {
  const steps = rolls.slice(1).map((r, i) => (r - rolls[i]) * fps);
  const turns = steps.filter((s, i) => i > 0 && s * steps[i - 1] < 0).length;
  const rate = shaken || turns > 1 + steps.length / fps ? rms(steps) : 0;
  return rate < 0.1 ? 'locked' : rate < 1 ? 'subtle handheld' : rate < 6 ? 'handheld, walking' : 'violent shake';
};
const num = (x, n = 2) => Number(x.toFixed(n));
export const paceWords = (v) => (v < 0.6 ? 'slowly' : v < 1.9 ? 'at walking pace' : v < 3.4 ? 'at a jog' : v < 7 ? 'at running speed' : 'at the speed of a vehicle');

const inPicture = (o) => o?.area > 0.0003;

// Recordings can hold a pose, and a hand-posed figure can move. Keep those two facts
// separate. The trunk is a child of the root and the neck a child of the trunk, so their
// local matrices give us both points in body heights without the travel or turn of the root.
function watchBody(body, one, object) {
  if (!inPicture(object)) return;
  if (one.playing) body.recorded = true;
  const { h, trunk, neck } = one;
  if (!Number.isFinite(h) || h <= 0) return;
  body.share = Math.max(body.share, object.full[3] - object.full[1]);
  const point = new THREE.Vector3(0, 0.8 * h, 0);
  body.chest.expandByPoint(point.applyMatrix4(trunk.node.matrix).divideScalar(h));
  point.set(0, 0, 0.1 * h).applyMatrix4(neck.node.matrix);
  body.face.expandByPoint(point.applyMatrix4(trunk.node.matrix).divideScalar(h));
}

// Evaluate every frame of the film without drawing it. Returns facts for each shot and the
// records the draft checker reads.
export function study(stage) {
  const { film } = stage;
  const figures = stage.things.filter((one) => one.skull);
  return film.shots.map((shot) => {
    const smooth = shot.camera.smooth ?? shot.camera;
    const frames = [];
    const path = [];
    const poses = [];
    const bodies = new Map(figures.map(({ name }) => [name, {
      recorded: false, share: 0, chest: new THREE.Box3(), face: new THREE.Box3(),
    }]));
    // Camera travel also needs the main subject's position when out of view. If the
    // shot leaves the choice to us, its main subject is known only after the last frame.
    const leads = stage.things.filter((t) => !shot.main || t.name === shot.main)
      .map((thing) => ({ thing, outside: [] }));
    // Only scenery uses the five glimpses. Read it while the frame is already posed.
    const glimpses = new Set([0, 0.25, 0.5, 0.75, 1].map((u) => Math.round(u * (shot.frames - 1))));
    const scenery = new Set();
    for (let i = 0; i < shot.frames; i += 1) {
      const now = stage.at(shot, i / film.fps);
      const frame = measure(stage, now, shot.start + i);
      frames.push(frame);
      for (const one of figures) watchBody(bodies.get(one.name), one, frame.objects[one.name]);
      for (const { thing, outside } of leads) {
        if (frame.objects[thing.name]) continue;
        const { x, z } = thing.ground();
        outside[i] = { x, y: thing.middle().y, z };
      }
      if (glimpses.has(i)) for (const name of sceneryIn(stage)) scenery.add(name);
      const flat = ({ pos, look, lens, roll = 0 }) => {
        const dir = look.clone().sub(pos);
        return { pos: pos.clone(), lens, roll, reach: dir.length(), yaw: deg(Math.atan2(dir.x, dir.z)), pitch: deg(Math.asin(dir.y / dir.length())) };
      };
      poses.push(flat(now.pose));
      path.push(smooth === shot.camera ? poses[i] : flat(smooth(i / film.fps, stage.world, { ...shot, t: i / film.fps, u: i / shot.frames, sensor: stage.sensor })));
    }
    const names = Object.keys(film.cast);
    const seen = names.filter((name) => frames.some((f) => f.objects[name]));
    const main = shot.main ?? seen.map((name) => [name, frames.reduce((sum, f) => sum + (f.objects[name]?.area ?? 0), 0)]).sort((a, b) => b[1] - a[1])[0]?.[0];
    const lead = leads.find(({ thing }) => thing.name === main);
    const subject = lead ? frames.map((f, i) => {
      const p = f.objects[main]?.pos;
      return p ? { x: p[0], y: p[1] + lead.thing.tall / 2, z: p[2] } : lead.outside[i];
    }) : null;
    return { shot, frames, path, poses, main, subject, bodies, scenery: [...scenery],
      moves: moves(path, subject, film.fps, film.aspect), steadiness: steadiness(poses.map((p, i) => (path[i] === p ? p.roll : p.roll - path[i].roll)), film.fps, shot.camera.shake > 0) };
  });
}

// The moment of a shot that makes the best single picture: most of the cast in view, the main one
// large and whole, and rather late than early, since a shot usually builds. Seconds from its start.
export function keyMoment({ shot, frames, main }) {
  if (shot.key !== undefined) return shot.key;
  const worth = frames.map((f, i) => {
    const o = f.objects[main];
    const cut = o ? Math.max(0, -o.full[0], o.full[2] - 1) : 1;
    return Object.values(f.objects).filter(inPicture).length
      + (o ? Math.min(1, 4 * o.area) - cut : -1) + (0.3 * i) / frames.length;
  });
  return num(worth.indexOf(Math.max(...worth)) / shot.fps);
}

// How large something is at the key moment, as a share of the picture's height (the whole of it, or
// the head when the frame cuts the rest off), and which way it faces. An image model has to be told
// both, or it draws people larger and turns them to the light.
function sizeAtKey(o) {
  if (!o || o.area < 0.0003) return null;
  const inside = ([, top, , bottom]) => top > -0.02 && bottom < 1.02;
  const [name, box] = inside(o.full) ? ['tall', o.full] : ['head', o.head];
  return box && inside(box) && box[3] - box[1] >= 0.05 ? { [name]: num(box[3] - box[1], 3), facing: o.facing } : null;
}

// Where things that matter but stay out of the picture are, seen from the camera: a train that is
// only heard and whose light falls on somebody. `side` is a side of the frame.
function unseenOf(stage, { shot, path }) {
  return (shot.unseen ?? []).map((name) => {
    const thing = stage.things.find((t) => t.name === name);
    const at = [0, shot.frames - 1].map((i) => {
      stage.at(shot, i / stage.film.fps);
      const to = thing.middle().sub(path[i].pos);
      const turn = ((deg(Math.atan2(to.x, to.z)) - path[i].yaw + 540) % 360) - 180; // positive is to the left
      return { turn, away: Math.hypot(to.x, to.z) };
    });
    const turn = Math.abs(at[0].turn) > Math.abs(at[1].turn) ? at[1].turn : at[0].turn;
    return { name, side: turn > 0 ? 'left' : 'right', turn: num(turn, 1), behind: Math.abs(turn) > 110, away: at.map((a) => num(a.away, 1)) };
  });
}

// How high the camera is above the ground that the main subject is on, at the start and at the end.
// Somebody on a hillside or a bridge is filmed from their own ground, not from zero.
function heightOf(stage, { shot, path, main }) {
  const thing = stage.things.find((t) => t.name === main);
  const ray = new THREE.Raycaster();
  return [0, shot.frames - 1].map((i) => {
    stage.at(shot, i / stage.film.fps);
    const from = thing ? thing.ground() : path[i].pos.clone();
    ray.set(from.clone().add(new THREE.Vector3(0, 0.5, 0)), new THREE.Vector3(0, -1, 0));
    const hit = ray.intersectObjects(stage.sets.flatMap((set) => collect(set.node)), false)[0];
    return num(path[i].pos.y - (hit ? hit.point.y : thing ? from.y : 0));
  });
}

// The facts of one shot in the shape of spec.json.
export function factsOf(stage, study) {
  const { film } = stage;
  const { shot, frames, path, main, bodies, scenery } = study;
  const last = frames.length - 1;
  const ends = (pick) => [pick(0), pick(last)];
  const key = keyMoment(study);
  const atKey = frames[Math.min(last, Math.round(key * film.fps))];
  const subjects = Object.keys(film.cast).map((name) => {
    const here = frames.map((f) => f.objects[name]);
    const first = here.findIndex(inPicture);
    if (first < 0) return null;
    let final = last;
    while (!inPicture(here[final])) final -= 1;
    const [a, b] = [here[first], here[final]];
    const x = (o) => (o.box[0] + o.box[2]) / 2;
    const y = (o) => (o.box[1] + o.box[3]) / 2;
    return { name, main: name === main, size: [sizeName(a), sizeName(b)], x: [num(x(a), 3), num(x(b), 3)], y: [num(y(a), 3), num(y(b), 3)],
      height: [num(a.full[3] - a.full[1], 3), num(b.full[3] - b.full[1], 3)], facing: [a.facing, b.facing], depth: [a.depth, b.depth],
      at_key: sizeAtKey(atKey.objects[name]), travel: num(x(b) - x(a), 3),
      seen: num(here.filter(inPicture).length / frames.length, 3),
      enters: first > 0 ? num(first / film.fps) : null,
      leaves: final < last ? num((final + 1) / film.fps) : null,
      ...(bodies.get(name)?.recorded && { recorded: true }) };
  }).filter(Boolean).sort((a, b) => (b.main - a.main) || (a.depth[0] - b.depth[0]));
  const counts = {};
  for (const s of subjects) {
    const kind = film.cast[s.name].class;
    if (kind) counts[kind] = (counts[kind] ?? 0) + 1;
  }
  const target = subjects.find((s) => s.main);
  return { index: shot.index, id: shot.id, name: shot.name, start: num(shot.startSeconds, 4), end: num(shot.startSeconds + shot.seconds, 4),
    seconds: shot.seconds, lens_mm: ends((i) => num(path[i].lens, 1)), hfov: ends((i) => num(viewAngle(stage.sensor.w, path[i].lens), 1)),
    camera: { height: heightOf(stage, study), pitch: ends((i) => num(path[i].pitch, 1)), distance: target ? target.depth : null,
      moves: study.moves, steadiness: study.steadiness },
    subjects, counts, scenery,
    speech: shot.says.map((s) => ({ who: s.who, line: s.line, language: s.language ?? 'English', start: s.at, end: s.to, manner: s.manner ?? null })),
    events: shot.action.map((b) => ({ at: b.at, does: b.does, sound: b.sound ?? null, contact: Boolean(b.contact) })),
    sound: shot.sound, light: shot.light ?? null, ends: shot.ends ?? null, place: shot.place ?? null, key,
    unseen: unseenOf(stage, study), code: codeOf(stage, shot) };
}

// One line a person can read: lens, height, size, move, steadiness.
export function brief(facts) {
  const { camera, subjects } = facts;
  const main = subjects.find((s) => s.main);
  const pair = ([a, b], unit) => (Math.abs(a - b) < 0.05 * Math.max(1, Math.abs(a)) ? `${a}${unit}` : `${a} to ${b}${unit}`);
  const sizes = main ? (main.size[0] === main.size[1] ? main.size[0] : `${main.size[0]} to ${main.size[1]}`) : 'no subject';
  const move = camera.moves.length ? camera.moves.map((m) => (m.pace ? `${m.name} ${paceWords(m.pace)}` : [m.speed, m.name].filter(Boolean).join(' '))).join(' and ') : 'camera holds still';
  return `${pair(facts.lens_mm, ' mm')} (${pair(facts.hfov.map(Math.round), '° wide')}), camera ${pair(camera.height, ' m')} up. ${sizes[0].toUpperCase()}${sizes.slice(1)}. ${move[0].toUpperCase()}${move.slice(1)}, ${camera.steadiness}.`;
}
