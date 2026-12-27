"use strict";
const assert = require("node:assert/strict");
const { test } = require("node:test");
const { mock, png, forge, iris, resolve } = require("./editor_fixture.cjs");
assert.equal(process.argv.length, 2, "Run test_editor.cjs without arguments");

test("resolve the actual layers at both handle changes", () => {
    for (const [plan, a, b] of [[forge, 37, 40], [iris, 61, 65]]) {
        const { Original, Revision } = resolve(plan).edits;
        assert.equal(Original.length, plan.frames);
        assert.equal(Revision.length, plan.frames);
        for (let f = 1; f <= plan.frames; f++) {
            const changed = f >= a && f < b;
            assert.equal(Original[f-1].at(-1), "Sound/Mix.wav");
            assert.equal(Revision[f-1].at(-1), "Sound/Mix.wav");
            if (changed) {
                assert.equal(Original[f-1][0], png(plan.shots[1], f));
                assert.equal(Revision[f-1][0], png(plan.shots[0], f));
            } else assert.deepEqual(Original[f-1], Revision[f-1]);
            if (plan.title && f >= 277) assert.equal(Original[f-1][0], png(plan.title, f));
        }
    }
});

function times(layer, origin, start, stop) {
    assert.deepEqual([layer.startTime, layer.inPoint, layer.outPoint], [origin / 24, start / 24, stop / 24]);
}

for (const plan of [forge, iris]) test(plan.film + " reuses full sources across both cuts", () => {
    const { run, media, imports, comps, undo } = mock(plan);
    run();
    assert.deepEqual(undo, ["begin", "end"]);
    assert.deepEqual(imports.sort(), [...media.keys()].sort());
    assert.deepEqual(comps.map(c => c.name), ["Original", "Revision"]);
    for (const [index, comp] of comps.entries()) {
        assert.deepEqual([comp.width, comp.height, comp.pixelAspect,
                          comp.frameRate, comp.duration, comp.displayStartTime],
                         [1920, 1080, 1, 24, plan.frames / 24, 0]);
        const [text, ...layers] = comp.stack;
        const first = plan.title ? 276 : 0;
        assert.equal(text.text, plan.film.toUpperCase());
        assert.equal(text.enabled, false);
        times(text, first, first, plan.frames);
        if (plan.title) {
            const title = layers.shift();
            assert.equal(title.source, media.get("Titles/0277.png"));
            assert.equal(title.source.duration, 84 / 24);
            assert.equal(title.source.mainSource.alphaMode, 1);
            assert.equal(title.enabled, true);
            times(title, 276, 276, 360);
        }
        const edges = (index ? plan.revised : plan.cuts).map(f => f - 1).concat(plan.frames);
        for (const [i, clip] of plan.shots.entries()) {
            const layer = layers.shift();
            assert.equal(layer.source, media.get(png(clip)));
            assert.equal(layer.source.name, clip.name);
            assert.equal(layer.source.duration, (clip.last - clip.first + 1) / 24);
            assert.equal(layer.enabled, true);
            times(layer, clip.first - 1, edges[i], edges[i + 1]);
        }
        assert.equal(layers.length, plan.audio.length);
        for (const [i, layer] of layers.entries()) {
            assert.equal(layer.source, media.get("Sound/" + plan.audio[i]));
            assert.equal(layer.audioEnabled, i === 0);
            times(layer, 0, 0, plan.frames);
        }
    }
});

test("preflight rejects missing handles, title frames and muted stems before any edits", () => {
    for (const path of ["Shots/02/0058.png", "Titles/0311.png", "Sound/Contacts.wav"]) {
        const m = mock(iris, path);
        assert.throws(m.run, { message: "Missing " + path });
        assert.equal(m.undo.length + m.imports.length + m.comps.length, 0);
    }
});

test("requires a fresh project", () => {
    for (const state of [{ numItems: 1 }, { file: {} }, { revision: 2 }, null]) {
        const m = mock(forge);
        m.app.project = state && Object.assign(m.app.project, state);
        assert.throws(m.run, /new, empty, unsaved/);
        assert.equal(m.undo.length + m.imports.length + m.comps.length, 0);
    }
});

test("bad imports abort before assembly and close the undo group", () => {
    for (const [path, change, error] of [
        ["Shots/01/0001.png", s => s.width--, /Picture format/],
        ["Shots/02/0057.png", s => s.count++, /Picture format/],
        ["Titles/0277.png", s => s.mainSource.hasAlpha = false, /title alpha/],
        ["Sound/Mix.wav", s => s.duration -= 1 / 48000, /Audio format/]
    ]) {
        const m = mock(iris);
        change(m.media.get(path));
        assert.throws(m.run, error);
        assert.deepEqual(m.undo, ["begin", "end"]);
        assert.equal(m.comps.length, 0);
    }
});

test("an incorrect composition clock stops assembly inside the undo group", () => {
    const m = mock(forge);
    const items = m.app.project.items, add = items.addComp;
    items.addComp = (...args) => Object.assign(add(...args), { frameRate: 23.976 });
    assert.throws(m.run, /timing mismatch in Original/);
    assert.deepEqual(m.undo, ["begin", "end"]);
    assert.equal(m.comps.length, 1);
});
