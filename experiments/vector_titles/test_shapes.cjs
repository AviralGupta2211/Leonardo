"use strict";
const assert = require("node:assert/strict");
const { test } = require("node:test");
const { mock, rehearse } = require("./fixture.cjs");

// Deliberately asymmetric synthetic geometry, with a fallback distinct from all blade keys.
function layout() {
    const layers = Array.from({ length: 27 }, (_, i) => {
        const section = i < 10 ? "shutter" : i < 15 ? "word" : "caption";
        const letter = section === "word" ? [0, 1, 1, 2, 3][i - 10] : -1;
        const blade = i > 0 && i < 10, dot = i === 19 || i === 24;
        const closed = i === 0 || dot;
        const points = closed ? [[-1, 2], [3, 1], [0.5, -4]] : [[-3, -1], [4, 2]];
        const keys = Array.from({ length: 84 }, (_, j) => {
            const t = Math.min(j, 16);
            const key = { frame: 277 + j, position: [718.5 + i, 330 - t], opacity: t / 16 };
            if (blade) key.points = [[-i, t], [t + 0.75, -11.5]];
            return key;
        });
        return { name: "Path " + i, section, letter, palette: i % 2 ? "primary" : "accent",
            color: [255, i, 123], width: dot ? 0 : i + 1.25, closed, points, keys };
    });
    return { version: 1, width: 1920, height: 1080, fps: 24, count: 360, first: 277, last: 360, layers };
}

test("reconstruct all layers, stroke and fill controls, local geometry and held samples", () => {
    const plan = layout();
    assert.deepEqual(rehearse(plan), plan);
    plan.layers[11].keys[23].position[0] -= 3.25;
    plan.layers[1].keys[10].points[0][0] += 0.125;
    plan.layers[19].color[0] = 11;
    assert.deepEqual(rehearse(plan), plan);
});

test("fractional fades survive the percent conversion", () => {
    const plan = layout();
    for (const layer of plan.layers)
        for (const key of layer.keys) key.opacity = (key.frame - 277) / 83;
    for (const layer of rehearse(plan).layers)
        for (const key of layer.keys)
            assert.ok(Math.abs(key.opacity - (key.frame - 277) / 83) <= Number.EPSILON);
});

test("stack, one-based samples, exclusive end, percent opacity and keyed paths", () => {
    const { run, comps, undo } = mock(layout());
    run();
    assert.deepEqual(undo, ["begin", "end"]);
    const [{ stack, duration, frameRate }] = comps;
    assert.deepEqual([duration, frameRate, stack.length], [15, 24, 27]);
    assert.deepEqual([stack[0].name, stack[26].name], ["Path 26", "Path 0"]);
    const blade = stack[25];
    assert.deepEqual([blade.inPoint, blade.outPoint], [11.5, 15]);
    const keys = blade.transform["ADBE Opacity"].keys;
    assert.deepEqual([keys[0].time, keys[8].value, keys[83].time, keys[83].value],
        [11.5, 50, 359 / 24, 100]);
    const paths = stack.map(layer => layer.vectors[0]["ADBE Vector Shape"].keys);
    assert.equal(paths.filter(p => p.length === 84).length, 9);
    assert.equal(paths.filter(p => p.length === 0).length, 18);
    assert.deepEqual(paths[25][8].value.vertices, [[-1, 8], [8.75, -11.5]]);
});

test("missing layout or non-fresh project fails before undo or composition creation", () => {
    for (const state of [null, { file: {} }, { numItems: 1 }, { revision: 2 }, { revision: undefined }]) {
        const m = mock(layout());
        m.app.project = state && Object.assign(m.app.project, state);
        assert.throws(m.run, /new, empty, unsaved/);
        assert.deepEqual([m.undo, m.comps], [[], []]);
    }
    const m = mock(null);
    assert.throws(m.run, /packaged IRIS/);
    assert.deepEqual([m.undo, m.comps], [[], []]);
});

test("host creation and late shape errors propagate and leave no partial composition", () => {
    for (const stage of ["comp", "layer"]) {
        const m = mock(layout()), items = m.app.project.items;
        const add = items.addComp, problem = new Error(stage);
        items.addComp = (...args) => {
            if (stage === "comp") throw problem;
            const comp = add(...args), draw = comp.layers.addShape;
            comp.layers.addShape = () => {
                if (comp.stack.length === 12) throw problem;
                return draw();
            };
            return comp;
        };
        assert.throws(m.run, error => error === problem);
        assert.deepEqual(m.undo, ["begin", "end"]);
        assert.deepEqual(m.comps, []);
    }
});

test("bad clock, missing motion sample and mistimed key each roll back", () => {
    for (const [fault, expected] of [
        ["clock", /composition format/], ["missing", /Missing IRIS keys/], ["shifted", /key time/]
    ]) {
        const plan = layout();
        if (fault === "missing") delete plan.layers[9].keys[33].points;
        if (fault === "shifted") plan.layers[26].keys[40].frame += 0.5;
        const m = mock(plan), items = m.app.project.items, add = items.addComp;
        if (fault === "clock")
            items.addComp = (...args) => Object.assign(add(...args), { frameRate: 23.976 });
        assert.throws(m.run, expected);
        assert.deepEqual(m.undo, ["begin", "end"]);
        assert.deepEqual(m.comps, []);
    }
});

test("failed removal reports both errors and closes the group", () => {
    const m = mock(layout()), items = m.app.project.items, add = items.addComp;
    items.addComp = (...args) => Object.assign(add(...args), {
        pixelAspect: 2, remove() { throw Error("removal refused"); }
    });
    assert.throws(m.run, /composition format.*removal refused/);
    assert.deepEqual(m.undo, ["begin", "end"]);
    assert.equal(m.comps.length, 1);
});

test("indexed sibling insertion invalidates a cached path handle in the double", () => {
    const m = mock(layout());
    m.run();
    const contents = m.comps[0].stack[0].property("ADBE Root Vectors Group");
    const old = contents.property(1).property("ADBE Vector Shape");
    contents.addProperty("ADBE Vector Graphic - Fill");
    assert.throws(() => old.setValue({}), /Stale vector property/);
});
