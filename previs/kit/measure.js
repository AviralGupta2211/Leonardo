// Where everything is in the frame, worked out from the shapes themselves.
import * as THREE from 'three';
import { deg } from './ease.js';

const { Vector3 } = THREE;
const round = (x, n = 5) => (Number.isFinite(x) ? Number(x.toFixed(n)) : x);

// A small set of points that spans a mesh: every vertex of a simple shape, a fair sample of a big one.
const samples = new WeakMap();
function pointsOf(geometry) {
  if (!samples.has(geometry)) {
    const p = geometry.attributes.position;
    const every = Math.max(1, Math.floor(p.count / 400));
    const list = [];
    for (let i = 0; i < p.count; i += every) list.push(new Vector3().fromBufferAttribute(p, i));
    geometry.computeBoundingBox();
    if (every > 1) {
      const { min, max } = geometry.boundingBox;
      for (const x of [min.x, max.x]) for (const y of [min.y, max.y]) for (const z of [min.z, max.z]) list.push(new Vector3(x, y, z));
    }
    samples.set(geometry, list);
  }
  return samples.get(geometry);
}

export const visible = (node) => { for (let n = node; n; n = n.parent) if (!n.visible) return false; return true; };

// The box around some meshes as fractions of the frame, whether or not it fits inside it.
function boxOf(meshes, camera) {
  const near = camera.near;
  const box = [Infinity, Infinity, -Infinity, -Infinity];
  const view = new THREE.Matrix4();
  const p = new Vector3();
  let seen = 0;
  let depth = 0;
  for (const mesh of meshes) {
    if (!visible(mesh)) continue;
    view.multiplyMatrices(camera.matrixWorldInverse, mesh.matrixWorld);
    for (const point of pointsOf(mesh.geometry)) {
      p.copy(point).applyMatrix4(view);
      if (p.z > -near) continue;
      depth -= p.z;
      seen += 1;
      p.applyMatrix4(camera.projectionMatrix);
      const x = (p.x + 1) / 2;
      const y = (1 - p.y) / 2;
      box[0] = Math.min(box[0], x); box[1] = Math.min(box[1], y);
      box[2] = Math.max(box[2], x); box[3] = Math.max(box[3], y);
    }
  }
  return seen ? { box: box.map((v) => round(v)), depth: depth / seen } : null;
}

// The names of the scenery with something in the frame, whether or not something else hides it.
export function sceneryIn(stage) {
  const { camera } = stage;
  const { planes } = new THREE.Frustum().setFromProjectionMatrix(new THREE.Matrix4().multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse));
  const here = (mesh) => {
    if (!visible(mesh)) return false;
    const back = mesh.matrixWorld.clone().invert();
    const sides = planes.map((plane) => plane.clone().applyMatrix4(back));
    const { index, attributes: { position } } = mesh.geometry;
    const p = position.array;
    // A triangle is out of the picture when all of it lies beyond one side of the view.
    const beyond = ({ normal: { x, y, z }, constant }, corners) => corners.every((v) => p[3 * v] * x + p[3 * v + 1] * y + p[3 * v + 2] * z + constant < 0);
    for (let i = 0; i < (index?.count ?? position.count); i += 3) {
      const corners = index ? [index.array[i], index.array[i + 1], index.array[i + 2]] : [i, i + 1, i + 2];
      if (!sides.some((side) => beyond(side, corners))) return true;
    }
    return false;
  };
  return [...new Set(stage.sets.filter((set) => (set.meshes ??= collect(set.node)).some(here)).map((set) => set.node.name))];
}

const inside = (b) => b && b[0] < 1 && b[2] > 0 && b[1] < 1 && b[3] > 0;

// One record for each named thing that is at least partly in the frame, plus the camera.
export function measure(stage, { shot, t, story, pose }, n) {
  const { camera, sensor } = stage;
  const dir = pose.look.clone().sub(pose.pos);
  const objects = {};
  for (const thing of stage.things) {
    const meshes = thing.meshes ??= collect(thing.node);
    const whole = boxOf(meshes, camera);
    if (!whole || !inside(whole.box)) continue;
    const b = whole.box;
    const cut = [Math.max(0, b[0]), Math.max(0, b[1]), Math.min(1, b[2]), Math.min(1, b[3])];
    const middle = thing.middle().applyMatrix4(camera.matrixWorldInverse);
    const record = { area: round((cut[2] - cut[0]) * (cut[3] - cut[1])), box: cut.map((v) => round(v)), full: b,
      depth: round(-middle.z, 3), facing: round(facing(thing, camera), 1), pos: thing.ground().toArray().map((v) => round(v, 4)) };
    if (thing.skull) record.head = boxOf([thing.skull], camera)?.box;
    objects[thing.name] = record;
  }
  return { frame: n, shot: shot.index, local: n - shot.start, story: round(story),
    cam: { pos: pose.pos.toArray().map((v) => round(v, 4)), target: pose.look.toArray().map((v) => round(v, 4)),
      focal_mm: round(pose.lens, 3), roll: round(pose.roll ?? 0, 3), hfov: round(deg(2 * Math.atan(sensor.w / (2 * pose.lens))), 3),
      pitch: round(deg(Math.asin(dir.y / dir.length())), 3) },
    objects };
}

export function collect(node) {
  const meshes = [];
  node.traverse((child) => { if (child.isMesh) meshes.push(child); });
  return meshes;
}

// 0 facing the camera, 90 facing the right of the frame, -90 the left, 180 seen from behind.
export function facing(thing, camera) {
  const yaw = (thing.heading() * Math.PI) / 180;
  const to = camera.position.clone().sub(thing.middle());
  const toCamera = Math.atan2(to.x, to.z);
  // Seen from the camera, turning towards +yaw from "straight at us" moves to the right of frame.
  return ((((deg(yaw - toCamera) + 180) % 360) + 360) % 360) - 180;
}
