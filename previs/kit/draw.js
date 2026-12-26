// Draws a film's frames in a browser and hands the raw pixels to the server that opened the page.
// The page keeps no clock: it draws the frame it is asked for, and the same frame is always the same.
import * as THREE from 'three';
import { Stage } from './stage.js';
import { measure } from './measure.js';
import { Review } from './review.js';

const DEPTH_NONE = 65535;

// Object number in red, depth in centimetres over green and blue. One draw gives both passes.
const passMaterial = () => new THREE.ShaderMaterial({
  uniforms: { id: { value: 0 } },
  vertexShader: `varying float far;
    void main() {
      #include <begin_vertex>
      #include <project_vertex>
      far = -mvPosition.z;
    }`,
  fragmentShader: `uniform float id; varying float far;
    void main() {
      float cm = clamp(floor(far * 100.0 + 0.5), 0.0, 65534.0);
      gl_FragColor = vec4(id / 255.0, floor(cm / 256.0) / 255.0, mod(cm, 256.0) / 255.0, 1.0);
    }`,
});

class Draw {
  constructor(film) {
    this.stage = new Stage(film);
    const { width, height, draft } = this.stage.film;
    this.renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true, alpha: false });
    this.renderer.setPixelRatio(1);
    this.renderer.setSize(width, height);
    document.body.append(this.renderer.domElement);
    this.light(draft);
    this.pass = null;
    this.review = null;
  }

  // Even light with a little direction, so shapes read but colours stay close to flat. A surface
  // facing the key light shows its own colour; one facing away shows about 60 percent of it.
  light({ sky = '#aeb4ba', key = [-0.5, 1, 0.6], strength = 0.4, shadow = false, fog = 0 } = {}) {
    const { scene } = this.stage;
    scene.background = new THREE.Color(sky);
    if (fog) scene.fog = new THREE.FogExp2(sky, fog); // far things fade towards the sky, so depth reads
    const fill = new THREE.HemisphereLight(0xffffff, 0xd8d8d8, Math.PI * (1.02 - strength));
    const sun = new THREE.DirectionalLight(0xffffff, Math.PI * strength);
    sun.position.set(...key).normalize().multiplyScalar(80);
    scene.add(fill, sun, sun.target);
    this.sun = sun;
    if (shadow) {
      this.renderer.shadowMap.enabled = true;
      this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
      sun.castShadow = true;
      const size = shadow === true ? 14 : shadow;
      sun.shadow.mapSize.set(2048, 2048);
      Object.assign(sun.shadow.camera, { left: -size, right: size, top: size, bottom: -size, near: 1, far: 200 });
      sun.shadow.normalBias = 0.03;
      scene.traverse((node) => { if (node.isMesh) { node.castShadow = true; node.receiveShadow = true; } });
    }
  }

  frame(n, index) {
    const now = this.stage.frame(n, index);
    if (this.sun.castShadow) {
      // Keep the shadow map around whatever the camera looks at.
      const at = now.pose.look;
      this.sun.position.sub(this.sun.target.position).add(at);
      this.sun.target.position.copy(at);
      this.sun.target.updateMatrixWorld();
    }
    this.renderer.setRenderTarget(null);
    this.renderer.render(this.stage.scene, this.stage.camera);
    return now;
  }

  pixels() {
    const { width, height } = this.stage.film;
    const gl = this.renderer.getContext();
    const data = new Uint8Array(width * height * 4);
    gl.readPixels(0, 0, width, height, gl.RGBA, gl.UNSIGNED_BYTE, data);
    return data; // bottom row first
  }

  // Object numbers and depth, top row first.
  passes(width, height) {
    if (!this.pass) {
      const target = new THREE.WebGLRenderTarget(width, height, { samples: 0, minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter });
      this.pass = { target, material: passMaterial() };
      this.stage.scene.traverse((node) => {
        if (!node.isMesh) return;
        let owner = node;
        while (owner && !this.stage.things.some((t) => t.node === owner)) owner = owner.parent;
        const id = owner ? this.stage.things.findIndex((t) => t.node === owner) + 1 : 0;
        node.onBeforeRender = (r, s, c, g, material) => {
          if (!material.uniforms?.id) return;
          material.uniforms.id.value = id;
          material.uniformsNeedUpdate = true;
          material.side = node.material.side; // the passes show the faces that the picture shows
        };
      });
    }
    const { scene, camera } = this.stage;
    const { target, material } = this.pass;
    const { background, fog } = scene;
    scene.background = null;
    scene.fog = null;
    scene.overrideMaterial = material;
    this.renderer.setRenderTarget(target);
    this.renderer.setClearColor(0x00ffff, 1); // no object, depth 65535
    this.renderer.clear();
    const shadows = this.renderer.shadowMap.enabled;
    this.renderer.shadowMap.enabled = false;
    this.renderer.render(scene, camera);
    this.renderer.shadowMap.enabled = shadows;
    const raw = new Uint8Array(width * height * 4);
    this.renderer.readRenderTargetPixels(target, 0, 0, width, height, raw);
    this.renderer.setRenderTarget(null);
    scene.overrideMaterial = null;
    scene.background = background;
    scene.fog = fog;
    const ids = new Uint8Array(width * height);
    const depth = new Uint16Array(width * height);
    for (let y = 0; y < height; y += 1) {
      for (let x = 0; x < width; x += 1) {
        const from = ((height - 1 - y) * width + x) * 4;
        const to = y * width + x;
        ids[to] = raw[from];
        depth[to] = raw[from + 1] * 256 + raw[from + 2];
      }
    }
    return { ids, depth };
  }
}

// Replace the boxes worked out from shapes with what can really be seen in the id pass.
function look(record, stage, ids, width, height) {
  const seen = new Map();
  for (let y = 0; y < height; y += 1) {
    for (let x = 0; x < width; x += 1) {
      const id = ids[y * width + x];
      if (!id) continue;
      const s = seen.get(id) ?? { n: 0, box: [width, height, 0, 0] };
      s.n += 1;
      s.box[0] = Math.min(s.box[0], x); s.box[1] = Math.min(s.box[1], y);
      s.box[2] = Math.max(s.box[2], x + 1); s.box[3] = Math.max(s.box[3], y + 1);
      seen.set(id, s);
    }
  }
  const objects = {};
  stage.things.forEach((thing, i) => {
    const s = seen.get(i + 1);
    if (!s || !record.objects[thing.name]) return;
    const r = record.objects[thing.name];
    const box = [s.box[0] / width, s.box[1] / height, s.box[2] / width, s.box[3] / height];
    objects[thing.name] = { ...r, area: Number((s.n / (width * height)).toFixed(6)), box: box.map((v) => Number(v.toFixed(5))) };
  });
  return { ...record, objects };
}

const send = async (stream, body) => {
  const reply = await fetch(`/sink?stream=${stream}`, { method: 'POST', body });
  if (!reply.ok) throw new Error(await reply.text());
};

let draw;
window.previs = {
  async open(url) {
    draw = new Draw((await import(url)).default);
    const { film } = draw.stage;
    return { name: film.name, frames: film.frames, renderer: draw.renderer.getContext().getParameter(draw.renderer.getContext().VERSION) };
  },
  // The moments just after a shot's cut, for a clip that has to be longer than the shot.
  async tail({ index, clean }) {
    const shot = draw.stage.film.shots[index - 1];
    for (let n = shot.end + 1; n <= shot.end + shot.tail; n += 1) {
      draw.frame(n, index);
      await send(clean, draw.pixels());
    }
  },
  // Draw a run of frames and post each one: the clean picture, the review picture and the passes.
  async run({ from, to, step = 1, clean, review, passes, facts }) {
    const records = [];
    for (let n = from; n <= to; n += step) {
      const now = draw.frame(n);
      let record = measure(draw.stage, now, n);
      if (clean) await send(clean, draw.pixels());
      let seen = null;
      if (passes) {
        seen = draw.passes(passes.width, passes.height);
        record = look(record, draw.stage, seen.ids, passes.width, passes.height);
        await send(passes.id, seen.ids);
        await send(passes.depth, seen.depth);
        if (review) draw.frame(n); // the passes used the same canvas state, so draw the picture again
      }
      records.push(record);
      if (review) {
        draw.review ??= new Review(draw.stage, facts);
        await send(review, draw.review.frame(draw.renderer.domElement, now, record));
      }
    }
    return records;
  },
  // A still as a PNG data URL, for contact sheets and quick looks.
  still(n, { width, review, facts } = {}) {
    const now = draw.frame(n);
    let source = draw.renderer.domElement;
    if (review) {
      draw.review ??= new Review(draw.stage, facts);
      draw.review.frame(source, now, measure(draw.stage, now, n));
      source = draw.review.canvas;
    }
    if (!width || width === source.width) return source.toDataURL('image/png');
    const small = document.createElement('canvas');
    small.width = width;
    small.height = Math.round((width * source.height) / source.width);
    const g = small.getContext('2d');
    g.imageSmoothingQuality = 'high';
    g.drawImage(source, 0, 0, small.width, small.height);
    return small.toDataURL('image/png');
  },
  board(facts) { return new Review(draw.stage, facts).board((n) => { draw.frame(n); return draw.renderer.domElement; }); },
  // A short code for a frame's exact pixels, to prove that order and page do not matter.
  async code(n) {
    draw.frame(n);
    const digest = await crypto.subtle.digest('SHA-256', draw.pixels());
    return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, '0')).join('');
  },
};
document.title = 'ready';
