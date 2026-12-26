// Writes the scene as plain data, so a renderer that does not run JavaScript can play it.
import * as THREE from 'three';
import { collect } from '../kit/measure.js';

const { Matrix4, Quaternion, Vector3 } = THREE;
const list = (v, n) => v.toArray().slice(0, n).map((x) => Number(x.toFixed(5)));

// Keep the fewest keys that stay within `limit` of every sample. `far(i, a, b)` says how far
// sample i is from the straight line between samples a and b.
function thin(count, far, limit) {
  const keep = new Set([0, count - 1]);
  const split = (a, b) => {
    let worst = -1;
    let most = limit;
    for (let i = a + 1; i < b; i += 1) { const d = far(i, a, b); if (d > most) { most = d; worst = i; } }
    if (worst > 0) { keep.add(worst); split(a, worst); split(worst, b); }
  };
  split(0, count - 1);
  return [...keep].sort((x, y) => x - y);
}

const still = (samples, same) => samples.every((s) => same(s, samples[0]));

function trackOf(shot, samples) {
  const lerped = (i, a, b) => (i - a) / (b - a);
  const p = new Vector3();
  const q = new Quaternion();
  // 2 mm and 0.1 degrees, both scaled to a limit of 1.
  const far = (i, a, b) => {
    const u = lerped(i, a, b);
    const s = samples[i];
    return Math.max(p.copy(samples[a].pos).lerp(samples[b].pos, u).distanceTo(s.pos) / 0.002,
      q.copy(samples[a].quat).slerp(samples[b].quat, u).angleTo(s.quat) / 0.00175,
      p.copy(samples[a].scale).lerp(samples[b].scale, u).distanceTo(s.scale) / 0.002,
      samples[i].visible === samples[a].visible ? 0 : 2);
  };
  let keys = thin(samples.length, far, 1);
  if (still(samples, (x, y) => x.pos.distanceTo(y.pos) < 1e-5 && x.quat.angleTo(y.quat) < 1e-4 && x.scale.distanceTo(y.scale) < 1e-5 && x.visible === y.visible)) keys = [0];
  return { shot: shot.index, frames: keys, pos: keys.map((i) => list(samples[i].pos, 3)), quat: keys.map((i) => list(samples[i].quat, 4)),
    scale: keys.map((i) => list(samples[i].scale, 3)), visible: keys.map((i) => samples[i].visible) };
}

export function planOf(stage) {
  const { film, scene, things, sensor } = stage;
  const meshes = {};
  const names = new Map();
  const objects = [];
  const parts = collect(scene);
  const groups = [...things.map((t) => [t.name, t.node]), ...stage.sets.map((s, i) => [`${s.node.name}-${i + 1}`, s.node])];
  for (const mesh of parts) {
    let top = mesh;
    while (top.parent && top.parent !== scene) top = top.parent;
    const group = groups.find(([, node]) => node === top)?.[0] ?? 'set';
    const base = `${group}/${mesh.name || 'part'}`;
    const count = names.get(base) ?? 0;
    names.set(base, count + 1);
    const name = count ? `${base}-${count + 1}` : base;
    let shape = mesh.userData.shape ?? { type: 'mesh' };
    if (shape.type === 'mesh') {
      const g = mesh.geometry;
      const round = (a) => Array.from(a, (v) => Number(v.toFixed(4)));
      meshes[name] = { positions: round(g.attributes.position.array), indices: g.index ? Array.from(g.index.array) : Array.from({ length: g.attributes.position.count }, (_, i) => i) };
      shape = { type: 'mesh', mesh: name };
    }
    objects.push({ mesh, entry: { name, of: things.some((t) => t.name === group) ? group : null, colour: `#${mesh.material.color.getHexString()}`, shape, tracks: [] } });
  }
  const shots = film.shots.map((shot) => {
    const samples = objects.map(() => []);
    const cams = [];
    for (let i = 0; i < shot.frames; i += 1) {
      const { pose } = stage.at(shot, i / film.fps);
      cams.push({ pos: pose.pos.clone(), target: pose.look.clone(), lens: pose.lens, roll: pose.roll ?? 0 });
      objects.forEach(({ mesh }, k) => {
        const s = { pos: new Vector3(), quat: new Quaternion(), scale: new Vector3(), visible: true };
        new Matrix4().copy(mesh.matrixWorld).decompose(s.pos, s.quat, s.scale);
        for (let n = mesh; n; n = n.parent) s.visible &&= n.visible;
        samples[k].push(s);
      });
    }
    objects.forEach(({ entry }, k) => entry.tracks.push(trackOf(shot, samples[k])));
    const p = new Vector3();
    const keys = thin(cams.length, (i, a, b) => {
      const u = (i - a) / (b - a);
      const reach = Math.max(1, cams[i].target.distanceTo(cams[i].pos));
      return Math.max(p.copy(cams[a].pos).lerp(cams[b].pos, u).distanceTo(cams[i].pos) / 0.002, p.copy(cams[a].target).lerp(cams[b].target, u).distanceTo(cams[i].target) / (0.001 * reach),
        Math.abs(cams[a].lens + (cams[b].lens - cams[a].lens) * u - cams[i].lens) / 0.05, Math.abs(cams[a].roll + (cams[b].roll - cams[a].roll) * u - cams[i].roll) / 0.05);
    }, 1);
    return { index: shot.index, id: shot.id, start: shot.start, frames: shot.frames,
      camera: { frames: keys, pos: keys.map((i) => list(cams[i].pos, 3)), target: keys.map((i) => list(cams[i].target, 3)),
        focal_mm: keys.map((i) => Number(cams[i].lens.toFixed(3))), roll: keys.map((i) => Number(cams[i].roll.toFixed(4))) } };
  });
  return { format: 'previs-plan/1', name: film.name, fps: film.fps, width: film.width, height: film.height,
    sensor_mm: [sensor.w, Number(sensor.h.toFixed(4))], shots, objects: objects.map((o) => o.entry), meshes };
}
