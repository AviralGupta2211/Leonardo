// High pass. Seventeen seconds, four shots, for a travel page: a man on an old motorbike climbs an
// empty road to a high Himalayan pass. The old woman at the tea stall heard him long before he
// arrived, and his glass is already poured.
//
// The road climbs round the head of a valley and reaches the pass along +X. The camera stays on the
// +Z side and looks towards -Z, so every shot has the same mountains behind it, the man always
// travels and looks to the right of the picture, and the woman always looks to the left.
import { cam, clamp, distance, field, lerp, path, rad, ramp } from 'previs';

const soft = (u) => { const c = clamp(u); return c * c * (3 - 2 * c); };

// ---------------------------------------------------------------- the land

// The road, from the far side of the valley up to the pass and over it: along the far slope, up
// three legs of a zigzag at the head of the valley, then along the near hillside to the top.
const road = path([
  [70, -36, -214], [0, -31.9, -210], [-50, -28.9, -200], [-94, -25.8, -181], [-117, -23.6, -152], [-122, -21.9, -125],
  [-124, -20.3, -101], [-129, -19.2, -84], [-140, -18.4, -83], [-146, -17.1, -100], [-149, -15.6, -116], [-153, -14.5, -130],
  [-163, -13.6, -131], [-169, -12.5, -114], [-172, -11, -97], [-165, -9.5, -73], [-141, -7.8, -53], [-104, -5.5, -38],
  [-66, -3.2, -23], [-36, -1.5, -9], [-14, -0.3, -1.4], [-4, 0, 0], [16, 0, 0.6], [42, -1.1, 4], [90, -3.7, 14],
], { step: 0.5 });
// Metres of road behind the point where it crosses x = 0 at the pass.
const TOP = (() => {
  let [low, high] = [road.length * 0.6, road.length];
  for (let i = 0; i < 40; i += 1) { const m = (low + high) / 2; if (road.at(m).pos.x < 0) low = m; else high = m; }
  return low;
})();

// Half the width of the tarmac. The far side of the valley is built smaller than it is, like the
// mountains behind it, so that the valley looks bigger.
const small = (s) => lerp(0.6, 1, soft((s - TOP + 300) / 130));
const half = (s) => 2.3 * small(s);

const spots = Array.from({ length: Math.floor(road.length / 2) }, (_, i) => {
  const [{ pos, yaw }, next] = [road.at(i * 2), road.at(i * 2 + 1)];
  return { x: pos.x, y: pos.y, z: pos.z, sin: Math.sin(rad(yaw)), cos: Math.cos(rad(yaw)), climb: next.pos.y - pos.y };
});
// How far a place is from the middle of the road, and how high the road is there.
function byRoad(x, z) {
  let near = spots[0];
  let least = Infinity;
  for (const p of spots) { const d = (p.x - x) ** 2 + (p.z - z) ** 2; if (d < least) { least = d; near = p; } }
  const along = clamp((x - near.x) * near.sin + (z - near.z) * near.cos, -2, 2);
  return { off: Math.sqrt(Math.max(0, least - along * along)), y: near.y + near.climb * along };
}

// The land without the road: a level place at the pass, a steep fall into the valley behind it, and
// the slope on the other side. Past its rim it drops out of sight, and the mountains begin.
const RIM = { x: [-290, 160], z: [-318, 80] };
function wild(x, z) {
  const edge = -9.6 + 2.7 * soft(1 - Math.abs(x + 1) / 8) + 0.7 * field(x / 5, 3.3, 'edge');
  if (z > edge) return Math.max(0, z - 5) * 0.13;
  const floor = lerp(-3, -62, soft((x + 208) / 185));
  const near = (z + 142) / (edge + 142);
  if (near > 0) return floor * (1 - near ** 1.3);
  const gully = 6 * (1 - Math.abs(field(x / 34 + z / 160, z / 210, 'gully')) * 2);
  return lerp(floor, -11 + 9 * field(x / 70, 0.5, 'crest'), soft((-142 - z) / 180) ** 0.55) + gully * soft((-142 - z) / 60);
}
function ground(x, z) {
  const { off, y } = byRoad(x, z);
  const yard = soft((15 - Math.hypot((x - 0.5) * 0.85, (z + 2.5) * 1.35)) / 5);
  const rough = (1.7 * field(x / 11, z / 11, 'rough') + 0.7 * field(x / 4, z / 4, 'fine')) * soft((off - 3.6) / 9) * (1 - yard);
  const away = Math.min(x - RIM.x[0], RIM.x[1] - x, z - RIM.z[0], RIM.z[1] - z);
  return lerp(y, wild(x, z), soft((off - 3.2) / (8 + 9 * soft((x + 118) / 40) * soft((-34 - x) / 30)))) + rough - 130 * soft(1 - away / 32);
}
// The side of the road on which the land falls away: 1 is the left of somebody who climbs.
const dropAt = ({ pos, yaw }) => {
  const [dx, dz] = [9 * Math.cos(rad(yaw)), -9 * Math.sin(rad(yaw))];
  return wild(pos.x + dx, pos.z + dz) < wild(pos.x - dx, pos.z - dz) ? 1 : -1;
};

// The far mountains: summits at [heading from the pass, distance, height, width]. They are a tenth
// of the real size at a tenth of the real distance, which looks the same.
const SUMMITS = [
  [209, 1060, 198, 560], [190, 1180, 150, 430], [226, 1010, 138, 400], [243, 1120, 190, 500], [170, 1060, 158, 430],
  [261, 1060, 140, 460], [152, 1100, 176, 480], [281, 1040, 150, 470], [300, 1060, 150, 480], [134, 1060, 140, 460],
  [199, 760, 62, 250], [178, 740, 54, 240], [221, 770, 58, 250], [238, 760, 66, 260], [160, 740, 60, 240], [256, 740, 60, 250],
].map(([to, far, high, wide], i) => ({ x: far * Math.sin(rad(to)), z: far * Math.cos(rad(to)), high, wide, i }));
const crag = (x, z, size, name) => (1 - Math.min(1, 1.9 * Math.abs(field(x / size, z / size, name)))) ** 1.6;
function massif(px, pz) {
  const x = px + 34 * field(px / 130, pz / 130, 'warp-x');
  const z = pz + 34 * field(px / 130, pz / 130, 'warp-z');
  let top = 0;
  for (const s of SUMMITS) {
    const [dx, dz] = [x - s.x, z - s.z];
    const a = Math.atan2(dx, dz);
    const spur = 1 + 0.24 * Math.cos(5 * a + s.i * 1.7) + 0.13 * Math.cos(9 * a + s.i * 2.9);
    top = Math.max(top, s.high * Math.max(0, 1 - (Math.hypot(dx, dz) / s.wide) * spur) ** 1.45);
  }
  const rise = soft((Math.hypot(px, pz) - 330) / 330);
  const rib = 34 * (crag(x, z, 170, 'spine') - 0.35) + 24 * (crag(x, z, 74, 'rib') - 0.35) + 9 * (crag(x, z, 31, 'edge') - 0.35);
  return -135 + rise * (118 + top + rib * (0.55 + top / 190));
}

// A surface of triangles that follows the road. `offs(s)` lists its distances from the middle of the
// road, `s` metres along it, and `height(at, x, z)` gives the height at each of its points.
function strip(k, set, [from, to], offs, height, options, side = () => 1) {
  const { BufferGeometry, Float32BufferAttribute } = k.THREE;
  const [points, faces] = [[], []];
  const n = offs(from).length;
  let last = 0;
  for (let s = from, i = 0; s < to; s += 1.5, i += 1) {
    const at = road.at(s);
    const way = side(at);
    for (const off of offs(s)) {
      const [x, z] = [at.pos.x + way * off * Math.cos(rad(at.yaw)), at.pos.z - way * off * Math.sin(rad(at.yaw))];
      points.push(x, height(at, x, z), z);
    }
    if (i && way === last) for (let j = 0; j < n - 1; j += 1) {
      const [a, b, c, d] = [(i - 1) * n + j, (i - 1) * n + j + 1, i * n + j, i * n + j + 1];
      faces.push(...(way * (offs(s)[j + 1] - offs(s)[j]) < 0 ? [a, b, c, b, d, c] : [a, c, b, b, c, d]));
    }
    last = way;
  }
  const geometry = new BufferGeometry();
  geometry.setAttribute('position', new Float32BufferAttribute(points, 3));
  geometry.setIndex(faces);
  geometry.computeVertexNormals();
  geometry.computeBoundingBox();
  return set.mesh({ geometry, ...options });
}

// Many small stones as one light mesh. A sphere has 560 faces and slows the checker down.
function heap(k, set, places, options) {
  const { BufferGeometry, Euler, Float32BufferAttribute, IcosahedronGeometry, Matrix4, Quaternion, Vector3 } = k.THREE;
  const one = new IcosahedronGeometry(1, 1);
  const all = [];
  for (const { at, turn, scale } of places) {
    const copy = one.clone().applyMatrix4(new Matrix4().compose(new Vector3(...at),
      new Quaternion().setFromEuler(new Euler(rad(turn * 0.07), rad(turn), rad(turn * 0.05))), new Vector3(...scale)));
    for (const v of copy.attributes.position.array) all.push(v);
  }
  const geometry = new BufferGeometry();
  geometry.setAttribute('position', new Float32BufferAttribute(all, 3));
  geometry.computeVertexNormals();
  geometry.computeBoundingBox();
  return set.mesh({ geometry, ...options });
}

function land(k) {
  const { BufferGeometry, Float32BufferAttribute, PlaneGeometry } = k.THREE;
  const earth = k.set('ground', { tone: 0.5 });
  const wide = RIM.x[1] - RIM.x[0];
  const lower = (x, z) => ground(x, z) - (Math.abs(x + 2) < 33 && z > -21 && z < 41 ? 0.35 : 0);
  // The hillside in two tones, so that the far side of the valley stands apart from the near one.
  for (const [from, to, tone] of [[RIM.z[0], -126, 0.57], [-126, RIM.z[1], 0.5]]) earth.terrain({ width: wide, depth: to - from, cells: 124, height: lower, at: [(RIM.x[0] + RIM.x[1]) / 2, 0, (from + to) / 2], tone, name: 'hillside' });
  earth.terrain({ width: 72, depth: 68, cells: 60, height: ground, at: [-2, 0, 10], name: 'pass' });

  // Mountains in two tones, bare rock and snow, cut from one surface along the snow line.
  const far = new PlaneGeometry(3000, 2000, 214, 142).rotateX(-Math.PI / 2);
  const at = [-420, 0, -760];
  const [p, n] = [far.attributes.position, far.attributes.normal];
  for (let i = 0; i < p.count; i += 1) p.setY(i, massif(p.getX(i) + at[0], p.getZ(i) + at[2]));
  far.computeVertexNormals();
  const corner = Array.from({ length: p.count }, (_, i) => ({ p: [p.getX(i), p.getY(i), p.getZ(i)], n: [n.getX(i), n.getY(i), n.getZ(i)],
    snow: p.getY(i) - 34 - 26 * field(p.getX(i) / 90, p.getZ(i) / 90, 'snow') - 40 * Math.max(0, 0.84 - n.getY(i)) }));
  const meet = (a, b) => { const u = a.snow / (a.snow - b.snow); return { p: a.p.map((v, i) => lerp(v, b.p[i], u)), n: a.n.map((v, i) => lerp(v, b.n[i], u)) }; };
  const [rock, snow] = [[], []];
  for (let i = 0; i < far.index.count; i += 3) {
    const face = [0, 1, 2].map((j) => corner[far.index.getX(i + j)]);
    const [x, z] = [face[0].p[0] + at[0], face[0].p[2] + at[2]];
    // Nothing is needed under the hillside, or behind the camera.
    if ((x > RIM.x[0] + 30 && x < RIM.x[1] - 30 && z > RIM.z[0] + 30) || z > 150) continue;
    const white = face.filter((c) => c.snow >= 0).length;
    if (white === 0 || white === 3) { (white ? snow : rock).push(...face); continue; }
    const odd = face.findIndex((c) => (c.snow >= 0) === (white === 1));
    const [a, b, c] = [face[odd], face[(odd + 1) % 3], face[(odd + 2) % 3]];
    const [ab, ac] = [meet(a, b), meet(a, c)];
    (white === 1 ? snow : rock).push(a, ab, ac);
    (white === 1 ? rock : snow).push(ab, b, c, ab, c, ac);
  }
  const mountains = k.set('mountains');
  for (const [corners, tone, name] of [[rock, 0.42, 'far rock'], [snow, 0.97, 'snow']]) {
    const geometry = new BufferGeometry();
    geometry.setAttribute('position', new Float32BufferAttribute(corners.flatMap((c) => c.p), 3));
    geometry.setAttribute('normal', new Float32BufferAttribute(corners.flatMap((c) => c.n), 3));
    geometry.computeBoundingBox();
    mountains.mesh({ geometry, at, tone, name });
  }

  // The tarmac is a band laid over the ground. Where the road crosses the far slopes, the stones
  // that were pushed over its edge make a pale line under it, which shows its way from afar.
  const tarmac = k.set('road', { tone: 0.26 });
  strip(k, tarmac, [0, road.length - 1], (s) => [half(s), -half(s)], ({ pos }) => pos.y + 0.05, { name: 'tarmac' });
  strip(k, tarmac, [2, TOP - 170], (s) => [1.1, 2.3, 3.5].map((v) => half(s) + v * small(s)), (_, x, z) => ground(x, z) + 0.3, { tone: 0.72, name: 'spilt stones' }, dropAt);

  // Whitewashed stones along the drop.
  const kerb = [];
  for (let s = TOP - 200; s < TOP - 13; s += 2.4) {
    const on = road.at(s);
    const side = dropAt(on) * (half(s) + 0.45);
    kerb.push({ at: [on.pos.x + side * Math.cos(rad(on.yaw)), on.pos.y + 0.12, on.pos.z - side * Math.sin(rad(on.yaw))], turn: on.yaw });
  }
  tarmac.many('box', { size: [0.26, 0.36, 0.66] }, kerb, { tone: 0.86, name: 'kerb stones' });

  const chance = k.rng('stones');
  const stones = [];
  while (stones.length < 420) {
    const close = stones.length < 170;
    const [x, z] = close ? [-28 + chance() * 56, -11 + chance() * 46] : [-200 + chance() * 200, -250 + chance() * 260];
    const { off } = byRoad(x, z);
    if (off < 3.6 || (Math.hypot((x - 0.5) * 0.8, z + 3) < 9.5 && z < 3)) continue;
    const s = close ? 0.1 + 0.75 * chance() ** 4 : 0.2 + 0.8 * chance() ** 4;
    stones.push({ at: [x, ground(x, z) + 0.12 * s, z], turn: chance() * 360, scale: [s * 1.3, s * 0.75, s] });
  }
  heap(k, k.set('stones', { tone: 0.44 }), stones, { name: 'boulder' });
}

// A bench of flat stones at the edge of the drop, empty until the last shot. Further along the road,
// where only the last shot sees it, a cairn with lines of prayer flags, one of them over the road.
const BENCH = [-4.2, 0, -5.7];
const AWAY = 204; // the way they look from the bench
const CAIRN = [-10.8, 0, -5.2];
function viewpoint(k) {
  const pale = k.set('bench', { tone: 0.68 });
  const seat = pale.part({ at: [BENCH[0], ground(BENCH[0], BENCH[2]), BENCH[2]], turn: AWAY });
  seat.box({ size: [2.2, 0.12, 0.5], at: [0, 0.41, 0], tone: 0.68, name: 'seat' });
  for (const x of [-0.82, 0, 0.82]) seat.box({ size: [0.5, 0.42, 0.42], at: [x, 0.15, 0], tone: 0.56, name: 'bench stone' });
  const cairn = k.set('cairn', { tone: 0.42 });
  const chance = k.rng('cairn');
  const foot = ground(CAIRN[0], CAIRN[2]);
  heap(k, cairn, Array.from({ length: 60 }, (_, i) => {
    const up = (i / 60) ** 1.25;
    const [r, a] = [1.0 * (1 - up) * Math.sqrt(chance()), chance() * 6.283];
    const s = 0.17 + 0.12 * chance();
    return { at: [CAIRN[0] + r * Math.sin(a), foot + 0.1 + 1.2 * up, CAIRN[2] + r * Math.cos(a)], turn: chance() * 360, scale: [s * 1.35, s * 0.7, s] };
  }), { name: 'cairn stones' });
  const pole = [CAIRN[0], foot + 4, CAIRN[2]];
  const other = [-13.6, ground(-13.6, 4.4) + 3.9, 4.4];
  for (const [x, y, z] of [pole, other]) cairn.bar({ from: [x, y - 4.1, z], to: [x, y, z], width: 0.08, tone: 0.3, name: 'pole' });
  const lines = k.set('flags', { tone: 0.8 });
  const flags = [];
  for (const [from, to, sag] of [[pole, other, 0.5], [pole, [-6.9, 0.1, -7.6], 0.2]]) {
    const place = (u) => from.map((v, i) => lerp(v, to[i], u) - (i === 1 ? sag * 4 * u * (1 - u) : 0));
    const count = Math.round(Math.hypot(to[0] - from[0], to[1] - from[1], to[2] - from[2]) / 0.44);
    for (let i = 0; i < count; i += 1) {
      lines.bar({ from: place(i / count), to: place((i + 1) / count), width: 0.018, tone: 0.3, name: 'line' });
      const flag = lines.part({ at: place((i + 0.5) / count), turn: (Math.atan2(to[0] - from[0], to[2] - from[2]) * 180) / Math.PI - 90 });
      const cloth = flag.part();
      cloth.box({ size: [0.3, 0.34, 0.012], at: [0, -0.18, 0], tone: 0.66 + 0.09 * (i % 4), name: 'flag' });
      flags.push(cloth.node);
    }
  }
  return { flags, lines: lines.node };
}

// ---------------------------------------------------------------- the stall

// Open to the road and, on its left, to the valley. Its own +Z faces the road.
const STALL = [2.95, 0, -4.15];
function stallOf(k) {
  const s = k.thing('stall', { tall: 2.45, focus: [0, 1.2, 0] });
  const [wall, joint, wood, tin, glass] = ['#8a5a33', '#6b4426', '#a87445', '#6d4526', '#c39a6e'];
  const chance = k.rng('stall');
  // A wall of flat stones in courses along X or Z, with a plain block behind them to close the gaps.
  const stack = ([x0, x1], z, high, deep, along = 'x') => {
    const put = (from, to, y, tall, thick, colour) => s.box({ size: along === 'x' ? [to - from, tall, thick] : [thick, tall, to - from],
      at: along === 'x' ? [(from + to) / 2, y, z] : [z, y, (from + to) / 2], colour, name: 'wall' });
    put(x0 + 0.02, x1 - 0.02, high / 2, high - 0.02, deep - 0.06, joint);
    const rows = Math.round(high / 0.17);
    for (let row = 0; row < rows; row += 1) {
      for (let x = x0; x < x1 - 0.01;) {
        const long = 0.26 + 0.34 * chance();
        const to = x + long > x1 - 0.2 ? x1 : x + long;
        put(x + 0.008, to - 0.008, ((row + 0.5) * high) / rows, high / rows - 0.018, deep - 0.02 + 0.05 * chance(), ['#8a5a33', '#7d5130', '#96653c'][Math.floor(3 * chance())]);
        x = to;
      }
    }
  };
  stack([-1.65, 2.02], -1.15, 2.02, 0.34);
  stack([-1.0, 0.95], 1.86, 1.95, 0.32, 'z');
  for (const x of [-1.92, 1.86]) s.cylinder({ radius: 0.042, height: 2.2, at: [x, 1.1, 1.12], colour: wood, name: 'post' });
  const roof = s.part({ at: [0, 2.22, 0.05], turn: [3.5, 0, 0] });
  roof.box({ size: [4.5, 0.05, 3.1], colour: tin, name: 'tin roof' });
  for (let x = -2.2; x < 2.25; x += 0.2) roof.box({ size: [0.07, 0.03, 3.12], at: [x, 0.035, 0], colour: '#7c5030', name: 'tin wave' });
  roof.box({ size: [4.4, 0.09, 0.07], at: [0, -0.06, 1.45], colour: wood, name: 'beam' });
  for (let i = 0; i < 9; i += 1) roof.ellipsoid({ radii: [0.16 + 0.07 * chance(), 0.09, 0.13], at: [-1.9 + i * 0.47, 0.1, i % 2 ? 1.1 : -1], turn: chance() * 360, colour: wall, name: 'roof stone' });
  // The counter: a plank on stacked stones, glasses at its near end, jars and the stove further on.
  stack([-1.7, 1.3], 0.95, 0.85, 0.42);
  s.box({ size: [3.15, 0.06, 0.58], at: [-0.2, 0.88, 0.95], colour: wood, name: 'counter' });
  for (const [x, z] of [[-1.68, 1.05], [-1.6, 1.13], [-1.58, 0.98], [-1.5, 1.07]]) s.cylinder({ radius: 0.031, height: 0.09, at: [x, 0.955, z], colour: glass, name: 'empty glass' });
  for (const [x, h] of [[0.25, 0.26], [0.47, 0.2]]) s.cylinder({ radius: 0.085, height: h, at: [x, 0.91 + h / 2, 1.0], colour: glass, name: 'jar' });
  s.box({ size: [0.5, 0.24, 0.42], at: [1.0, 1.03, 0.95], colour: tin, name: 'stove' });
  s.cylinder({ radius: 0.15, height: 0.16, at: [1.0, 1.23, 0.95], colour: joint, name: 'pot' });
  // A shelf of jars on the back wall.
  s.box({ size: [3.2, 0.05, 0.26], at: [0.15, 1.36, -0.86], colour: wood, name: 'shelf' });
  for (let i = 0; i < 12; i += 1) { const h = 0.15 + 0.11 * chance(); s.cylinder({ radius: 0.07, height: h, at: [-1.32 + i * 0.26, 1.385 + h / 2, -0.86], colour: i % 3 ? glass : '#d9b48a', name: 'jar' }); }
  return s.at(STALL, 0);
}

// ---------------------------------------------------------------- the motorbike and its rider

// It faces its own +Z and stands on its own origin, halfway between the wheels.
const [SEAT, HIPS] = [0.79, -0.24];
function bikeOf(k) {
  const b = k.thing('bike', { tall: 1.12, focus: [0, 0.7, 0] });
  const { TorusGeometry } = k.THREE;
  const [dark, metal, bright] = ['#22282a', '#5c6664', '#aab4b2'];
  const wheels = [0.69, -0.69].map((z) => {
    const w = b.part({ at: [0, 0.33, z] });
    w.mesh({ geometry: new TorusGeometry(0.285, 0.045, 10, 28).rotateY(Math.PI / 2), colour: dark, name: 'tyre' });
    w.cylinder({ radius: 0.065, height: 0.13, turn: [0, 0, 90], colour: metal, name: 'hub' });
    for (let a = 0; a < 180; a += 30) w.box({ size: [0.014, 0.54, 0.014], turn: [a, 0, 0], colour: bright, name: 'spoke' });
    return w.node;
  });
  const guard = (z, from, arc) => b.mesh({ geometry: new TorusGeometry(0.365, 0.055, 6, 18, rad(arc)).rotateZ(rad(from)).rotateY(-Math.PI / 2), at: [0, 0.33, z], name: 'mudguard' });
  guard(0.69, 35, 105);
  guard(-0.69, 55, 125);
  b.ellipsoid({ radii: [0.135, 0.125, 0.29], at: [0, 0.86, 0.17], turn: [4, 0, 0], name: 'tank' });
  b.ellipsoid({ radii: [0.15, 0.055, 0.3], at: [0, SEAT - 0.05, -0.26], colour: dark, name: 'seat' });
  b.box({ size: [0.22, 0.3, 0.36], at: [0, 0.4, -0.02], colour: metal, name: 'crankcase' });
  for (let i = 0; i < 5; i += 1) b.box({ size: [0.2, 0.03, 0.2], at: [0, 0.58 + i * 0.045, 0.06], colour: bright, name: 'fin' });
  b.box({ size: [0.26, 0.2, 0.24], at: [0, 0.6, -0.27], name: 'side box' });
  for (const x of [-0.09, 0.09]) {
    b.bar({ from: [x, 0.98, 0.42], to: [x, 0.33, 0.69], width: 0.045, colour: bright, name: 'fork' });
    b.bar({ from: [x * 1.2, 0.72, -0.5], to: [x * 1.2, 0.33, -0.69], width: 0.045, colour: metal, name: 'shock' });
    b.bar({ from: [x, 0.38, -0.1], to: [x, 0.33, -0.69], width: 0.04, colour: dark, name: 'arm' });
  }
  b.bar({ from: [0, 0.9, 0.36], to: [0, 0.35, 0.18], width: 0.05, colour: dark, name: 'down tube' });
  b.cylinder({ radius: 0.1, height: 0.15, at: [0, 0.95, 0.52], turn: [90, 0, 0], colour: dark, name: 'headlight' });
  b.cylinder({ radius: 0.085, height: 0.02, at: [0, 0.95, 0.605], turn: [90, 0, 0], colour: '#e9ecdf', name: 'lens' });
  for (const x of [-1, 1]) {
    b.bar({ from: [0, 1.0, 0.4], to: [x * 0.2, 1.08, 0.36], width: 0.028, colour: bright, name: 'handlebar' });
    b.bar({ from: [x * 0.2, 1.08, 0.36], to: [x * 0.37, 1.05, 0.22], width: 0.036, colour: dark, name: 'grip' });
    b.box({ size: [0.12, 0.03, 0.07], at: [x * 0.22, 0.29, -0.06], colour: dark, name: 'peg' });
  }
  // The long exhaust runs along the bike's right side.
  b.bar({ from: [-0.15, 0.55, 0.16], to: [-0.17, 0.3, 0.12], width: 0.045, colour: bright, name: 'pipe' });
  b.cylinder({ radius: 0.042, height: 1.1, at: [-0.175, 0.33, -0.4], turn: [93, 0, 0], colour: bright, name: 'exhaust' });
  // A canvas bag across the carrier behind the seat.
  b.capsule({ radius: 0.15, height: 0.42, at: [0, 0.93, -0.72], turn: [0, 0, 90], colour: '#6f6247', name: 'bag' });
  b.box({ size: [0.24, 0.04, 0.34], at: [0, 0.77, -0.72], colour: dark, name: 'carrier' });
  return wheels;
}

// The man, with an open-face helmet as a shape of its own that leaves his face free.
function manOf(k) {
  const m = k.person('man', { arms: true, legs: true, build: 1.12 });
  const h = m.h;
  const { SphereGeometry } = k.THREE;
  // Polar angle from the top, and the gap at the front, which is +Z.
  const shell = (from, to, gap) => m.neck.mesh({ geometry: new SphereGeometry(1, 28, 10, rad(90 + gap), rad(360 - 2 * gap), rad(from), rad(to - from)).scale(0.068 * h, 0.08 * h, 0.076 * h),
    at: [0, 0.074 * h, -0.006 * h], colour: '#efe4c4', name: 'helmet' });
  shell(0, 68, 0);
  shell(68, 128, 58);
}

// The old woman: a long robe while she stands, and a headscarf.
function womanOf(k) {
  const o = k.person('woman', { arms: true, legs: true, build: 1.28 });
  const h = o.h;
  const robe = o.trunk.part();
  robe.lathe({ profile: [[0.06 * h, 0.025 * h], [0.125 * h, 0.03 * h], [0.118 * h, 0.2 * h], [0.115 * h, 0.4 * h], [0.112 * h, 0.52 * h], [0.05 * h, 0.6 * h]], flatten: 0.72, name: 'robe' });
  o.neck.ellipsoid({ radii: [0.055 * h, 0.066 * h, 0.058 * h], at: [0, 0.078 * h, -0.014 * h], colour: '#8d1c25', name: 'headscarf' });
  return robe.node;
}

function kettleOf(k) {
  // Its origin is the top of the handle, where the hand is. The spout points along its own +Z.
  const p = k.thing('kettle', { tall: 0.31, focus: [0, -0.2, 0] });
  const { CatmullRomCurve3, TorusGeometry, TubeGeometry, Vector3 } = k.THREE;
  p.lathe({ profile: [[0, -0.31], [0.098, -0.306], [0.112, -0.27], [0.106, -0.215], [0.076, -0.165], [0.052, -0.15], [0, -0.148]], name: 'body' });
  p.lathe({ profile: [[0.056, -0.152], [0.05, -0.138], [0.012, -0.128], [0.016, -0.112], [0, -0.108]], name: 'lid' });
  p.mesh({ geometry: new TubeGeometry(new CatmullRomCurve3([[0, -0.265, 0.085], [0, -0.245, 0.135], [0, -0.18, 0.165], [0, -0.13, 0.215]].map((v) => new Vector3(...v))), 14, 0.0145, 10), name: 'spout' });
  p.mesh({ geometry: new TorusGeometry(0.088, 0.0075, 8, 24, Math.PI).rotateY(Math.PI / 2).scale(1, 1.55, 1), at: [0, -0.145, 0], name: 'handle' });
}
const SPOUT = [0, -0.13, 0.22];

// ---------------------------------------------------------------- moving things

// Put the bike with its rider somewhere: heading, climb and lean in degrees, metres rolled so far.
function mount(w, place, yaw, { climb = 0, lean = 0, rolled = 0, feet = 'pegs', forward = 7 } = {}) {
  w.bike.at(place).turn(yaw, -climb, lean);
  for (const wheel of w.wheels) wheel.rotation.x = rolled / 0.33;
  w.man.at(w.bike.point([0, 0, HIPS]).toArray()).turn(yaw, -climb, lean);
  w.man.sit(SEAT, feet === 'pegs' ? { ahead: 0.16, apart: 0.42, rest: 0.27 } : { ahead: 0.1, apart: 0.66, rest: 0 }).lean(forward);
  for (const [side, x] of [['left', 1], ['right', -1]]) w.man.reach(side, w.bike.point([x * 0.32, 1.08, 0.24]));
}
// Riding up the road, `s` metres along it, on the left as in India.
function climb(w, s) {
  const [a, b, c] = [road.at(s - 1), road.at(s), road.at(s + 1)];
  const turn = ((c.yaw - a.yaw + 540) % 360) - 180;
  const side = 1.05;
  mount(w, [b.pos.x + side * Math.cos(rad(b.yaw)), b.pos.y + 0.05, b.pos.z - side * Math.sin(rad(b.yaw))], b.yaw,
    { climb: (Math.atan2(c.pos.y - a.pos.y, 2) * 180) / Math.PI, lean: -4 * turn, rolled: s });
}
// Where the first shot begins, and where he stops: beside the glass.
const START = TOP - 126;
const STOP = [-0.2, 0.05, -1.5];
// The glass sits in a hand, its middle just past the fingers.
function hold(w, who, side) {
  const hand = w[who].hand(side);
  w.glass.at([hand.x, hand.y - 0.045, hand.z], 0);
}
// Lifting something by a handle on top of it, the elbow goes out to the side. Hanging down, it would
// put the forearm through what the hand is holding.
const OUT = { elbow: [1, 0.05, -0.3] };

export default {
  name: 'high-pass',
  title: 'High pass',
  logline: 'A man rides an old motorbike up an empty road to a high pass, where the old woman at the tea stall heard him long ago and has already poured his glass.',
  size: [1680, 720],
  fps: 24,
  seed: 7,
  draft: { sky: '#8fb0d3', key: [-0.55, 1, 0.5], strength: 0.52, fog: 0.00042 },

  look: {
    medium: 'Photorealistic live-action footage, shot on location at a high pass in the Indian Himalaya',
    light: 'Hard clean noon sun from high above in thin dry air, a deep blue cloudless sky, short black shadows with sharp edges',
    palette: 'Ochre, dun and slate-grey rock, white snow on the summits, deep blue sky, with small strong touches of blue, dark red and bottle green',
    texture: 'Cracked tarmac and sharp gravel, sun-bleached wood, rusted tin, dusty chrome, real skin with pores, sunburn and fine lines, worn wool and canvas, a little dust in the air',
  },
  // One entry for each shot, though three of them are the same pass: every shape that is named here
  // goes into the request of the shot, so only what that shot shows may be named.
  places: {
    road: {
      is: 'a narrow patched tarmac road that climbs a bare, stony Himalayan mountainside high above a deep valley, snow mountains beyond it',
      shapes: 'the smooth dark band is the tarmac road, empty; the pale blocks along its edge are low whitewashed kerb stones above the drop; the grey slopes are bare brown rock and scree; the white parts of the far mountains are snow',
    },
    outlook: { // not "stall": that is the name of a cast member, and its sheet would be taken for the place
      is: 'the bare stony top of a high Himalayan pass where the ground falls away at once into a deep brown valley, a wall of snow mountains beyond',
      shapes: 'the thin dark line with a pale edge that zigzags across the slope in the distance is the road up from the valley, empty; the low pale block outside is a bench of flat stones; the grey ground and slopes are gravel and bare brown rock; the white parts of the far mountains are snow',
    },
    roadside: {
      is: 'the roadside at the bare stony top of a high Himalayan pass, gravel and flat stones, a deep brown valley behind it and a wall of snow mountains beyond',
      shapes: 'the grey ground and slopes are gravel and bare brown rock; the white parts of the far mountains are snow',
    },
    pass: {
      is: 'the bare stony top of a high Himalayan pass, gravel and flat stones, a deep brown valley falling away behind it and a wall of huge snow mountains beyond',
      shapes: 'the smooth dark band is the narrow tarmac road, empty; the thin dark line with a pale edge on the far slope is the same road lower down; the small flat squares on the lines are faded cloth prayer flags; the heap of stones with a pole is a cairn; the low pale block under the two figures is a bench of flat stones; the grey ground and slopes are gravel and bare brown rock; the white parts of the far mountains are snow',
    },
  },
  cast: {
    man: { label: 'the man', class: 'person', colour: '#2457c5', height: 1.76, one: 'one man',
      is: 'a lean Indian man of about thirty with a short black beard and a dusty, sunburnt face, in an old cream-coloured open-face helmet that leaves his whole face free, a faded blue padded jacket, a grey wool scarf, brown trousers and worn leather boots' },
    woman: { label: 'the old woman', class: 'person', colour: '#c0272d', height: 1.52, one: 'one old woman',
      is: 'a small sturdy Himalayan Indian woman of about seventy-five with a deeply lined, sun-browned face, bright narrow eyes and two thin grey plaits, in a dark red wool headscarf and a long dark red wool robe tied with a sash' },
    bike: { label: 'the motorbike', class: 'motorcycle', colour: '#1f7a45', one: 'one motorbike',
      is: 'an old single-cylinder motorbike in chipped dark green, with a round headlight, a plain teardrop tank, spoked wheels, one long dull silver exhaust and one fat round roll of brown canvas strapped crosswise behind the seat, grey with road dust' },
    stall: { label: 'the tea stall', colour: '#8a5a33', still: true, one: 'one tea stall',
      is: 'a small open roadside tea stall of stacked flat stones and sun-bleached wood, with a rusty corrugated tin roof held down by stones, a plank counter, a small blackened stove and a shelf of old glass jars' },
    kettle: { label: 'the kettle', colour: '#e8c81e', still: true, one: 'one kettle', reads: 'the yellow shape in her hand',
      is: 'an old dented yellow enamel kettle, black with soot underneath' },
    // No class: the stall has more glasses, and the checker would count them.
    glass: { label: 'the glass of tea', colour: '#f07f1a', still: true, one: 'one glass of tea', reads: 'the small orange shape',
      is: 'a small thick tea glass with steaming milky brown tea in it' },
  },
  sheets: [
    { id: 'man', of: 'man', kind: 'person' },
    { id: 'woman', of: 'woman', kind: 'person' },
    { id: 'bike', of: 'bike', kind: 'vehicle' },
    { id: 'stall', of: 'stall', kind: 'place' },
  ],
  sound: { bed: 'thin steady wind over stones' },

  build(k) {
    land(k);
    const { flags, lines } = viewpoint(k);
    stallOf(k);
    const wheels = bikeOf(k);
    manOf(k);
    const robe = womanOf(k);
    kettleOf(k);
    k.thing('glass', { tall: 0.09 }).lathe({ profile: [[0, 0], [0.025, 0], [0.033, 0.09], [0, 0.09]], name: 'glass' });
    // The stream from the spout is scenery, so that the glass is not measured as taller than it is.
    const stream = k.set('stream');
    stream.cylinder({ radius: 0.0032, height: 1, at: [0, 0.5, 0], colour: '#c98545', name: 'tea' });
    return { flags, lines, wheels, robe, stream: stream.node };
  },

  // The wind moves the flags all the time.
  act(T, w) {
    w.stream.visible = false;
    w.flags.forEach((flag, i) => { flag.rotation.x = 0.5 + 0.35 * Math.sin(5.1 * T + i * 0.9) + 0.15 * Math.sin(8.3 * T + i * 2.1); });
  },

  shots: [
    {
      id: 'road', name: 'The empty road', seconds: 4, key: 3.2, main: 'man', place: 'road',
      act(t, w) {
        climb(w, START + 9 * t);
        w.man.look(-6, 4 - 9 * ramp(t, 2, 2.8));
        for (const name of ['woman', 'kettle', 'glass', 'stall']) w[name].show(false);
      },
      camera: cam.handheld(cam.ride('man', { ahead: (t) => 5.7 - 0.2 * t, left: -3.5, up: 1.05, lens: 35, x: 0.58, y: 0.325 }), { amount: 0.1 }),
      action: [
        { at: 0, does: 'The man rides his loaded old motorbike up the empty mountain road, sitting easily, the canvas roll behind him shaking with every crack in the tarmac' },
        { at: 2.2, does: 'He lifts his chin and narrows his eyes at the road ahead' },
      ],
      sound: ['the slow heavy thump of an old single-cylinder engine', 'tyres on gritty tarmac'],
      ends: 'the man still climbing, the valley falling away behind him',
    },
    {
      id: 'tea', name: 'She heard him', seconds: 4, key: 2.2, main: 'woman', place: 'outlook',
      act(t, w) {
        w.bike.show(false);
        w.man.show(false);
        w.lines.visible = false; // the flags belong to the last shot; at the edge of this one they look like steps
        w.woman.at([1.75, ground(1.75, -3.8), -3.8], -4).lean(2);
        const heard = ramp(t, 0.25, 0.8);
        w.woman.look(-8 - 42 * heard, 22 - 21 * heard + 11 * ramp(t, 3.4, 3.65) * (1 - ramp(t, 3.65, 3.95)));
        const pour = ramp(t, 1, 1.5) * (1 - ramp(t, 3.1, 3.5));
        w.woman.reachLocal('left', [0.09, 0.985, 0.31]);
        w.woman.reachLocal('right', [-0.035 - 0.03 * (1 - pour), 1.27 + 0.05 * pour, 0.31], OUT);
        hold(w, 'woman', 'left');
        const hand = w.woman.hand('right');
        w.kettle.at([hand.x, hand.y, hand.z]).turn(86, 30 * pour, 0);
        const tip = w.kettle.point(SPOUT);
        const cup = w.glass.position;
        w.stream.visible = pour > 0.85;
        w.stream.position.set(tip.x, cup.y + 0.08, tip.z);
        w.stream.scale.set(1, Math.max(0.01, tip.y - cup.y - 0.08), 1);
      },
      camera: cam.aim(cam.between(
        cam.still({ pos: [3.05, 1.42, -2.06], look: [1.75, 1.2, -3.8], lens: 39 }),
        cam.still({ pos: [2.9, 1.42, -2.27], look: [1.75, 1.2, -3.8], lens: 39 })), 'woman', { x: 0.66, y: 0.2 }),
      action: [
        { at: 0, does: 'The old woman stands in the shade of her tea stall with the kettle in one hand and an empty glass in the other. Her head comes up and she looks away down the empty road' },
        { at: 1, does: 'Her eyes stay on the empty road while she pours the tea in one thin steady stream and the glass slowly fills up, without looking at it and without spilling a drop' },
        { at: 3.2, does: 'She tips the kettle upright and gives one small nod' },
      ],
      sound: ['very far off, the faint slow thump of an engine', 'tea running into a small glass'],
      ends: 'the full glass in her hand, her eyes still on the empty road',
    },
    {
      id: 'late', name: 'You are late', seconds: 5, key: 2.5, main: 'man', place: 'roadside',
      act(t, w) {
        w.kettle.show(false);
        // He rolls the last three metres and stops at the glass.
        const left = distance(1.7, [[0, 3.6], [1.7, 0]]) - distance(t, [[0, 3.6], [1.7, 0], [6, 0]]);
        const [take, back, drop] = [ramp(t, 2, 2.75), ramp(t, 3.1, 4.1), ramp(t, 3, 3.7)];
        mount(w, [STOP[0] - left, STOP[1], STOP[2]], 90, { rolled: -left, feet: t > 1.2 ? 'ground' : 'pegs', forward: 6 - 4 * ramp(t, 1.4, 1.9) + 7 * take * (1 - back) });
        w.woman.at([0.74, 0.04, -2.05], -68).lean(9 - 6 * drop).lookAt(w.man);
        // First at the glass, then at her. His head stops short of her and his eyes do the rest, so that
        // we keep his face.
        w.man.look(13 * ramp(t, 1.5, 2), 3 + 17 * ramp(t, 1.4, 1.8) * (1 - ramp(t, 2, 2.4)));
        const offer = [0.12, 1.25, -1.72];
        const own = w.woman.hand('right');
        w.woman.reach('right', own.clone().lerp(new own.constructor(...offer), 1 - drop));
        w.man.reach('left', w.man.hand('left').lerp(w.bike.point([0.2, 0.84, 0]), ramp(t, 1.6, 2.2))); // from the grip to his thigh, so that only one arm is stretched out
        const bar = w.man.hand('right');
        const cup = new bar.constructor(...offer).lerp(new bar.constructor(-0.08, 1.27, -1.42), back);
        w.man.reach('right', bar.lerp(cup, take));
        const at = t < 2.95 ? w.woman.hand('right') : w.man.hand('right');
        w.glass.at([at.x, at.y - 0.05, at.z], 0);
      },
      camera: cam.still({ pos: [1.13, 1.36, 1.95], look: [0.13, 1.28, -1.75], lens: 40 }),
      action: [
        { at: 0, does: 'The old woman already stands at the roadside with her arm stretched out and a full glass of tea at the end of it. The man rolls up on his motorbike and stops exactly at the glass' },
        { at: 1.8, does: 'He looks at the glass, then at her, his mouth a little open, and reaches for it' },
        { at: 2.9, does: 'She lets him have it and looks him up and down without a smile, and he does not take his eyes off her' },
      ],
      says: [{ who: 'woman', line: 'देर कर दी, बेटा।', language: 'Hindi', at: 3, to: 4.5, manner: 'drily, quite calm, as if they had an appointment' }],
      sound: ['the engine rolls up, coughs once and dies', 'gravel under boots'],
      ends: 'the man with the glass in his hand, still looking at her',
    },
    {
      id: 'two', name: 'Two at the top', seconds: 4, key: 3.6, main: 'man', place: 'pass',
      act(t, w) {
        w.kettle.show(false);
        w.glass.show(false); // too small to be seen from here
        mount(w, STOP, 90, { lean: -9 });
        const seat = (along) => { const x = BENCH[0] + along * Math.cos(rad(AWAY)); const z = BENCH[2] - along * Math.sin(rad(AWAY)); return [x, ground(BENCH[0], BENCH[2]), z]; };
        w.man.at(seat(0.5), AWAY).sit(0.47, { ahead: 0.4 }).lean(3);
        w.woman.at(seat(-0.45), AWAY + 4).sit(0.47, { ahead: 0.35 }).lean(4);
        w.robe.visible = false;
        w.man.reachLocal('left', [0.16, 0.9, 0.3]);
        const drink = ramp(t, 1.6, 2.5);
        w.man.look(0, 4 - 12 * drink);
        w.man.reachLocal('right', [-0.12 + 0.06 * drink, 0.98 + 0.56 * drink, 0.28 - 0.08 * drink], OUT);
      },
      camera: cam.between(
        cam.still({ pos: [6, 2.5, 9], look: [-4.4, 2.6, -8], lens: 28 }),
        cam.still({ pos: [10, 5.4, 18], look: [-4.4, 4.2, -8], lens: 28 })),
      action: [
        { at: 0, does: 'The man and the old woman sit side by side on the stone bench at the edge of the pass, seen from behind, very small, looking out over the valley at the mountains. The motorbike leans on its stand by the road. Neither of them says a word' },
        { at: 1.6, does: 'He lifts his glass and drinks, one elbow in the air' },
      ],
      sound: ['prayer flags snapping in the wind'],
      ends: 'the two of them side by side, tiny under the snow mountains',
      // The glass is too small for the draft to show, and should be in his hand in the film.
      allow: ['named but not seen'],
    },
  ],
};
