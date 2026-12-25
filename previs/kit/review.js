// The picture a person checks: the draft with names on it, what the shot is meant to do, a plan
// seen from above, and where we are in the film. Never sent to a video model.
import * as THREE from 'three';
import { collect } from './measure.js';

const W = 1920;
const H = 1080;
const INK = '#eef1f3';
const SOFT = '#9aa4ac';
const PANEL = '#15191d';
const LINE = '#2b3238';
const FONT = '"Liberation Sans", "Helvetica Neue", Arial, sans-serif';

const chip = (g, x, y, size, colour) => { g.fillStyle = colour; g.fillRect(x, y, size, size); };

// Draw text inside a width, breaking at spaces. Returns the y below the last line.
function wrap(g, text, x, y, width, leading, most = 9) {
  const lines = [''];
  for (const word of String(text).split(/\s+/)) {
    const next = lines[lines.length - 1] ? `${lines[lines.length - 1]} ${word}` : word;
    if (g.measureText(next).width <= width || !lines[lines.length - 1]) lines[lines.length - 1] = next;
    else lines.push(word);
  }
  const shown = lines.slice(0, most);
  if (lines.length > most) shown[most - 1] = `${shown[most - 1].replace(/\W+$/, '')}…`;
  shown.forEach((line, i) => g.fillText(line, x, y + i * leading));
  return y + shown.length * leading;
}

export class Review {
  constructor(stage, facts) {
    this.stage = stage;
    this.facts = facts;
    this.canvas = document.createElement('canvas');
    this.canvas.width = W;
    this.canvas.height = H;
    this.g = this.canvas.getContext('2d', { willReadFrequently: true });
    const { aspect, shots } = stage.film;
    const top = 823;
    this.picture = W / aspect <= top ? { x: 0, y: 0, w: W, h: Math.round(W / aspect) } : { x: 0, y: 0, w: Math.round(top * aspect), h: top };
    const beside = W - this.picture.w >= 380;
    this.bar = { x: 24, y: H - 40, w: W - 48, h: 20 };
    const below = { y: this.picture.h + 18, h: H - 58 - this.picture.h - 18 };
    this.plan = beside ? { x: this.picture.w + 16, y: 16, w: W - this.picture.w - 32, h: this.picture.h - 16 }
      : { x: W - 520, y: below.y, w: 496, h: below.h };
    this.words = { x: 24, y: below.y, w: (beside ? W : W - 544) - 48, h: below.h };
    this.tracks = shots.map((shot) => this.track(shot));
    this.floor = this.footprints();
  }

  // Where the camera and the cast go during a shot, sampled once.
  track(shot) {
    const steps = 24;
    const camera = [];
    const things = new Map();
    for (let i = 0; i <= steps; i += 1) {
      const { pose } = this.stage.at(shot, Math.min((i / steps) * shot.seconds, shot.seconds - 1 / shot.fps));
      camera.push([pose.pos.x, pose.pos.z]);
      for (const thing of this.stage.things) {
        if (!thing.node.visible) continue;
        const p = thing.ground();
        if (!things.has(thing.name)) things.set(thing.name, []);
        things.get(thing.name).push([p.x, p.z]);
      }
    }
    const main = shot.main ? things.get(shot.main) ?? [] : [...things.values()].flat();
    const all = [...camera, ...main];
    const xs = all.map((p) => p[0]);
    const zs = all.map((p) => p[1]);
    const middle = [(Math.min(...xs) + Math.max(...xs)) / 2, (Math.min(...zs) + Math.max(...zs)) / 2];
    const span = Math.max(8, Math.max(...xs) - Math.min(...xs), Math.max(...zs) - Math.min(...zs)) * 1.35;
    return { camera, things, middle, span };
  }

  footprints() {
    const shapes = [];
    for (const set of this.stage.sets) {
      for (const mesh of collect(set.node)) {
        mesh.geometry.computeBoundingBox();
        const { min, max } = mesh.geometry.boundingBox;
        const corners = [[min.x, min.z], [max.x, min.z], [max.x, max.z], [min.x, max.z]]
          .map(([x, z]) => new THREE.Vector3(x, (min.y + max.y) / 2, z).applyMatrix4(mesh.matrixWorld));
        const size = Math.max(corners[0].distanceTo(corners[1]), corners[1].distanceTo(corners[2]));
        if (size < 900) shapes.push({ corners: corners.map((c) => [c.x, c.z]), size });
      }
    }
    return shapes.sort((a, b) => b.size - a.size);
  }

  frame(source, now, record) {
    const { g } = this;
    const { film } = this.stage;
    const fact = this.facts?.shots?.[now.shot.index - 1];
    g.fillStyle = PANEL;
    g.fillRect(0, 0, W, H);
    g.drawImage(source, this.picture.x, this.picture.y, this.picture.w, this.picture.h);
    this.names(record);
    this.top(now);
    const { x, y, w } = this.words;
    g.textBaseline = 'top';
    g.fillStyle = INK;
    g.font = `600 32px ${FONT}`;
    const until = now.shot.startSeconds + now.shot.seconds;
    g.fillText(`Shot ${now.shot.index} of ${film.shots.length}`, x, y);
    g.fillStyle = SOFT;
    g.font = `26px ${FONT}`;
    g.fillText(`${now.shot.name}  ·  ${now.shot.startSeconds.toFixed(1)} to ${until.toFixed(1)} s  ·  now ${(now.shot.startSeconds + now.t).toFixed(1)} s`, x + 210, y + 5);
    let row = y + 46;
    if (fact?.brief) row = wrap(g, fact.brief, x, row, w, 32, 2) + 6;
    const beat = [...now.shot.action].reverse().find((b) => b.at <= now.t + 1e-6);
    g.fillStyle = INK;
    if (beat) row = wrap(g, beat.does, x, row, w, 32, 2) + 4;
    const line = now.shot.says.find((s) => now.t >= s.at && now.t <= s.to);
    if (line) {
      g.fillStyle = '#ffd479';
      wrap(g, `${film.cast[line.who]?.label ?? 'Voice'}: “${line.line}”`, x, row, w, 32, 1);
    }
    this.timeline(now);
    return g.getImageData(0, 0, W, H).data;
  }

  names(record) {
    const { g, picture } = this;
    const { cast } = this.stage.film;
    g.font = `600 20px ${FONT}`;
    g.textBaseline = 'middle';
    const taken = [];
    for (const [name, o] of Object.entries(record.objects)) {
      if (o.area < 0.0002) continue;
      const text = cast[name].label;
      const w = g.measureText(text).width + 34;
      const x = Math.min(Math.max(picture.x + ((o.box[0] + o.box[2]) / 2) * picture.w - w / 2, picture.x + 4), picture.x + picture.w - w - 4);
      let y = Math.max(picture.y + o.box[1] * picture.h - 34, picture.y + 6);
      while (taken.some((b) => x < b.x + b.w && x + w > b.x && Math.abs(y - b.y) < 30)) y += 31;
      taken.push({ x, y, w });
      g.fillStyle = 'rgba(12,14,16,0.72)';
      g.fillRect(x, y, w, 28);
      chip(g, x + 7, y + 8, 12, cast[name].colour);
      g.fillStyle = INK;
      g.fillText(text, x + 26, y + 15);
    }
  }

  // The plan from above: north is -Z, so the map reads like the scene code.
  top(now) {
    const { g, plan } = this;
    const { camera, things, middle, span } = this.tracks[now.shot.index - 1];
    const scale = Math.min(plan.w, plan.h) / span;
    const to = ([x, z]) => [plan.x + plan.w / 2 + (x - middle[0]) * scale, plan.y + plan.h / 2 + (z - middle[1]) * scale];
    g.save();
    g.beginPath();
    g.rect(plan.x, plan.y, plan.w, plan.h);
    g.clip();
    g.fillStyle = '#1d2328';
    g.fillRect(plan.x, plan.y, plan.w, plan.h);
    g.strokeStyle = '#46515a';
    g.fillStyle = 'rgba(120,134,146,0.16)';
    g.lineWidth = 1;
    const trace = (points) => { g.beginPath(); points.forEach((p, i) => (i ? g.lineTo(...to(p)) : g.moveTo(...to(p)))); };
    for (const shape of this.floor) { trace(shape.corners); g.closePath(); g.fill(); g.stroke(); }
    for (const [name, points] of things) {
      const { colour } = this.stage.film.cast[name];
      g.strokeStyle = colour;
      g.globalAlpha = 0.55;
      g.lineWidth = 2;
      trace(points);
      g.stroke();
      g.globalAlpha = 1;
      const thing = this.stage.things.find((t) => t.name === name);
      if (!thing.node.visible) continue;
      const p = thing.ground();
      const [x, y] = to([p.x, p.z]);
      const yaw = (thing.heading() * Math.PI) / 180;
      g.fillStyle = colour;
      g.beginPath();
      g.arc(x, y, 7, 0, 7);
      g.fill();
      g.lineWidth = 4;
      g.beginPath();
      g.moveTo(x, y);
      g.lineTo(x + Math.sin(yaw) * 17, y + Math.cos(yaw) * 17);
      g.stroke();
    }
    g.strokeStyle = '#ffd479';
    g.lineWidth = 2;
    trace(camera);
    g.stroke();
    const { pose } = now;
    const [cx, cy] = to([pose.pos.x, pose.pos.z]);
    const dir = Math.atan2(pose.look.x - pose.pos.x, pose.look.z - pose.pos.z);
    const half = Math.atan(this.stage.sensor.w / (2 * pose.lens));
    g.fillStyle = 'rgba(255,212,121,0.2)';
    g.beginPath();
    g.moveTo(cx, cy);
    for (const a of [dir - half, dir + half]) g.lineTo(cx + Math.sin(a) * 900, cy + Math.cos(a) * 900);
    g.fill();
    g.fillStyle = '#ffd479';
    g.beginPath();
    g.arc(cx, cy, 8, 0, 7);
    g.fill();
    // A scale bar, so distances on the plan mean something.
    const metres = [1, 2, 5, 10, 20, 50, 100, 200, 500].find((m) => m * scale > 60) ?? 1000;
    g.fillStyle = SOFT;
    g.fillRect(plan.x + 14, plan.y + plan.h - 18, metres * scale, 3);
    g.font = `18px ${FONT}`;
    g.textBaseline = 'bottom';
    g.fillText(`${metres} m`, plan.x + 14, plan.y + plan.h - 22);
    g.restore();
    g.strokeStyle = LINE;
    g.lineWidth = 1;
    g.strokeRect(plan.x + 0.5, plan.y + 0.5, plan.w, plan.h);
  }

  timeline(now) {
    const { g, bar } = this;
    const { film } = this.stage;
    g.font = `600 16px ${FONT}`;
    g.textBaseline = 'middle';
    for (const shot of film.shots) {
      const x = bar.x + (shot.start / film.frames) * bar.w;
      const w = (shot.frames / film.frames) * bar.w;
      g.fillStyle = shot.index === now.shot.index ? '#5b6b77' : LINE;
      g.fillRect(x + 1, bar.y, w - 2, bar.h);
      g.fillStyle = INK;
      g.fillText(String(shot.index), x + 8, bar.y + bar.h / 2 + 1);
    }
    const at = bar.x + ((now.shot.start + now.t * film.fps) / film.frames) * bar.w;
    g.fillStyle = '#ffd479';
    g.fillRect(at - 1, bar.y - 6, 3, bar.h + 12);
  }

  // One row for each shot: first, middle and last frame, and what the shot is.
  board(draw) {
    const { film } = this.stage;
    const cell = 520;
    const tall = Math.round(cell / film.aspect);
    const row = Math.max(tall + 26, 236);
    const sheet = document.createElement('canvas');
    sheet.width = 3 * (cell + 12) + 760;
    sheet.height = 76 + film.shots.length * row + 20;
    const g = sheet.getContext('2d');
    g.fillStyle = PANEL;
    g.fillRect(0, 0, sheet.width, sheet.height);
    g.textBaseline = 'top';
    g.fillStyle = INK;
    g.font = `600 34px ${FONT}`;
    g.fillText(film.title, 20, 20);
    g.fillStyle = SOFT;
    g.font = `22px ${FONT}`;
    g.fillText(`${film.shots.length} shots, ${film.seconds} s, ${film.width}x${film.height}. First, middle and last frame of each shot.`, 40 + this.measure(g, film.title, `600 34px ${FONT}`), 30);
    film.shots.forEach((shot, i) => {
      const y = 76 + i * row;
      [shot.start, shot.start + Math.floor((shot.frames - 1) / 2), shot.end].forEach((n, k) => g.drawImage(draw(n), 20 + k * (cell + 12), y, cell, tall));
      const x = 20 + 3 * (cell + 12) + 12;
      const w = sheet.width - x - 20;
      g.fillStyle = INK;
      g.font = `600 25px ${FONT}`;
      g.fillText(`${shot.index}. ${shot.name}  (${shot.seconds} s)`, x, y);
      g.fillStyle = SOFT;
      g.font = `21px ${FONT}`;
      let at = wrap(g, this.facts?.shots?.[i]?.brief ?? '', x, y + 34, w, 27, 4) + 4;
      g.fillStyle = INK;
      const text = shot.action.map((b) => b.does.replace(/[^.!?]$/, '$&.')).join(' ');
      if (text) at = wrap(g, text, x, at, w, 27, Math.max(1, Math.floor((y + row - 8 - at) / 27)));
    });
    return sheet.toDataURL('image/png');
  }

  measure(g, text, font) { const old = g.font; g.font = font; const w = g.measureText(text).width; g.font = old; return w; }
}
