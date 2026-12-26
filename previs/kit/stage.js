// Puts a film on its feet: builds the world once, then sets it to any moment of any shot.
import * as THREE from 'three';
import { only, rad } from './ease.js';
import { rng } from './random.js';
import { sensor } from './camera.js';
import { Animal, Assembly, Person, Thing } from './things.js';
import { layout } from './film.js';

export class Stage {
  #started = new WeakSet();

  constructor(film) {
    this.film = layout(film);
    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(50, this.film.aspect, 0.05, 6000);
    this.sensor = sensor(this.film.aspect);
    this.things = [];
    this.sets = [];
    this.paints = new Map();
    this.world = this.film.build(this.kit()) ?? {};
    for (const thing of this.things) this.world[thing.name] ??= thing;
    for (const [name, { shapes }] of Object.entries(this.film.places ?? {})) {
      const missing = typeof shapes === 'object' && Object.keys(shapes).find((set) => !this.sets.some((s) => s.node.name === set));
      if (missing) throw new Error(`the place "${name}" says what "${missing}" is, but there is no k.set('${missing}')`);
    }
    for (const shot of this.film.shots) {
      const missing = shot.unseen?.find((name) => !this.things.some((t) => t.name === name));
      if (missing) throw new Error(`shot ${shot.index} (${shot.id}): "${missing}" is unseen but never built, so nobody knows on which side of the picture it is`);
    }
    this.scene.updateMatrixWorld(true);
    this.rest = [];
    this.scene.traverse((node) => this.rest.push({ node, position: node.position.clone(),
      quaternion: node.quaternion.clone(), scale: node.scale.clone(), visible: node.visible }));
    for (const shot of this.film.shots) {
      const memory = new Map(); // what a rig works out once per shot, such as a held position
      shot.once = (key, make) => {
        if (!memory.has(key)) memory.set(key, make());
        return memory.get(key);
      };
    }
  }

  // One material for each colour. The page that draws replaces nothing here, only adds lights.
  material(colour) {
    const key = colour.getHexString();
    if (!this.paints.has(key)) this.paints.set(key, new THREE.MeshLambertMaterial({ color: colour }));
    return this.paints.get(key);
  }

  // What a film's build(kit) gets to work with.
  kit() {
    const cast = this.film.cast;
    const add = (thing) => {
      if (this.things.some((t) => t.name === thing.name)) throw new Error(`two things are called "${thing.name}"`);
      this.scene.add(thing.node);
      this.things.push(thing);
      return thing;
    };
    const colourOf = (name) => {
      if (!cast[name]) throw new Error(`"${name}" is built but is not in the film's cast`);
      return cast[name].colour;
    };
    return {
      person: (name, options) => add(new Person(this, name, colourOf(name), { height: cast[name]?.height, ...options })),
      animal: (name, options) => add(new Animal(this, name, colourOf(name), options)),
      thing: (name, options) => add(new Thing(this, name, colourOf(name), options)),
      // Scenery: unnamed, grey, and hidden from the list of subjects.
      set: (name = 'set', options = {}) => {
        only(`k.set('${name}')`, options, ['tone']);
        const { tone = 0.55 } = options;
        const node = new THREE.Group();
        node.name = name;
        this.scene.add(node);
        const part = new Assembly(this, node, new THREE.Color().setRGB(tone, tone, tone, THREE.SRGBColorSpace));
        this.sets.push(part);
        return part;
      },
      rng: (...seed) => rng(this.film.seed, ...seed),
      THREE,
    };
  }

  // Set the world to `t` seconds into a shot. The result depends on nothing but the two arguments.
  at(shot, t) {
    // The same shot may come from another stage's layout. Use this world's cache.
    const local = this.film.shots[shot.index - 1] ?? shot;
    // A held camera reads the live subject when it first frames it. On a cold seek,
    // pose the opening once, keeping the same shot.once cache for the requested time.
    if (t !== 0 && shot.camera.needsStart && !this.#started.has(local)) this.at(shot, 0);
    for (const r of this.rest) {
      r.node.position.copy(r.position);
      r.node.quaternion.copy(r.quaternion);
      r.node.scale.copy(r.scale);
      r.node.visible = r.visible;
    }
    for (const thing of this.things) thing.reset();
    const story = shot.story + t * shot.speed;
    const s = { ...shot, once: local.once, t, u: t / shot.seconds, story, sensor: this.sensor };
    this.scene.updateMatrixWorld(true);
    this.film.act?.(story, this.world, s);
    this.scene.updateMatrixWorld(true);
    shot.act?.(t, this.world, s);
    this.scene.updateMatrixWorld(true);
    const pose = shot.camera(t, this.world, s);
    this.point(pose);
    if (t === 0 && shot.camera.needsStart) this.#started.add(local);
    return { shot, t, story, pose };
  }

  // Frame n of the film. The frames of a tail lie past the end of their shot, so they name it.
  frame(n, index) {
    const shot = this.film.shots.find((s) => (index ? s.index === index : n >= s.start && n <= s.end));
    if (!shot) throw new Error(`the film has no frame ${n}`);
    return this.at(shot, (n - shot.start) / this.film.fps);
  }

  point({ pos, look, lens, roll = 0 }) {
    const cam = this.camera;
    cam.fov = (2 * Math.atan(this.sensor.h / (2 * lens)) * 180) / Math.PI;
    cam.aspect = this.film.aspect;
    cam.updateProjectionMatrix();
    cam.position.copy(pos);
    cam.up.set(0, 1, 0);
    cam.lookAt(look);
    cam.rotateZ(rad(roll));
    cam.updateMatrixWorld(true);
  }
}
