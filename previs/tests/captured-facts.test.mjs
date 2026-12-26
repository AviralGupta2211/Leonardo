// What the prompt and the draft checker learn from a figure, without drawing any frames.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { measure } from '../kit/measure.js';
import { Stage } from '../kit/stage.js';
import { check } from '../lib/check.mjs';
import { factsOf, study } from '../lib/facts.mjs';
import { compile } from '../lib/prompt.mjs';
import runs from '../moves/run.js';
import { small } from './small.js';

function yard(act, { frames = 96, fps = 24, height = 1.7 } = {}) {
  return new Stage(small({
    fps,
    build(k) {
      k.set('yard').box({ size: [20, 0.2, 20], at: [0, -0.1, 0] });
      k.person('maya', { captured: true, height });
    },
    shots: ([walk]) => [{ ...walk, seconds: frames / fps, action: [],
      act(t, { maya }) { act(Math.round(t * fps), maya); } }],
  }));
}

function read(stage) {
  const studies = study(stage);
  const facts = studies.map((s) => factsOf(stage, s));
  const report = check(stage, studies, facts);
  const stiff = report.shots[0].found.some((f) => f.rule === 'stiff body');
  const text = compile(stage.film, facts, { shots: [1] }).text;
  return { subject: facts[0].subjects[0], stiff, text };
}

test('twelve frames of a real run between the scenery samples reach the prompt', () => {
  const { subject, text } = read(yard((i, maya) => {
    if (i >= 1 && i <= 12) maya.perform(runs, i / 16);
  }));
  assert.equal(subject.recorded, true);
  assert.match(text, /the red figure was recorded from a real person: copy every step/);
  assert.doesNotMatch(text, /stiff stand-in/);
});

test('five frames of a run between the old body checks count as movement', () => {
  const { stiff, subject } = read(yard((i, maya) => {
    if (i >= 1 && i <= 5) maya.perform(runs, i / 16);
  }));
  assert.equal(stiff, false);
  assert.equal(subject.recorded, true);
});

test('a frozen recording is still recorded and can look stiff on a moving root', () => {
  const { subject, stiff, text } = read(yard((i, maya) => {
    maya.at([i / 30 - 1, 0, 0], i * 4).perform(runs, 0.25);
  }));
  assert.equal(subject.recorded, true);
  assert.match(text, /was recorded/);
  assert.ok(subject.travel > 0.1);
  assert.equal(stiff, true);
});

test('arm motion and a turning, travelling root leave a rigid torso and head stiff', () => {
  const { subject, stiff } = read(yard((i, maya) => {
    maya.at([i / 30 - 1, 0, 0], 5 * i).reachLocal('left', [0.3, 1, 0.25 * Math.sin(i)]);
  }));
  assert.ok(subject.travel > 0.1);
  assert.equal('recorded' in subject, false);
  assert.equal(stiff, true);
});

test('the duration and size limits apply to stiffness alone', () => {
  for (const [frames, z] of [[47, 0], [48, -50]]) {
    const { subject, stiff } = read(yard((i, maya) => {
      maya.at([0, 0, z]).perform(runs, 0.4);
    }, { frames }));
    assert.equal(subject.height[0] < 0.08, z === -50);
    assert.equal(subject.recorded, true);
    assert.equal(stiff, false);
  }
});

test('offscreen and hidden performances cannot describe the visible pose', () => {
  const { subject, text, stiff } = read(yard((i, maya) => {
    if (i === 0) maya.perform(runs, 0.2).show(false);
    if (i === 24) maya.at([40, 0, 0]).perform(runs, 0.4);
  }));
  assert.equal('recorded' in subject, false);
  assert.match(text, /stiff stand-in/);
  assert.equal(stiff, true);
});

test('a single visible head turn counts even without capture', () => {
  const { subject, stiff } = read(yard((i, maya) => maya.look(i === 95 ? 20 : 0)));
  assert.equal(stiff, false);
  assert.equal('recorded' in subject, false);
});

test('movement is measured in body heights on either side of one percent', () => {
  // At these heights normalising a displacement can round an exact 1% down.
  const cases = [[2, 0.00999, 'x'], [1.29, 0.01, 'x'], [1.22, 0.01, 'y'], [1.7, 0.01001, 'z']];
  for (const [height, shift, axis] of cases) {
    const result = read(yard((i, maya) => {
      if (i === 13) maya.trunk.node.position[axis] = shift * height;
    }, { height, frames: 60, fps: 30000 / 1001 }));
    assert.equal(result.stiff, shift < 0.01, `height ${height}, shift ${shift}`);
  }
});

test('a distant glimpse below the subject cutoff supplies neither recording nor motion', () => {
  const stage = yard((i, maya) => {
    if (i === 24) maya.at([0, 0, -120]).perform(runs, 0.4);
  });
  const { area } = measure(stage, stage.frame(24), 24).objects.maya;
  assert.ok(area > 0 && area < 0.0003);
  const { subject, stiff } = read(stage);
  assert.equal('recorded' in subject, false);
  assert.equal(stiff, true);
});

test('a recording belongs only to the person and shot where it was seen', () => {
  const stage = new Stage(small({
    fps: 6,
    cast: { jo: { class: 'person', colour: '#3344cc' } },
    build(k) {
      k.person('maya', { captured: true });
      k.person('jo', { captured: true });
    },
    shots: ([walk]) => ['first', 'second'].map((id) => ({
      ...walk, id, seconds: 2, action: [],
      act(t, { maya, jo }) {
        maya.at([-1, 0, 0]);
        jo.at([1, 0, 0]);
        if (id === 'second' && t === 1 / 6) jo.perform(runs, 0.5);
      },
    })),
  }));
  const studies = study(stage);
  const facts = studies.map((s) => factsOf(stage, s));
  const recorded = (s) => s.subjects.filter((o) => o.recorded).map((o) => o.name);
  assert.deepEqual(facts.map(recorded), [[], ['jo']]);
  const report = check(stage, studies, facts);
  const warnings = report.shots[1].found.filter((f) => f.rule === 'stiff body');
  assert.equal(warnings.length, 1);
  assert.match(warnings[0].text, /^maya's body/);
  const frame = studies[1].frames[1];
  assert.deepEqual(frame, measure(stage, stage.frame(13), 13));
  const fields = Object.keys(facts[0].subjects[1]);
  assert.deepEqual(Object.keys(facts[1].subjects[1]), [...fields, 'recorded']);
});

test('study poses each frame once, including when the main figure leaves view', () => {
  for (const automatic of [false, true]) {
    const calls = [];
    const stage = yard((i, maya) => {
      calls.push(i);
      if (i === 1) maya.at([40, 0, 0]).perform(runs, 0.3);
      if (i === 2) maya.show(false);
    }, { frames: 4 });
    if (automatic) delete stage.film.shots[0].main;
    const [shot] = study(stage);
    assert.deepEqual(calls, [0, 1, 2, 3]);
    assert.equal(shot.main, 'maya');
    // The midpoint of a playing figure can follow its captured hips. Read a fresh
    // pose after counting the study calls so the expected height follows that policy.
    stage.frame(1);
    const y = stage.things.find((t) => t.name === 'maya').middle().y;
    assert.ok(Number.isFinite(y) && y > 0);
    assert.deepEqual(shot.subject[1], { x: 40, y, z: 0 });
    assert.deepEqual(shot.subject[2], { x: 0, y: 0.85, z: 0 });
  }
});

test('the tail used to identify a drawing contributes no movement or recording', () => {
  const { stiff, subject } = read(yard((i, maya) => {
    if (i >= 48) maya.perform(runs, i / 16);
  }, { frames: 48 }));
  assert.equal(stiff, true);
  assert.equal('recorded' in subject, false);
});

test('the checker needs no extra poses for a two-second body check', () => {
  function count(fps) {
    const stage = yard(() => {}, { frames: 48, fps });
    const studies = study(stage);
    const facts = studies.map((s) => factsOf(stage, s));
    const at = stage.at.bind(stage);
    let calls = 0;
    stage.at = (shot, t) => {
      assert.ok(t >= 0 && t < shot.seconds);
      calls += 1;
      return at(shot, t);
    };
    check(stage, studies, facts);
    return calls;
  }
  // Identical frames, but the second shot is too short for the stiffness rule.
  assert.equal(count(24), count(25));
});
