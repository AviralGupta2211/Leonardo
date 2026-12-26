// Remembers which version of a shot every drawn file shows. Drawing is slow, so shots are drawn again
// one at a time while the film file goes on changing. Without this an old clip could go to a video
// model with a new request, or a film could be joined from old and new shots.
import { createHash } from 'node:crypto';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import * as THREE from 'three';
import { collect, visible } from '../kit/measure.js';

const forms = new WeakMap();
const formOf = (geometry) => {
  if (!forms.has(geometry)) {
    const { array } = geometry.attributes.position;
    forms.set(geometry, createHash('md5').update(new Uint8Array(array.buffer, array.byteOffset, array.byteLength)).digest('hex'));
  }
  return forms.get(geometry);
};

// A short code for all that a shot shows: its length and light, and the shape, place and colour of
// everything in view, its tail included. Two versions of a film that draw a shot alike agree on it.
export function codeOf(stage, shot) {
  const { film: { width, height, fps, draft }, camera } = stage;
  const sum = createHash('sha256').update(JSON.stringify([width, height, fps, draft, shot.frames, shot.tail, stage.things.map((t) => t.name)]));
  const meshes = collect(stage.scene);
  const sight = new THREE.Frustum();
  for (let i = 0; i < shot.frames + shot.tail; i += 1) {
    stage.at(shot, i / fps);
    sight.setFromProjectionMatrix(new THREE.Matrix4().multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse));
    const at = ({ elements }) => elements.map((v) => Math.round(1e4 * v)).join();
    sum.update(`${at(camera.matrixWorld)};${at(camera.projectionMatrix)}`);
    for (const mesh of meshes) if (visible(mesh) && (draft.shadow || sight.intersectsObject(mesh))) sum.update(`${formOf(mesh.geometry)}${mesh.material.color.getHexString()}${at(mesh.matrixWorld)}`);
  }
  return sum.digest('hex').slice(0, 12);
}

const file = (out) => join(out, 'shots/drawn.json');
const read = (out) => { try { return JSON.parse(readFileSync(file(out), 'utf8')); } catch { return {}; } };

// Note that a shot is drawn as `code` says, or, without a code, that its files are no longer whole.
export function note(out, index, code) {
  const all = read(out);
  if (code) all[index] = code; else delete all[index];
  mkdirSync(join(out, 'shots'), { recursive: true });
  writeFileSync(file(out), `${JSON.stringify(all, null, 1)}\n`);
}

// The shots whose files are missing or show an older version of the film.
export function outdated(out, facts) {
  const all = read(out);
  return facts.filter((f) => all[f.index] !== f.code).map((f) => f.index);
}
