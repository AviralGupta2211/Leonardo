// Reads captured movement from a BVH file and turns it into a small move that a figure can play.
//
// A move keeps directions, not places: which way each bone points in every frame, and where the
// hips are, in heights of the person. So one capture fits a tall man and a small woman.

export const BONES = {
  spine: ['Hips', 'Neck'], shoulders: ['RightArm', 'LeftArm'], hipline: ['RightUpLeg', 'LeftUpLeg'],
  leftUpper: ['LeftArm', 'LeftForeArm'], leftLower: ['LeftForeArm', 'LeftHand'],
  rightUpper: ['RightArm', 'RightForeArm'], rightLower: ['RightForeArm', 'RightHand'],
  leftThigh: ['LeftUpLeg', 'LeftLeg'], leftShin: ['LeftLeg', 'LeftFoot'], leftFoot: ['LeftFoot', 'LeftToeBase'],
  rightThigh: ['RightUpLeg', 'RightLeg'], rightShin: ['RightLeg', 'RightFoot'], rightFoot: ['RightFoot', 'RightToeBase'],
  crown: ['Neck', 'Head end'],
};
const FPS = 60;
export const LEG = 0.495; // thigh and shin of a figure in the kit, as a share of its height

const add = (a, b) => a.map((x, i) => x + b[i]);
const sub = (a, b) => a.map((x, i) => x - b[i]);
const times = (a, k) => a.map((x) => x * k);
const length = (a) => Math.hypot(...a);
const unit = (a) => times(a, 1 / (length(a) || 1));
const mix = (a, b, u) => a.map((x, i) => x + (b[i] - x) * u);
const apply = (m, v) => m.map((row) => row[0] * v[0] + row[1] * v[1] + row[2] * v[2]);
const product = (a, b) => a.map((row) => [0, 1, 2].map((j) => row[0] * b[0][j] + row[1] * b[1][j] + row[2] * b[2][j]));

function turn(axis, degrees) {
  const [c, s] = [Math.cos((degrees * Math.PI) / 180), Math.sin((degrees * Math.PI) / 180)];
  if (axis === 'X') return [[1, 0, 0], [0, c, -s], [0, s, c]];
  if (axis === 'Y') return [[c, 0, s], [0, 1, 0], [-s, 0, c]];
  return [[c, -s, 0], [s, c, 0], [0, 0, 1]];
}

// The skeleton and the raw numbers of a BVH file.
export function parse(text) {
  const words = text.trim().split(/\s+/);
  const joints = [];
  const open = [];
  let i = 0;
  const begin = (full) => { const name = full.replace(/^.*:/, ''); joints.push({ name, parent: open.at(-1) ?? -1, offset: [0, 0, 0], channels: [] }); open.push(joints.length - 1); };
  if (words[0] !== 'HIERARCHY') throw new Error('this is not a BVH file: it does not begin with HIERARCHY');
  for (i = 1; words[i] !== 'MOTION'; i += 1) {
    if (i >= words.length) throw new Error('this BVH file has no MOTION part');
    if (words[i] === 'ROOT' || words[i] === 'JOINT') begin(words[i += 1]);
    else if (words[i] === 'End') { begin(`${joints[open.at(-1)].name} end`); i += 1; }
    else if (words[i] === 'OFFSET') { joints[open.at(-1)].offset = words.slice(i + 1, i + 4).map(Number); i += 3; }
    else if (words[i] === 'CHANNELS') { const n = Number(words[i + 1]); joints[open.at(-1)].channels = words.slice(i + 2, i + 2 + n); i += 1 + n; }
    else if (words[i] === '}') open.pop();
  }
  const count = Number(words[i + 2]);
  const step = Number(words[i + 5]);
  const wide = joints.reduce((n, j) => n + j.channels.length, 0);
  const numbers = words.slice(i + 6).map(Number);
  if (!(count > 0 && step > 0) || numbers.length !== count * wide) throw new Error(`this BVH file promises ${count} frames of ${wide} numbers and holds ${numbers.length} numbers`);
  return { joints, step, frames: Array.from({ length: count }, (_, n) => numbers.slice(n * wide, (n + 1) * wide)) };
}

// Where every joint is in one frame, and which way the head looks.
function places(joints, numbers) {
  const at = {};
  const turned = [];
  let k = 0;
  let gaze;
  joints.forEach((joint, j) => {
    let offset = joint.offset;
    let own = [[1, 0, 0], [0, 1, 0], [0, 0, 1]];
    for (const channel of joint.channels) {
      const value = numbers[k];
      k += 1;
      if (channel.endsWith('position')) offset = offset.map((x, a) => ('XYZ'[a] === channel[0] ? value : x));
      else own = product(own, turn(channel[0], value));
    }
    const parent = joints[joint.parent];
    at[joint.name] = parent ? add(at[parent.name], apply(turned[joint.parent], offset)) : offset;
    turned[j] = parent ? product(turned[joint.parent], own) : own;
    if (joint.name === 'Head') gaze = apply(turned[j], [0, 0, 1]);
  });
  return { at, gaze };
}

// Turn a capture into a move. `from` and `to` are seconds of the capture. With `loop` the best
// repeating stretch is found and closed, so that a run can go on for ever.
export function move(text, { name = 'move', credit = '', from = 0, to = Infinity, loop = false, still = 1 } = {}) {
  const { joints, step, frames } = parse(text);
  const missing = [...new Set(Object.values(BONES).flat())].find((n) => !joints.some((j) => j.name === n));
  if (missing) throw new Error(`this skeleton has no joint called "${missing}"`);
  // Lengths are kept in heights of the figure that will play the move, judged by its legs: then its
  // feet meet the ground where the real feet did.
  const { at: first } = places(joints, frames[0]);
  const tall = (length(sub(first.LeftLeg, first.LeftUpLeg)) + length(sub(first.LeftFoot, first.LeftLeg))) / LEG;
  let all = frames.slice(still).map((numbers) => {
    const { at, gaze } = places(joints, numbers);
    const hips = mix(at.LeftUpLeg, at.RightUpLeg, 0.5);
    const bones = Object.values(BONES).map(([a, b]) => unit(sub(at[b], a === 'Hips' ? hips : at[a])));
    return { hips: times(hips, 1 / tall), bones: [...bones, unit(gaze)] };
  }).slice(Math.round(from / step), to === Infinity ? undefined : Math.round(to / step));
  if (all.length < 3) throw new Error('nothing is left of this capture between those seconds');

  let metres = 0;
  if (loop) {
    const gap = (a, b) => a.bones.reduce((sum, bone, i) => sum + length(sub(bone, b.bones[i])), 0) + 4 * Math.abs(a.hips[1] - b.hips[1]);
    const later = Math.max(1, Math.round(0.1 / step)); // the same pose may be on its way there or back: a tenth of a second on tells
    let best = { cost: Infinity };
    for (let p = Math.round(0.45 / step); p < Math.min(Math.round(1.5 / step) + 1, all.length - later); p += 1) {
      for (let a = 0; a + p + later < all.length; a += 1) {
        const cost = gap(all[a], all[a + p]) + gap(all[a + later], all[a + p + later]);
        if (cost < best.cost) best = { cost, a, p };
      }
    }
    if (best.cost > 4) throw new Error('this capture does not repeat itself, so it cannot be a loop');
    all = all.slice(best.a, best.a + best.p + 1);
  }
  const last = all.length - 1;
  const travel = sub(all[last].hips, all[0].hips);
  // Turn the person to walk along +Z. Somebody who stays in place is turned by their hips instead.
  const goes = Math.hypot(travel[0], travel[2]);
  const across = all[0].bones[Object.keys(BONES).indexOf('hipline')];
  const yaw = loop || goes > 0.6 ? Math.atan2(travel[0], travel[2]) : Math.atan2(-across[2], across[0]);
  const turned = turn('Y', (-yaw * 180) / Math.PI);
  const origin = all[0].hips;
  all = all.map(({ hips, bones }) => ({
    hips: add(apply(turned, sub(hips, [origin[0], 0, origin[2]])), [0, 0, 0]), bones: bones.map((b) => apply(turned, b)) }));
  if (loop) {
    // Share out what is left between the two ends, so that the last frame is the first again.
    metres = all[last].hips[2] - all[0].hips[2];
    const [head, end] = [all[0], all[last]];
    all = all.map(({ hips, bones }, i) => {
      const u = i / last;
      return { hips: sub(hips, mix([0, 0, 0], sub(end.hips, head.hips), u)),
        bones: bones.map((b, j) => unit(sub(b, times(sub(end.bones[j], head.bones[j]), u)))) };
    }).slice(0, last);
    // Every loop begins with the left foot furthest ahead, so that one can follow another.
    const ahead = all.map(({ bones }) => bones[7][2] + bones[8][2]);
    const start = ahead.indexOf(Math.max(...ahead));
    all = [...all.slice(start), ...all.slice(0, start)];
    const middle = all.reduce((sum, f) => sum + f.hips[0], 0) / all.length;
    const mean = all.reduce((sum, f) => sum + f.hips[2], 0) / all.length;
    all.forEach((f) => { f.hips = [f.hips[0] - middle, f.hips[1], f.hips[2] - mean]; });
  }
  const seconds = (loop ? all.length : last) * step;
  const count = Math.max(2, Math.round(seconds * FPS)) + (loop ? 0 : 1);
  const at = (i) => {
    const x = loop ? (i / count) * all.length : (i / (count - 1)) * last;
    const [a, b] = [all[Math.floor(x) % all.length], all[loop ? (Math.floor(x) + 1) % all.length : Math.min(Math.floor(x) + 1, last)]];
    const u = x - Math.floor(x);
    return [...mix(a.hips, b.hips, u), ...a.bones.flatMap((bone, j) => unit(mix(bone, b.bones[j], u)))];
  };
  return { format: 'previs-move/1', name, credit, loop, seconds: Number(seconds.toFixed(4)), heights: Number(metres.toFixed(4)),
    bones: [...Object.keys(BONES), 'gaze'], frames: Array.from({ length: count }, (_, i) => at(i).map((x) => Math.round(1000 * x))) };
}
