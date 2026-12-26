// Reads a draft the way a script supervisor would and lists what will not cut, cannot be shot or
// cannot be seen. The rules and limits come from research/05-shot-language.md and
// research/08-threejs-drafts-and-practice.md; most are starting values, so a film can accept a
// fault on purpose with `allow: ['name of the rule']` on the shot.
import * as THREE from 'three';
import { viewAngle } from '../kit/camera.js';
import { CLIP_MOST } from '../kit/film.js';
import { collect, visible } from '../kit/measure.js';

const { Box3, Raycaster, Vector3 } = THREE;
const HELD = 5; // seconds. Feature films average under 4, and our own two felt slow at 5.0 and 4.3
const pc = (x) => `${Math.round(100 * x)}%`;
const size = (o) => (o.head ? o.head[3] - o.head[1] : o.full[3] - o.full[1]);
// What a shape belongs to, by the name that the film file gives it. "box-31" was never written there.
const nameOf = (mesh) => { for (let n = mesh; n; n = n.parent) if (n.name && !/^[a-z]+-\d+$/.test(n.name)) return n.name; return 'scenery'; };

// Every rule returns a list of { level, text, at } for one shot. `at` is seconds into the shot.
const RULES = {
  'too short': ({ shot, facts }) => {
    const wide = /wide/.test(facts.subjects.find((s) => s.main)?.size[0] ?? '');
    if (shot.seconds < 1) return [{ level: 'fail', text: `lasts ${shot.seconds} s, too short to read` }];
    return wide && shot.seconds < 2 ? [{ level: 'warn', text: `a wide shot of ${shot.seconds} s: a wide needs 2 s or more` }] : [];
  },
  'too long': ({ shot }) => (shot.seconds > CLIP_MOST ? [{ level: 'warn', text: `lasts ${shot.seconds} s, and a model follows a clip closely for ${CLIP_MOST} s at most: cut it in two` }]
    : shot.seconds > HELD ? [{ level: 'warn', text: `holds one picture for ${shot.seconds} s, which feels slow: cut to something closer on the way` }] : []),
  'subject not seen': ({ frames, main, fps }) => {
    if (!main) return [{ level: 'fail', text: 'nobody from the cast is in the picture' }];
    const gone = frames.map((f, i) => [i, f.objects[main]]).filter(([, o]) => !o || o.area < 0.0004);
    const share = gone.length / frames.length;
    if (share === 0) return [];
    return [{ level: share > 0.5 ? 'fail' : 'note', text: `${main} is out of the picture for ${pc(share)} of the shot`, at: gone[0][0] / fps }];
  },
  'subject too small': ({ frames, main }) => {
    const most = Math.max(...frames.map((f) => { const o = f.objects[main]; return o ? o.full[3] - o.full[1] : 0; }));
    return main && most > 0 && most < 0.05 ? [{ level: 'warn', text: `${main} is never taller than ${pc(most)} of the frame, so a video model may lose it` }] : [];
  },
  'subject cut by the frame': ({ frames, main, facts }) => {
    const subject = facts.subjects.find((s) => s.main);
    if (!subject || !/wide|full/.test(subject.size[0]) || /^medium/.test(subject.size[0])) return [];
    const o = frames[Math.floor(frames.length / 2)].objects[main];
    if (!o) return [];
    const out = [o.full[0] < -0.01 && 'left', o.full[2] > 1.01 && 'right', o.full[1] < -0.01 && 'top', o.full[3] > 1.01 && 'bottom'].filter(Boolean);
    return out.length && !frames.at(-1).objects[main]?.head ? [] : out.map((edge) => ({ level: 'warn', text: `${main} runs off the ${edge} of the frame in the middle of a ${subject.size[0]}` }));
  },
  headroom: ({ frames, main, fps }) => frames.filter((_, i) => i % 12 === 0).flatMap((f) => {
    const o = f.objects[main];
    if (!o?.head) return [];
    const [, top, , bottom] = o.head;
    const share = bottom - top;
    if (share < 0.24) return [];
    if (top > 0.24) return [{ level: 'warn', text: `${pc(top)} of the frame is empty above ${main}'s head`, at: f.local / fps }];
    if (top > -0.01 && top < 0.015 && share < 0.6) return [{ level: 'warn', text: `the top of the frame touches ${main}'s head`, at: f.local / fps }];
    return [];
  }).slice(0, 1),
  'camera in something': ({ shot, stage, path, fps }) => {
    const everything = collect(stage.scene);
    const paints = [...stage.paints.values()];
    const cast = (pos, way, far) => {
      const ray = new Raycaster(pos, new Vector3(...way).normalize(), 0, far);
      return ray.intersectObjects(everything.filter(visible), false)
        .map((h) => ({ ...h, out: h.face.normal.clone().transformDirection(h.object.matrixWorld).dot(ray.ray.direction) > 0 }));
    };
    // A ray leaves a closed shape as often as it enters it, unless it starts inside. The picture shows
    // no face from behind, so nothing on it tells that the camera is in a house or under the ground.
    const around = (pos, up) => {
      const count = new Map();
      for (const { object, out } of cast(pos, [0.0123, up, 0.0231], Infinity)) count.set(object, (count.get(object) ?? 0) + (out ? 1 : -1));
      return [...count].find(([, n]) => n > 0)?.[0];
    };
    for (const paint of paints) paint.side = THREE.DoubleSide;
    try {
      for (let i = 0; i < path.length; i += 6) {
        const last = path[i - 6];
        stage.at(shot, i / fps);
        const { pos } = path[i];
        const over = last && last.pos.distanceTo(pos) < 0.01 ? null : around(pos, 1);
        if (over) return [{ level: 'fail', text: around(pos, -1) === over ? `the camera is inside ${nameOf(over)}, which cannot be seen from in there` : `the camera is under ${nameOf(over)}, which can only be seen from above`, at: i / fps }];
        for (const way of [[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]]) {
          const [hit] = cast(pos, way, 0.2);
          if (hit) return [{ level: 'fail', text: `the camera is ${Math.round(hit.distance * 100)} cm from ${nameOf(hit.object)}`, at: i / fps }];
        }
      }
    } finally { for (const paint of paints) paint.side = THREE.FrontSide; }
    return [];
  },
  'view blocked': ({ shot, stage, frames, main, fps }) => {
    const thing = stage.things.find((t) => t.name === main);
    if (!thing) return [];
    const others = collect(stage.scene).filter((m) => { for (let n = m; n; n = n.parent) if (n === thing.node) return false; return true; });
    const ray = new Raycaster();
    let hidden = 0;
    let tried = 0;
    let who = '';
    for (let i = 0; i < frames.length; i += 8) {
      if (!frames[i].objects[main]) continue;
      const { pose } = stage.at(shot, i / fps);
      const goal = thing.focus();
      const dir = goal.clone().sub(pose.pos);
      ray.set(pose.pos, dir.clone().normalize());
      ray.far = dir.length() * 0.98;
      const hit = ray.intersectObjects(others, false).find((h) => visible(h.object));
      tried += 1;
      if (hit) { hidden += 1; who = nameOf(hit.object); }
    }
    return tried && hidden / tried > 0.2 ? [{ level: 'warn', text: `${main}'s ${thing.skull ? 'face' : 'middle'} is hidden for ${pc(hidden / tried)} of the shot, behind ${who}` }] : [];
  },
  'stands on nothing': ({ shot, stage, frames, fps }) => {
    const inside = (mesh, thing) => { for (let n = mesh; n; n = n.parent) if (n === thing.node) return true; return false; };
    const ray = new Raycaster();
    const found = [];
    const everything = collect(stage.scene);
    for (const one of stage.things.filter((t) => t.skull)) {
      const others = everything.filter((m) => !inside(m, one));
      for (let i = 0; i < frames.length; i += 6) {
        if (!frames[i].objects[one.name]) continue;
        stage.at(shot, i / fps);
        // What bears them: the ground under their feet, or the seat under somebody who sits.
        const seat = one.seated?.seat ?? null;
        const [part, does, low, above] = seat === null ? ['feet', 'stands', 0, 0.6] : ['hips', 'sits', seat, 0.3];
        ray.set(one.point([0, low + above, 0]), new Vector3(0, -1, 0));
        ray.far = 1.2;
        const [hit] = ray.intersectObjects(others.filter(visible), false);
        const gap = hit ? hit.distance - above : Infinity; // metres of air under them
        if (Math.abs(gap) <= 0.15) continue;
        found.push({ level: 'warn', text: hit ? `${one.name}'s ${part} are ${Math.round(100 * Math.abs(gap))} cm ${gap > 0 ? 'above' : 'inside'} ${nameOf(hit.object)}` : `${one.name} ${does} on nothing`, at: i / fps });
        break;
      }
    }
    return found;
  },
  'hand falls short': ({ shot, stage, frames, fps }) => stage.things.filter((t) => t.limbs).flatMap((one) => {
    let worst = null;
    for (let i = 0; i < frames.length; i += 4) {
      if (!frames[i].objects[one.name]) continue;
      stage.at(shot, i / fps);
      for (const [side, { short }] of Object.entries(one.limbs)) if (short > (worst?.short ?? 0.1)) worst = { side, short, at: i / fps };
    }
    return worst ? [{ level: 'warn', text: `${one.name}'s ${worst.side} hand stops ${Math.round(100 * worst.short)} cm short of what it reaches for`, at: worst.at }] : [];
  }),
  'named but not seen': ({ shot, stage, facts }) => {
    const seen = new Set(facts.subjects.map((s) => s.name));
    return Object.entries(stage.film.cast).filter(([name]) => !seen.has(name)).flatMap(([name, entry]) => {
      const noun = entry.label.split(/ (?:of|with|in|from) /)[0].split(' ').at(-1);
      const beat = shot.action.find((b) => new RegExp(`\\b${noun}\\b`, 'i').test(b.does));
      return beat ? [{ level: 'warn', text: `the action names ${entry.label}, which cannot be seen in this shot: a video model will put it into the picture`, at: beat.at }] : [];
    });
  },
  'too fast to see': ({ path, facts, stage, fps }) => {
    if (facts.camera.moves.some((m) => m.pace || /whip/.test(m.name))) return [];
    const wide = viewAngle(stage.sensor.w, path[0].lens);
    let most = 0;
    let when = 0;
    for (let i = 6; i < path.length; i += 1) {
      const turn = Math.abs(((path[i].yaw - path[i - 6].yaw + 540) % 360) - 180) * (fps / 6) / wide;
      if (turn > most) { most = turn; when = i / fps; }
    }
    return most > 0.33 ? [{ level: 'warn', text: `the background sweeps ${pc(most)} of the frame width each second, which smears at 24 pictures a second`, at: when }] : [];
  },
  // A video model copies a figure as it stands. The root may ride along on a motorbike or turn on the
  // spot: what counts is whether the body does anything by itself.
  'stiff body': ({ shot, stage, frames, fps }) => (shot.seconds < 2 ? [] : stage.things.filter((t) => t.skull).flatMap((one) => {
    const tall = Math.max(...frames.map(({ objects: { [one.name]: o } }) => (o ? o.full[3] - o.full[1] : 0)));
    if (tall < 0.08) return [];
    const reach = [0, 1].map(() => new Box3());
    for (let i = 0; i < frames.length; i += 6) {
      if (!frames[i].objects[one.name]) continue;
      stage.at(shot, i / fps);
      one.node.updateWorldMatrix(true, true);
      const own = (part, y, z) => one.node.worldToLocal(part.node.localToWorld(new Vector3(0, y * one.h, z * one.h)));
      reach[0].expandByPoint(own(one.trunk, 0.8, 0));
      reach[1].expandByPoint(own(one.neck, 0, 0.1));
    }
    const most = Math.max(...reach.map((box) => box.getSize(new Vector3()).length())) / one.h;
    return most < 0.01 ? [{ level: 'warn', text: `${one.name}'s body does not move for ${shot.seconds} s, and the film will show a mannequin: play a recording, or lean, shift the weight, turn the head` }] : [];
  })),
  'nothing moves': ({ shot, frames, facts, main }) => {
    if (facts.camera.moves.length || shot.seconds <= 4 || !main) return [];
    const at = (f) => f.objects[main]?.box;
    const boxes = frames.map(at).filter(Boolean);
    const spread = (k) => Math.max(...boxes.map((b) => b[k])) - Math.min(...boxes.map((b) => b[k]));
    return boxes.length && Math.max(spread(0), spread(1), spread(2), spread(3)) < 0.05 ? [{ level: 'warn', text: `neither the camera nor ${main} moves for ${shot.seconds} s` }] : [];
  },
  'impossible camera': ({ path, fps }) => {
    let most = 0;
    for (let i = 1; i < path.length; i += 1) most = Math.max(most, path[i].pos.distanceTo(path[i - 1].pos) * fps);
    return most > 14 ? [{ level: 'warn', text: `the camera travels at ${most.toFixed(0)} m/s, faster than any crane or car rig in ordinary use` }] : [];
  },
  'speech too fast': ({ shot }) => shot.says.flatMap((s) => {
    const words = s.line.trim().split(/\s+/).length;
    const rate = words / (s.to - s.at);
    const limit = /hindi|hinglish/i.test(s.language ?? '') ? 3.5 : 3.2;
    if (rate > limit) return [{ level: 'fail', text: `"${s.line}" is ${words} words in ${(s.to - s.at).toFixed(1)} s, over ${limit} words a second`, at: s.at }];
    return s.at < 0.25 || shot.seconds - s.to < 0.25 ? [{ level: 'warn', text: `"${s.line}" sits within a quarter of a second of a cut`, at: s.at }] : [];
  }),
};

// Rules about a cut look at the shots on both sides of it.
function joins(before, after, cast) {
  const found = [];
  const a = before.frames.at(-1);
  const b = after.frames[0];
  if (!a || !b) return found;
  const one = before.path.at(-1);
  const two = after.path[0];
  if (before.main && before.main === after.main && a.objects[before.main] && b.objects[before.main]) {
    const [p, q] = [a.objects[before.main], b.objects[before.main]];
    const from = (path, o) => new Vector3(path.pos.x - o.pos[0], 0, path.pos.z - o.pos[2]).normalize();
    const angle = (Math.acos(Math.min(1, Math.max(-1, from(one, p).dot(from(two, q))))) * 180) / Math.PI;
    const ratio = Math.max(size(p) / size(q), size(q) / size(p));
    if (angle < 30 && ratio < 1.5) found.push({ rule: 'twin cut', level: 'warn', text: `the view of ${before.main} changes by only ${Math.round(angle)}° and ${ratio.toFixed(1)} times in size, so the cut reads as a jump` });
    const facing = (o) => (Math.abs(o.facing) > 20 && Math.abs(o.facing) < 160 ? Math.sign(o.facing) : 0);
    if (facing(p) * facing(q) < 0) found.push({ rule: 'crossed line', level: 'warn', text: `${before.main} faces ${p.facing > 0 ? 'right' : 'left'} before the cut and ${q.facing > 0 ? 'right' : 'left'} after it` });
  }
  // Only what moves about can swap sides. A house that somebody stood in before the cut has not.
  const both = Object.keys(a.objects).filter((name) => b.objects[name] && cast[name].class);
  for (let i = 0; i < both.length; i += 1) {
    for (let j = i + 1; j < both.length; j += 1) {
      const middle = (f, n) => (f.objects[n].box[0] + f.objects[n].box[2]) / 2;
      const [p, q] = [middle(a, both[i]) - middle(a, both[j]), middle(b, both[i]) - middle(b, both[j])];
      if (Math.abs(p) > 0.08 && Math.abs(q) > 0.08 && p * q < 0) found.push({ rule: 'crossed line', level: 'warn', text: `${both[i]} and ${both[j]} swap sides of the frame at the cut` });
    }
  }
  return found;
}

export function check(stage, studies, facts) {
  const { fps } = stage.film;
  const shots = studies.map((study, i) => {
    const allowed = new Set(study.shot.allow ?? []);
    const context = { ...study, stage, facts: facts[i], fps };
    const found = Object.entries(RULES).flatMap(([rule, test]) => test(context).map((f) => ({ rule, ...f })));
    if (i > 0) found.push(...joins(studies[i - 1], study, stage.film.cast));
    return { index: study.shot.index, id: study.shot.id, found: found.map((f) => ({ ...f, at: f.at === undefined ? null : Number(f.at.toFixed(2)),
      level: allowed.has(f.rule) ? 'allowed' : f.level })) };
  });
  const count = (level) => shots.reduce((sum, s) => sum + s.found.filter((f) => f.level === level).length, 0);
  return { format: 'previs-check/1', film: stage.film.name, fails: count('fail'), warnings: count('warn'), seconds_a_shot: Number((stage.film.seconds / shots.length).toFixed(1)), rules: [...Object.keys(RULES), 'twin cut', 'crossed line'], shots };
}

export function checkText(report) {
  const lines = [`# Draft check: ${report.film}`, '', `${report.fails} to fix, ${report.warnings} to look at. ${report.shots.length} shots, ${report.seconds_a_shot} s each on average.`, ''];
  for (const shot of report.shots) {
    for (const f of shot.found) lines.push(`- **${f.level}** shot ${shot.index} (${shot.id})${f.at === null ? '' : ` at ${f.at} s`}: ${f.text} [${f.rule}]`);
  }
  if (!report.shots.some((s) => s.found.length)) lines.push('No faults found by the rules. They cannot judge the story or the performance: look at the frames.');
  return `${lines.join('\n')}\n`;
}
