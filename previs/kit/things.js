// What stands in a draft: scenery, props and figures, made of plain shapes.
//
// A video model reads a draft by its shapes and colours, so each named thing gets one flat colour
// and scenery stays grey. Figures show which way they face and have no arms or legs unless asked,
// because models copy stiff limbs but walk a plain figure naturally
// (research/08-threejs-drafts-and-practice.md).
import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { clamp, deg, lerp, only, rad } from './ease.js';
import { loops, medley } from './capture.js';

const { Vector3, Quaternion } = THREE;
const HEAD = 0.134; // the share of a person's height that is head
const finiteAngle = (degrees) => Number.isFinite(degrees) && Number.isFinite(rad(degrees));
const grey = (tone) => new THREE.Color().setRGB(tone, tone, tone, THREE.SRGBColorSpace);
const vector = (point) => (Array.isArray(point) ? new Vector3(...point) : point.clone());
const euler = (turn) => {
  const [x, y, z] = Array.isArray(turn) ? turn : [0, turn ?? 0, 0];
  return new THREE.Euler(rad(x), rad(y), rad(z), 'YXZ');
};

// The shapes a draft can hold. Each is centred on its own origin, as in FORMATS.md.
const GEOMETRY = {
  box: ({ size }) => new THREE.BoxGeometry(...size),
  sphere: ({ radius, fine = 20 }) => new THREE.SphereGeometry(radius, fine, Math.round(0.7 * fine)),
  ellipsoid: ({ radii, fine = 20 }) => new THREE.SphereGeometry(1, fine, Math.round(0.7 * fine)).scale(...radii),
  capsule: ({ radius, height }) => new THREE.CapsuleGeometry(radius, height, 6, 16),
  cylinder: ({ radius, height }) => new THREE.CylinderGeometry(radius, radius, height, 20),
  cone: ({ radius, height }) => new THREE.ConeGeometry(radius, height, 16),
};

function geometryOf(type, sizes) {
  const lacks = Object.keys(sizes).find((name) => name !== 'fine' && ![sizes[name]].flat().every(Number.isFinite));
  if (lacks) throw new Error(`a ${type} needs ${lacks}, in metres`);
  return GEOMETRY[type](sizes);
}

// A group of shapes. Every method adds a shape and returns its mesh. Options they share:
// `at` [x, y, z], `turn` degrees about Y or [x, y, z], `colour` or a grey `tone` from 0 to 1.
export class Assembly {
  constructor(stage, node, colour) {
    this.stage = stage;
    this.node = node;
    this.colour = colour;
    this.count = 0;
  }

  paint({ colour, tone }) { return colour ? new THREE.Color(colour) : tone === undefined ? new THREE.Color(this.colour) : grey(tone); }

  put(geometry, shape, options = {}) {
    only(`a ${shape.type}`, options, ['at', 'turn', 'colour', 'tone', 'name']);
    const { at = [0, 0, 0], turn, name } = options;
    const mesh = new THREE.Mesh(geometry, this.stage.material(this.paint(options)));
    mesh.position.set(...at);
    mesh.quaternion.setFromEuler(euler(turn));
    this.count += 1;
    mesh.name = name ?? `${shape.type}-${this.count}`;
    mesh.userData.shape = shape;
    this.node.add(mesh);
    return mesh;
  }

  shape(type, sizes, options) { return this.put(geometryOf(type, sizes), { type, ...sizes }, options); }
  box({ size, ...rest }) { return this.shape('box', { size }, rest); }
  sphere({ radius, fine, ...rest }) { return this.shape('sphere', { radius, fine }, rest); }
  ellipsoid({ radii, fine, ...rest }) { return this.shape('ellipsoid', { radii, fine }, rest); }
  capsule({ radius, height, ...rest }) { return this.shape('capsule', { radius, height }, rest); }
  cylinder({ radius, height, ...rest }) { return this.shape('cylinder', { radius, height }, rest); }
  cone({ radius, height, ...rest }) { return this.shape('cone', { radius, height }, rest); }
  mesh({ geometry, ...rest }) { return this.put(geometry, { type: 'mesh' }, rest); }

  // A bar of any section between two points, such as a rail, a beam or a rope.
  bar({ from, to, width = 0.1, depth = width, ...rest }) {
    only('a bar', rest, ['colour', 'tone', 'name']); // its two ends say where it is
    const a = new Vector3(...from);
    const b = new Vector3(...to);
    const mesh = this.box({ size: [width, depth, a.distanceTo(b)], ...rest });
    mesh.position.copy(a).lerp(b, 0.5);
    const dir = b.sub(a);
    mesh.quaternion.setFromEuler(new THREE.Euler(-Math.asin(clamp(dir.y / dir.length(), -1, 1)),
      Math.atan2(dir.x, dir.z), 0, 'YXZ'));
    return mesh;
  }

  // Many copies of one shape as a single mesh: sleepers, trees, windows. `places` is a list of
  // { at, turn, scale }.
  many(type, sizes, places, options) {
    const one = geometryOf(type, { fine: 9, ...sizes }); // hundreds of smooth spheres would slow every check
    const copies = places.map((place) => {
      only(`a copy of the ${type}`, place, ['at', 'turn', 'scale']);
      const { at, turn, scale = 1 } = place;
      const s = Array.isArray(scale) ? scale : [scale, scale, scale];
      return one.clone().applyMatrix4(new THREE.Matrix4().compose(new Vector3(...at),
        new Quaternion().setFromEuler(euler(turn)), new Vector3(...s)));
    });
    return this.mesh({ geometry: mergeGeometries(copies), ...options });
  }

  // A round shape turned about Y from a profile [[radius, height], ...], bottom to top.
  lathe({ profile, flatten = 1, ...rest }) {
    const geometry = new THREE.LatheGeometry(profile.map(([r, y]) => new THREE.Vector2(r, y)), 20);
    return this.mesh({ geometry: geometry.scale(1, 1, flatten), ...rest });
  }

  // Ground whose height is a function of place: height(x, z) in metres.
  terrain({ width, depth, height, cells = 60, at = [0, 0, 0], ...rest }) {
    const geometry = new THREE.PlaneGeometry(width, depth, cells, Math.max(1, Math.round((cells * depth) / width)));
    geometry.rotateX(-Math.PI / 2);
    const p = geometry.attributes.position;
    for (let i = 0; i < p.count; i += 1) p.setY(i, height(p.getX(i) + at[0], p.getZ(i) + at[2]));
    geometry.computeVertexNormals();
    return this.mesh({ geometry, at, ...rest });
  }

  // A road, a river or a footpath: a flat band along a `way` made with path(), `lift` metres above it.
  ribbon({ way, width = 3, from = 0, to = way.length, step = 1, lift = 0.04, ...rest }) {
    const points = [];
    const faces = [];
    const count = Math.max(1, Math.ceil((to - from) / step));
    for (let i = 0; i <= count; i += 1) {
      const { pos, yaw } = way.at(from + ((to - from) * i) / count);
      const [x, z] = [(width / 2) * Math.cos(rad(yaw)), (-width / 2) * Math.sin(rad(yaw))]; // to the left of somebody who walks it
      points.push(pos.x + x, pos.y + lift, pos.z + z, pos.x - x, pos.y + lift, pos.z - z);
      if (i > 0) { const n = 2 * i; faces.push(n - 2, n - 1, n, n - 1, n + 1, n); }
    }
    const geometry = new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(points, 3)).setIndex(faces);
    geometry.computeVertexNormals();
    return this.mesh({ geometry, ...rest });
  }

  // A part that moves on its own, such as a door or a lamp: a group inside this one.
  part(options = {}) {
    only('a part', options, ['at', 'turn', 'colour', 'tone', 'name']);
    const { at = [0, 0, 0], turn, name = '' } = options;
    const node = new THREE.Group();
    node.name = name;
    node.position.set(...at);
    node.quaternion.setFromEuler(euler(turn));
    this.node.add(node);
    return new Assembly(this.stage, node, this.paint(options));
  }
}

// Anything with a name: it has a colour of its own, it is measured in every frame, and the camera
// and the prompt can refer to it.
export class Thing extends Assembly {
  constructor(stage, name, colour, options = {}) {
    only(`the thing "${name}"`, options, ['tall', 'focus', 'front']);
    const { tall = 1, focus, front = 0 } = options;
    const node = new THREE.Group();
    node.name = name;
    super(stage, node, colour);
    this.name = name;
    this.tall = tall; // metres, used for framing and for the text
    this.focusAt = focus ?? [0, tall / 2, 0]; // the point a camera looks at, in its own space
    this.front = front; // degrees between its own +Z and the way it faces
  }

  get position() { return this.node.position; }

  // Stand at a place. `yaw` is degrees: 0 faces +Z, 90 faces +X.
  at([x, y, z], yaw) {
    this.node.position.set(x, y, z);
    if (yaw !== undefined) this.node.rotation.set(0, rad(yaw), 0);
    return this;
  }

  turn(yaw, pitch = 0, roll = 0) {
    this.node.rotation.set(rad(pitch), rad(yaw), rad(roll), 'YXZ');
    return this;
  }

  // Follow a path (see path below) so that `s` metres of it lie behind.
  along(path, s) {
    const { pos, yaw } = path.at(s);
    return this.at(pos.toArray(), yaw);
  }

  show(visible = true) { this.node.visible = visible; return this; }

  point(local) { this.node.updateWorldMatrix(true, false); return new Vector3(...local).applyMatrix4(this.node.matrixWorld); }
  focus() { return this.point(this.focusAt); }
  middle() { return this.point([0, this.tall / 2, 0]); }
  ground() { return this.point([0, 0, 0]); }
  heading() {
    const dir = new Vector3(0, 0, 1).applyQuaternion(this.node.getWorldQuaternion(new Quaternion()));
    return deg(Math.atan2(dir.x, dir.z)) + this.front;
  }
  // The way the body points, which is what a camera is placed against. A figure's heading() is the
  // way it looks, so turning a head does not swing the camera round.
  body() { return Thing.prototype.heading.call(this); }
  get headHeight() { return HEAD * this.tall; }
  reset() {}
}

// Project a hint onto the plane normal to the axis. A double cross keeps the result
// perpendicular even for nearly parallel inputs. A parallel hint leaves the roll unspecified.
function perpendicular(axis, hint) {
  const normal = new Vector3().crossVectors(axis, hint);
  if (normal.lengthSq() <= Number.EPSILON * hint.lengthSq()) {
    if (Math.abs(axis.y) < 0.9) normal.set(0, 1, 0);
    else normal.set(0, 0, 1);
  }
  return normal.cross(axis).normalize();
}

// A person about `height` metres tall. Without options: a coat-like body, a head and a dark visor
// that shows where they look. `arms` and `legs` add limbs: sitting needs legs.
export class Person extends Thing {
  constructor(stage, name, colour, options = {}) {
    only(`the person "${name}"`, options, [
      'height', 'build', 'captured', 'arms', 'legs', 'head', 'visor', 'hat',
    ]);
    const {
      height = 1.7, build = 1, captured = false, arms = captured, legs = captured,
      head, visor = '#20242a', hat,
    } = options;
    const sides = arms === true ? ['left', 'right'] : arms ? [arms].flat() : [];
    if (captured) {
      if (!legs || sides.length !== 2 || !sides.includes('left') || !sides.includes('right')) {
        throw new Error(`${name} needs both arms and legs for captured movement`);
      }
      if (!Number.isFinite(height) || height <= 0) {
        throw new Error(`${name} needs a positive finite height for captured movement`);
      }
    }
    super(stage, name, colour, { tall: height, focus: [0, 0.935 * height, 0] });
    const h = height;
    this.h = h;
    this.trunk = this.part();
    const low = legs ? [[0.075, 0.44], [0.092, 0.5]] : [[0.058, 0], [0.066, 0.06], [0.07, 0.29], [0.092, 0.5]];
    const profile = [[0, legs ? 0.44 : 0], ...low, [0.084, 0.62], [0.112, 0.77], [0.103, 0.815], [0.05, 0.84], [0.036, 0.875], [0, 0.876]];
    const outline = new THREE.SplineCurve(profile.map(([r, y]) => new THREE.Vector2(r * h * (y < 0.83 ? build : 1), y * h)));
    this.trunk.lathe({ profile: outline.getPoints(44).map((p) => [Math.max(0, p.x), p.y]), flatten: 0.64, name: 'body' });
    this.neck = this.trunk.part({ at: [0, 0.87 * h, 0] });
    const tint = head ?? colour;
    this.skull = this.neck.ellipsoid({ radii: [0.048 * h, 0.067 * h, 0.057 * h], at: [0, 0.065 * h, 0], colour: tint, name: 'head' });
    this.neck.box({ size: [0.078 * h, 0.022 * h, 0.03 * h], at: [0, 0.07 * h, 0.044 * h], colour: visor, name: 'visor' });
    if (hat) {
      this.neck.cylinder({ radius: 0.082 * h, height: 0.012 * h, at: [0, 0.112 * h, 0], colour: hat, name: 'brim' });
      this.neck.cylinder({ radius: 0.054 * h, height: 0.05 * h, at: [0, 0.138 * h, 0], colour: hat, name: 'crown' });
    }
    this.limbs = {};
    for (const side of sides) this.limbs[side] = this.limb(0.175 * h, 0.2 * h, 0.024 * h * build);
    if (legs) {
      this.legs = ['left', 'right'].map(() => this.limb(0.24 * h, 0.255 * h, 0.036 * h * build, 0.026 * h));
      this.stride = 0.82 * h;
      this.legged = true;
    }
    if (captured) {
      this.feet = ['left', 'right'].map(() => this.trunk.box({
        size: [0.05 * h, 0.036 * h, 0.13 * h], name: 'foot',
      }));
    }
    this.reset();
  }

  limb(upper, lower, thick, thin = thick * 0.85) {
    return { upper, lower,
      a: this.trunk.capsule({ radius: thick, height: upper - thick, name: 'upper' }),
      b: this.trunk.capsule({ radius: thin, height: lower - thin, name: 'lower' }) };
  }

  get headHeight() { return HEAD * this.h; }
  middle() {
    if (this.capture) return this.point(this.capture.hips.toArray());
    return this.point([0, this.seated ? this.seated.hips : this.tall / 2, 0]);
  }
  focus() { this.neck.node.updateWorldMatrix(true, false); return new Vector3(0, 0.07 * this.h, 0).applyMatrix4(this.neck.node.matrixWorld); }
  // The way they look, which is the body's heading plus the turn of the head.
  heading() {
    const dir = new Vector3(0, 0, 1).applyQuaternion(this.neck.node.getWorldQuaternion(new Quaternion()));
    return deg(Math.atan2(dir.x, dir.z));
  }

  reset() {
    this.seated = null;
    this.capture = null;
    for (const foot of this.feet ?? []) {
      foot.visible = false;
      foot.position.set(0, 0, 0);
      foot.quaternion.identity();
    }
    this.trunk.node.position.set(0, 0, 0);
    this.trunk.node.rotation.set(0, 0, 0);
    this.neck.node.rotation.set(0, 0, 0);
    for (const side of Object.keys(this.limbs)) this.reachLocal(side, new Vector3((side === 'left' ? 1 : -1) * 0.15 * this.h, 0.47 * this.h, 0.03 * this.h));
    if (this.legged) this.legs.forEach((leg, i) => this.stand(leg, i, 0, 0));
  }

  lean(forward, side = 0) {
    if (!finiteAngle(forward) || !finiteAngle(side)) {
      throw new Error('lean needs finite angles in degrees and radians');
    }
    const trunk = this.trunk.node;
    if (this.capture) {
      // Apply the requested tilt to the original spine each time. Counter-rotate the lower
      // body about the same pivot so both legs and their feet stay fixed in the world.
      const pivot = new Vector3(0, this.h / 2, 0);
      const previous = trunk.quaternion.clone();
      const tilt = new THREE.Euler(rad(forward), 0, rad(-side));
      trunk.quaternion.copy(this.capture.rotation).multiply(new Quaternion().setFromEuler(tilt));
      trunk.position.copy(this.capture.hips).sub(pivot.clone().applyQuaternion(trunk.quaternion));
      const back = trunk.quaternion.clone().invert().multiply(previous);
      for (const mesh of [...this.legs.flatMap(({ a, b }) => [a, b]), ...this.feet]) {
        mesh.position.sub(pivot).applyQuaternion(back).add(pivot);
        mesh.quaternion.premultiply(back);
      }
      return this;
    }
    trunk.rotation.set(rad(forward), 0, rad(-side));
    if (this.seated) this.settle();
    return this;
  }

  // Sit on something `seat` metres above the ground they were put on. The feet are `ahead` metres in
  // front of the hips, `apart` from each other, on the ground or on a rest that high above it.
  sit(seat = 0.45, { ahead = 0.42, apart = 0.22, rest = 0 } = {}) {
    return this.settle({ seat, hips: seat + 0.045 * this.h, ahead, apart, rest });
  }

  // Go down on both feet: 0 is straight legs and 1 is squatting. `lean` then bends them at the hips,
  // so `crouch(0).lean(60)` bends over and `crouch(0.8)` hides behind a wall.
  crouch(low = 0.5, { ahead = (0.03 + 0.07 * low) * this.h, apart = 0.2 } = {}) {
    return this.settle({ seat: null, hips: lerp(0.5, 0.2, low) * this.h, ahead, apart, rest: 0 });
  }

  // Keep the hips and the feet where they are, whichever way the body leans.
  settle(pose = this.seated) {
    if (!this.legged) throw new Error(`${this.name} has no legs for this: make them with legs: true`);
    if (this.capture) this.reset();
    this.seated = pose;
    const trunk = this.trunk.node;
    const { hips, ahead, apart, rest } = pose;
    trunk.position.copy(new Vector3(0, -0.5 * this.h, 0).applyEuler(trunk.rotation)).add(new Vector3(0, hips, 0));
    this.legs.forEach((leg, i) => {
      const side = i === 0 ? 1 : -1;
      const foot = trunk.worldToLocal(this.node.localToWorld(new Vector3((side * apart) / 2, rest + 0.03 * this.h, ahead)));
      this.bend(leg, new Vector3(side * 0.05 * this.h, 0.5 * this.h, 0), foot, new Vector3(side * apart, 1, 2));
    });
    return this;
  }

  // Turn the head: degrees to their own left, and down.
  look(left = 0, down = 0) { this.neck.node.rotation.set(rad(down), rad(left), 0, 'YXZ'); return this; }

  // Turn the head towards a point, as far as a neck goes.
  lookAt(point, { most = 75 } = {}) {
    this.trunk.node.updateWorldMatrix(true, false);
    const p = point.focus ? point.focus() : vector(point);
    const local = this.trunk.node.worldToLocal(p).sub(new Vector3(0, 0.935 * this.h, 0));
    const left = clamp(deg(Math.atan2(local.x, local.z)), -most, most);
    const down = clamp(-deg(Math.atan2(local.y, Math.hypot(local.x, local.z))), -45, 45);
    return this.look(left, down);
  }

  // Walk or run along a path. Steps follow the distance covered, so feet do not slide.
  go(path, s, { gait = 'walk', lean } = {}) {
    this.along(path, s);
    return this.step(s, { gait, lean });
  }

  step(s, { gait = 'walk', lean } = {}) {
    if (this.capture) this.reset();
    const run = gait === 'run';
    const stride = (run ? 1.3 : 0.82) * this.h; // metres for two steps
    const phase = (2 * Math.PI * s) / (stride / 2);
    const bob = (run ? 0.022 : 0.012) * this.h;
    this.trunk.node.position.y = bob * (0.5 - 0.5 * Math.cos(phase)) - (this.legged ? bob * 1.5 : 0);
    this.trunk.node.rotation.set(rad(lean ?? (run ? 9 : 2)), 0, rad((run ? 2 : 1.5) * Math.sin(phase / 2)));
    if (this.legged) this.legs.forEach((leg, i) => this.stand(leg, i, s / stride + i / 2, stride, run));
    for (const side of Object.keys(this.limbs)) {
      const swing = Math.sin(phase / 2 + (side === 'left' ? 0 : Math.PI)) * (run ? 0.13 : 0.07) * this.h;
      const lift = run ? 0.6 : 0.48;
      this.reachLocal(side, new Vector3((side === 'left' ? 1 : -1) * 0.135 * this.h, lift * this.h, 0.03 * this.h + swing));
    }
    return this;
  }

  stand(leg, i, turns, stride, run = false) {
    const h = this.h;
    const share = run ? 0.36 : 0.6; // of each cycle with the foot on the ground
    const u = turns - Math.floor(turns);
    const reach = (share * stride) / 2;
    const down = u < share;
    const v = (u - share) / (1 - share);
    const z = down ? reach - u * stride : lerp(-reach, reach, v * v * (3 - 2 * v));
    const lift = down ? 0 : Math.sin(Math.PI * v) * (run ? 0.16 : 0.06) * h;
    const x = (i === 0 ? 1 : -1) * 0.05 * h;
    const hip = new Vector3(x, 0.5 * h, 0);
    const foot = this.trunk.node.worldToLocal(this.node.localToWorld(new Vector3(x, 0.03 * h + lift, z)));
    this.bend(leg, hip, foot, new Vector3(0, 0, 1));
  }

  // Play captured movement (../moves, made by `previs move`): real weight, no two strides alike.
  // `at` counts loops of a move that repeats, and seconds of one that does not. The person needs
  // `captured: true`. Hands and head can be set afterwards. Lean adds to the captured spine.
  perform(moves, at, { seed = 0 } = {}) {
    if (!this.feet) {
      throw new Error(`${this.name} needs captured: true to play captured movement`);
    }
    const list = [moves].flat();
    const h = this.h;
    const p = medley(list, at, seed);
    const trunk = this.trunk.node;
    // Keep the spine and crown as the local Y axis, but the ankle-to-toe direction as local Z.
    // In each case project the transverse axis, so toe-out survives a turn of the hips.
    const square = (axis, across, foot = false) => {
      const left = perpendicular(axis, across);
      const basis = new THREE.Matrix4();
      if (foot) basis.makeBasis(left, axis.clone().cross(left), axis);
      else basis.makeBasis(left, axis, left.clone().cross(axis));
      return new Quaternion().setFromRotationMatrix(basis).normalize();
    };
    const hipPosition = p.hips.multiplyScalar(h);
    if (!hipPosition.toArray().every(Number.isFinite)) {
      throw new Error('captured hip position must be finite');
    }
    this.capture = { hips: hipPosition, rotation: square(p.spine, p.shoulders) };
    this.seated = null;
    trunk.quaternion.copy(this.capture.rotation);
    const back = trunk.quaternion.clone().invert();
    const pivot = new Vector3(0, 0.5 * h, 0).applyQuaternion(trunk.quaternion);
    trunk.position.copy(this.capture.hips).sub(pivot);
    const lay = (mesh, a, b) => {
      mesh.position.copy(a).lerp(b, 0.5);
      mesh.quaternion.setFromUnitVectors(new Vector3(0, 1, 0), b.clone().sub(a).normalize());
    };
    const chain = (limb, root, one, two) => {
      const joint = root.clone().addScaledVector(one.applyQuaternion(back), limb.upper);
      const end = joint.clone().addScaledVector(two.applyQuaternion(back), limb.lower);
      lay(limb.a, root, joint);
      lay(limb.b, joint, end);
      return end;
    };
    const hips = p.hipline.clone().applyQuaternion(back);
    ['left', 'right'].forEach((side, i) => {
      const out = i === 0 ? 1 : -1;
      const shoulder = new Vector3(out * 0.112 * h, 0.795 * h, 0);
      const arm = this.limbs[side];
      arm.hand = chain(arm, shoulder, p[`${side}Upper`], p[`${side}Lower`]);
      arm.short = 0;
      const root = new Vector3(0, 0.5 * h, 0).addScaledVector(hips, out * 0.05 * h);
      const ankle = chain(this.legs[i], root, p[`${side}Thigh`], p[`${side}Shin`]);
      const ahead = p[`${side}Foot`].applyQuaternion(back);
      const foot = this.feet[i];
      foot.visible = true;
      foot.position.copy(ankle).addScaledVector(ahead, 0.035 * h);
      foot.quaternion.copy(square(ahead, hips, true));
    });
    this.neck.node.quaternion.copy(back).multiply(square(p.crown, p.crown.clone().cross(p.gaze)));
    return this;
  }

  // Go along a path in a captured gait. The steps follow the distance covered.
  follow(path, s, moves, { seed = 0 } = {}) {
    if (!Number.isFinite(s)) throw new Error('follow needs a finite distance');
    const at = loops([moves].flat(), s / this.h, seed);
    // Sample once, before applying the pose. An omitted yaw keeps the current heading as in at().
    const sample = path?.at?.(s);
    const position = [...(sample?.pos?.toArray?.() ?? [])];
    const yaw = sample?.yaw;
    if (position.length !== 3 || !position.every(Number.isFinite) ||
        (yaw !== undefined && !finiteAngle(yaw))) {
      throw new Error('follow needs a finite position and heading from the path');
    }
    return this.perform(moves, at, { seed }).at(position, yaw);
  }

  // Put a hand on a point in the world, as far as the arm goes: 0.375 of their height from the
  // shoulder. The elbow hangs down and a little out. `elbow` points it elsewhere: [out, up, ahead].
  reach(side, point, options) {
    this.trunk.node.updateWorldMatrix(true, false);
    return this.reachLocal(side, this.trunk.node.worldToLocal(vector(point)), options);
  }

  // The same with the point in the body's own space: x to their left, y up, z ahead.
  reachLocal(side, point, { elbow = [0.5, -1, -0.4] } = {}) {
    const limb = this.limbs[side];
    if (!limb) throw new Error(`${this.name} has no ${side} arm: make them with arms: '${side}'`);
    const out = side === 'left' ? 1 : -1;
    const shoulder = new Vector3(out * 0.112 * this.h, 0.795 * this.h, 0);
    limb.short = shoulder.distanceTo(vector(point)) - limb.upper - limb.lower; // metres it falls short, if positive
    limb.hand = this.bend(limb, shoulder, vector(point), new Vector3(out * elbow[0], elbow[1], elbow[2]));
    return this;
  }

  // Put a foot on a point in the world, such as the ground beside a motorbike. Needs legs.
  foot(side, point) {
    if (!this.legged) throw new Error(`${this.name} has no legs: make them with legs: true`);
    const i = side === 'left' ? 0 : 1;
    const out = i === 0 ? 1 : -1;
    const leg = this.legs[i];
    this.trunk.node.updateWorldMatrix(true, false);
    const goal = this.trunk.node.worldToLocal(vector(point).add(new Vector3(0, 0.03 * this.h, 0)));
    const root = new Vector3(out * 0.05 * this.h, 0.5 * this.h, 0);
    if (this.capture) {
      // The captured hipline can be tilted relative to the trunk.
      root.set(0, -leg.upper / 2, 0).applyQuaternion(leg.a.quaternion).add(leg.a.position);
    }
    const ankle = this.bend(leg, root, goal, new Vector3(out * 0.4, 0.4, 1));
    if (this.capture) {
      const foot = this.feet[i];
      foot.position.set(0, 0, 0.035 * this.h).applyQuaternion(foot.quaternion).add(ankle);
    }
    return this;
  }

  // Where that hand is now, in the world: for what it holds.
  hand(side) { this.trunk.node.updateWorldMatrix(true, false); return this.limbs[side].hand.clone().applyMatrix4(this.trunk.node.matrixWorld); }

  // Two bones from `root` to `goal`, bending towards `hint`. Returns where the end lands.
  bend({ upper, lower, a, b }, root, goal, hint) {
    const dir = goal.sub(root);
    const distance = dir.length();
    if (!Number.isFinite(distance)) throw new Error('a limb needs a finite target distance');
    const far = clamp(distance, Math.abs(upper - lower) + 1e-3, upper + lower - 1e-3);
    if (distance === 0) dir.set(0, -1, 0);
    else dir.divideScalar(distance);
    const along = (upper * upper - lower * lower + far * far) / (2 * far);
    const side = perpendicular(dir, hint);
    const joint = root.clone().addScaledVector(dir, along)
      .addScaledVector(side, Math.sqrt(Math.max(0, upper * upper - along * along)));
    const end = root.clone().addScaledVector(dir, far);
    const lay = (mesh, p, q) => {
      mesh.position.copy(p).lerp(q, 0.5);
      mesh.quaternion.setFromUnitVectors(new Vector3(0, 1, 0), q.clone().sub(p).normalize());
    };
    lay(a, root, joint);
    lay(b, joint, end);
    return end;
  }
}

// A four-legged animal: box body, neck, head and tail, `height` metres at the shoulder.
export class Animal extends Thing {
  constructor(stage, name, colour, options = {}) {
    only(`the animal "${name}"`, options, ['height', 'length', 'bulk', 'neck', 'snout', 'dark']);
    const { height = 1.4, length = height * 1.15, bulk = 1, neck = 0.45, snout = 0.2, dark = '#20242a' } = options;
    super(stage, name, colour, { tall: height * (1 + neck * 0.7), focus: [0, height * (1 + neck * 0.55), length * 0.62] });
    const h = height;
    this.h = h;
    this.span = length;
    this.trunk = this.part();
    this.trunk.ellipsoid({ radii: [0.17 * h * bulk, 0.24 * h * bulk, length / 2], at: [0, 0.76 * h, 0], name: 'body' });
    this.trunk.bar({ from: [0, 0.86 * h, length * 0.36], to: [0, h * (1 + neck * 0.5), length * 0.58], width: 0.15 * h, depth: 0.2 * h, name: 'neck' });
    this.neck = this.trunk.part({ at: [0, h * (1 + neck * 0.55), length * 0.6] });
    this.skull = this.neck.ellipsoid({ radii: [0.08 * h, 0.1 * h, 0.13 * h], at: [0, 0, 0.03 * h], name: 'head' });
    this.neck.box({ size: [0.09 * h, 0.09 * h, snout * h], at: [0, -0.04 * h, 0.13 * h + snout * h * 0.4], colour: dark, name: 'snout' });
    this.trunk.bar({ from: [0, 0.88 * h, -length * 0.47], to: [0, 0.5 * h, -length * 0.6], width: 0.05 * h, name: 'tail' });
    this.legs = [[1, 1, 0], [-1, 1, 0.5], [1, -1, 0.75], [-1, -1, 0.25]].map(([x, z, phase]) => ({
      x: x * 0.11 * h * bulk, z: z * length * 0.33, phase, mesh: this.trunk.box({ size: [0.09 * h, 0.66 * h, 0.11 * h], name: 'leg' }) }));
    this.reset();
  }

  get headHeight() { return this.h * 0.24; }
  focus() { this.neck.node.updateWorldMatrix(true, false); return new Vector3(0, 0, 0.05 * this.h).applyMatrix4(this.neck.node.matrixWorld); }
  look(left = 0, down = 0) { this.neck.node.rotation.set(rad(down), rad(left), 0, 'YXZ'); return this; }
  reset() { this.neck.node.rotation.set(0, 0, 0); this.trunk.node.position.set(0, 0, 0); this.step(0, 0); }
  go(path, s, options) { this.along(path, s); return this.step(s, options); }

  step(s, { swing = 24 } = {}) {
    const stride = 1.05 * this.h;
    for (const leg of this.legs) {
      const angle = s === 0 ? 0 : rad(swing) * Math.sin(2 * Math.PI * (s / stride + leg.phase));
      leg.mesh.position.set(leg.x, 0.66 * this.h - 0.33 * this.h * Math.cos(angle), leg.z - 0.33 * this.h * Math.sin(angle));
      leg.mesh.rotation.set(angle, 0, 0);
    }
    this.trunk.node.position.y = s === 0 ? 0 : 0.012 * this.h * Math.sin((4 * Math.PI * s) / stride);
    return this;
  }
}

// A path through points [[x, z] or [x, y, z], ...]. path.at(s) gives the place `s` metres along
// it and the heading there. Before the start and past the end it runs on straight.
export function path(points, { smooth = true, step = 0.05 } = {}) {
  const given = points.map((p) =>
    (p.length === 2 ? new Vector3(p[0], 0, p[1]) : new Vector3(...p)));
  const line = [given[0]];
  if (smooth && given.length > 2) {
    if (!Number.isFinite(step) || step <= 0) {
      throw new RangeError('a smooth path needs a positive finite step in metres');
    }
    const curve = new THREE.CatmullRomCurve3(given, false, 'centripetal');
    const curveLength = curve.getLength();
    if (!Number.isFinite(curveLength)) throw new RangeError('a smooth path needs a finite length');
    // Bound both the sampling loop and its two arrays, even if curveLength / step overflows.
    const count = Math.max(20, Math.ceil(curveLength / step));
    if (count > 1_000_000) {
      throw new RangeError('smooth path exceeds 1,000,000 segments. Increase the path step');
    }
    for (let i = 1; i <= count; i += 1) line.push(curve.getPoint(i / count));
  } else line.push(...given.slice(1));
  const sums = [0];
  for (let i = 1; i < line.length; i += 1) sums.push(sums[i - 1] + line[i].distanceTo(line[i - 1]));
  const length = sums[sums.length - 1];
  const at = (s) => {
    let low = 0;
    let high = line.length - 2;
    while (low < high) {
      const mid = (low + high + 1) >> 1;
      if (sums[mid] <= s) low = mid;
      else high = mid - 1;
    }
    const a = line[low];
    const b = line[low + 1];
    const span = sums[low + 1] - sums[low];
    if (!Number.isFinite(span) || span <= 0) {
      throw new Error('a path segment needs two distinct finite points');
    }
    const u = (s - sums[low]) / span;
    const dir = b.clone().sub(a);
    return { pos: a.clone().addScaledVector(dir, u), yaw: deg(Math.atan2(dir.x, dir.z)) };
  };
  return { at, length, points: given };
}
