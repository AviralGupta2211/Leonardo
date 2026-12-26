// Reads captured movement from a BVH file and turns it into a small move that a figure can play.
//
// A move keeps directions, not places: which way each bone points in every frame, and where the
// hips are, in heights of the person. So one capture fits a tall man and a small woman.

export const BONES = {
  spine: ['Hips', 'Neck'], shoulders: ['RightArm', 'LeftArm'], hipline: ['RightUpLeg', 'LeftUpLeg'],
  leftUpper: ['LeftArm', 'LeftForeArm'], leftLower: ['LeftForeArm', 'LeftHand'],
  rightUpper: ['RightArm', 'RightForeArm'], rightLower: ['RightForeArm', 'RightHand'],
  leftThigh: ['LeftUpLeg', 'LeftLeg'], leftShin: ['LeftLeg', 'LeftFoot'],
  leftFoot: ['LeftFoot', 'LeftToeBase'],
  rightThigh: ['RightUpLeg', 'RightLeg'], rightShin: ['RightLeg', 'RightFoot'],
  rightFoot: ['RightFoot', 'RightToeBase'],
  crown: ['Neck', 'Head end'],
};
export const MOVE_BONES = Object.freeze([...Object.keys(BONES), 'gaze']);
const FPS = 60;
export const LEG = 0.495; // thigh and shin of a figure in the kit, as a share of its height

const add = (a, b) => a.map((x, i) => x + b[i]);
const sub = (a, b) => a.map((x, i) => x - b[i]);
const times = (a, k) => a.map((x) => x * k);
const length = (a) => Math.hypot(...a);
function unit(a) {
  const size = length(a);
  if (!Number.isFinite(size) || !size) throw new Error('invalid BVH bone direction');
  return a.map((x) => x / size);
}
const mix = (a, b, u) => a.map((x, i) => x + (b[i] - x) * u);
const apply = (m, v) => m.map((row) => row[0] * v[0] + row[1] * v[1] + row[2] * v[2]);
const product = (a, b) => a.map((row) => [0, 1, 2].map((j) =>
  row[0] * b[0][j] + row[1] * b[1][j] + row[2] * b[2][j]));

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
  const names = new Set();
  const offsets = new Set();
  const channelLists = new Set();
  let i = 0;
  const begin = (full) => {
    const name = full?.replace(/^.*:/, '');
    if (!name) throw new Error('missing BVH joint name');
    if (names.has(name)) throw new Error(`duplicate BVH joint name "${name}"`);
    names.add(name);
    joints.push({ name, parent: open.at(-1) ?? -1, offset: [0, 0, 0], channels: [] });
    open.push(joints.length - 1);
  };
  if (words[0] !== 'HIERARCHY') throw new Error('this is not a BVH file: it does not begin with HIERARCHY');
  if (!words.includes('MOTION')) throw new Error('this BVH file has no MOTION part');
  for (i = 1; words[i] !== 'MOTION'; i += 1) {
    if (i >= words.length) throw new Error('this BVH file has no MOTION part');
    const joint = joints[open.at(-1)];
    if (words[i] === 'ROOT' || words[i] === 'JOINT') {
      begin(words[++i]);
    } else if (!joint) {
      throw new Error('unexpected data outside a BVH joint');
    } else if (words[i] === 'End') {
      if (words[i + 1] !== 'Site') throw new Error('expected BVH End Site');
      // Different joints share the literal "End Site" label. Qualify it by parent first.
      begin(`${joint.name} end`);
      i += 1;
    } else if (words[i] === 'OFFSET') {
      if (offsets.has(joint)) throw new Error(`repeated OFFSET declaration for ${joint.name}`);
      offsets.add(joint);
      const offset = words.slice(i + 1, i + 4).map(Number);
      if (offset.length !== 3 || !offset.every(Number.isFinite)) {
        throw new Error(`the OFFSET of ${joint.name} needs three finite numbers`);
      }
      joint.offset = offset;
      i += 3;
    } else if (words[i] === 'CHANNELS') {
      if (channelLists.has(joint)) {
        throw new Error(`repeated CHANNELS declaration for ${joint.name}`);
      }
      channelLists.add(joint);
      const n = Number(words[i + 1]);
      if (!Number.isInteger(n) || n < 0 || n > 6) {
        throw new Error(`invalid CHANNELS count for ${joint.name}`);
      }
      const channels = words.slice(i + 2, i + 2 + n);
      if (new Set(channels).size !== n ||
          channels.some((name) => !/^[XYZ](position|rotation)$/.test(name))) {
        throw new Error(`invalid or repeated BVH channels for ${joint.name}`);
      }
      joint.channels = channels;
      i += 1 + n;
    } else if (words[i] === '}') {
      open.pop();
    } else if (words[i] !== '{') {
      throw new Error(`unexpected BVH channel or token "${words[i]}" in ${joint.name}`);
    }
  }
  if (open.length) throw new Error('unclosed BVH joint before MOTION');
  if (offsets.size !== joints.length) throw new Error('every BVH joint needs an OFFSET');
  const labels = (key) => {
    const value = words[++i];
    if (value === key && words[i + 1] === ':') i += 1;
    else if (value !== key + ':') throw new Error('invalid BVH motion header');
    return Number(words[++i]);
  };
  const count = labels('Frames');
  if (words[++i] !== 'Frame') throw new Error('invalid BVH motion header');
  const step = labels('Time');
  const wide = joints.reduce((n, j) => n + j.channels.length, 0);
  if (!Number.isFinite(step) || step <= 0) throw new Error('invalid BVH frame time');
  if (!wide) throw new Error('this BVH file has no motion channels');
  const numbers = words.slice(i + 1).map(Number);
  if (!Number.isSafeInteger(count) || count <= 0 || numbers.length !== count * wide) {
    throw new Error(`this capture promises ${count} frames of ${wide} numbers, found ${numbers.length} numbers`);
  }
  if (!numbers.every(Number.isFinite)) throw new Error('BVH motion samples must be finite');
  const frames = Array.from({ length: count }, (_, n) => numbers.slice(n * wide, (n + 1) * wide));
  return { joints, step, frames };
}

// Where every joint is in one frame, and which way the head looks.
function places(joints, numbers) {
  const at = {};
  const turned = [];
  let k = 0;
  let gaze;
  joints.forEach((joint, j) => {
    const offset = joint.offset.slice();
    let own = [[1, 0, 0], [0, 1, 0], [0, 0, 1]];
    for (const channel of joint.channels) {
      const value = numbers[k];
      k += 1;
      if (channel.endsWith('position')) offset['XYZ'.indexOf(channel[0])] += value;
      else own = product(own, turn(channel[0], value));
    }
    const parent = joints[joint.parent];
    at[joint.name] = parent ? add(at[parent.name], apply(turned[joint.parent], offset)) : offset;
    turned[j] = parent ? product(turned[joint.parent], own) : own;
    if (joint.name === 'Head') gaze = apply(turned[j], [0, 0, 1]);
  });
  return { at, gaze };
}

// `from` and `to` count seconds after the initial still frames. With `loop` the best
// repeating stretch is found and closed, so that a run can go on for ever.
export function move(text, {
  name = 'move', credit = '', from = 0, to = Infinity, loop = false, still = 1,
} = {}) {
  if (!Number.isFinite(from) || from < 0 || !(to === Infinity || Number.isFinite(to)) ||
      !Number.isSafeInteger(still) || still < 0) {
    throw new Error('invalid BVH time range or number of still frames');
  }
  if (to <= from) throw new Error('nothing is left of this capture in that time range');
  const { joints, step, frames } = parse(text);
  const names = new Set(joints.map((j) => j.name));
  const missing = Object.values(BONES).flat().find((n) => !names.has(n));
  if (missing) throw new Error(`this skeleton has no joint called "${missing}"`);
  // Lengths are kept in heights of the figure that will play the move, judged by its legs: then its
  // feet meet the ground where the real feet did.
  const { at: first } = places(joints, frames[0]);
  const thigh = length(sub(first.LeftLeg, first.LeftUpLeg));
  const shin = length(sub(first.LeftFoot, first.LeftLeg));
  const tall = (thigh + shin) / LEG;
  if (!thigh || !shin || !Number.isFinite(tall)) throw new Error('invalid BVH leg length');
  const start = still + Math.round(from / step);
  const end = still + Math.round(to / step);
  let all = frames.slice(start, end).map((numbers) => {
    const { at, gaze } = places(joints, numbers);
    const hips = mix(at.LeftUpLeg, at.RightUpLeg, 0.5);
    const bones = Object.values(BONES).map(([a, b]) =>
      unit(sub(at[b], a === 'Hips' ? hips : at[a])));
    return { hips: times(hips, 1 / tall), bones: [...bones, unit(gaze)] };
  });
  if (all.length < 3) throw new Error('nothing is left of this capture between those seconds');

  let metres = 0;
  if (loop) {
    const gap = (a, b) => a.bones.reduce((sum, bone, i) =>
      sum + length(sub(bone, b.bones[i])), 0) + 4 * Math.abs(a.hips[1] - b.hips[1]);
    // Compare again one tenth of a second later to distinguish opposite directions.
    const later = Math.max(1, Math.round(0.1 / step));
    let best = { cost: Infinity };
    const longest = Math.min(Math.round(1.5 / step), all.length - later - 1);
    for (let p = Math.max(1, Math.round(0.45 / step)); p <= longest; p += 1) {
      for (let a = 0; a + p + later < all.length; a += 1) {
        const cost = gap(all[a], all[a + p]) + gap(all[a + later], all[a + p + later]);
        if (cost < best.cost) best = { cost, a, p };
      }
    }
    if (best.cost > 4) {
      throw new Error('this capture does not repeat itself, so it cannot be a loop');
    }
    all = all.slice(best.a, best.a + best.p + 1);
  }
  const last = all.length - 1;
  const travel = sub(all[last].hips, all[0].hips);
  // Turn the person to walk along +Z. Somebody who stays in place is turned by their hips instead.
  const goes = Math.hypot(travel[0], travel[2]);
  const across = all[0].bones[Object.keys(BONES).indexOf('hipline')];
  const yaw = (loop && goes > 0) || goes > 0.6
    ? Math.atan2(travel[0], travel[2])
    : Math.atan2(-across[2], across[0]);
  const turned = turn('Y', (-yaw * 180) / Math.PI);
  const origin = all[0].hips;
  all = all.map(({ hips, bones }) => ({
    hips: apply(turned, sub(hips, [origin[0], 0, origin[2]])),
    bones: bones.map((b) => apply(turned, b)),
  }));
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
  // A corrupt frame time must not expand a tiny capture into an enormous 60 fps allocation.
  const duration = Number(seconds.toFixed(4));
  if (!duration || !Number.isFinite(metres) || count > 1_000_000) {
    throw new Error('invalid or excessive BVH duration or stride');
  }
  const at = (i) => {
    const x = loop ? (i / count) * all.length : (i / (count - 1)) * last;
    const index = Math.floor(x);
    const a = all[index];
    const b = all[loop ? (index + 1) % all.length : Math.min(index + 1, last)];
    const u = x - index;
    const bones = a.bones.flatMap((bone, j) => unit(mix(bone, b.bones[j], u)));
    return [...mix(a.hips, b.hips, u), ...bones];
  };
  const samples = Array.from({ length: count }, (_, i) => {
    const frame = at(i).map((x) => Math.round(1000 * x));
    if (!frame.every(Number.isFinite)) throw new Error('non-finite BVH pose');
    return frame;
  });
  return {
    format: 'previs-move/1', name, credit, loop, seconds: duration,
    heights: Number(metres.toFixed(4)), bones: [...MOVE_BONES], frames: samples,
  };
}
