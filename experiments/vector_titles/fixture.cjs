"use strict";
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { Script } = require("node:vm");

// Compile only this reviewed sibling. The VM receives data through a binding.
const template = readFileSync(join(__dirname, "shapes.jsx"), "utf8");
const marker = "/*__LAYOUT__*/null";
assert.equal(template.split(marker).length, 2);
const script = new Script(template.replace(marker, "samples"), { filename: "shapes.jsx" });

function channels(...names) {
    return Object.fromEntries(names.map(name => ["ADBE " + name, { keys: [] }]));
}

function group(fields, check = () => {}) {
    return {
        set name(value) { check(); fields.name = value; },
        property(name) {
            check();
            assert.ok(Object.hasOwn(fields, name), name);
            const channel = fields[name], keys = channel.keys;
            return {
                get dimensionsSeparated() { return channel.dimensionsSeparated; },
                set dimensionsSeparated(value) { channel.dimensionsSeparated = value; },
                setValue(value) {
                    check();
                    assert.equal(keys.length, 0);
                    channel.value = structuredClone(value);
                },
                setValueAtTime(time, value) {
                    check();
                    assert.ok(!channel.dimensionsSeparated);
                    assert.ok(!keys.length || time > keys.at(-1).time);
                    keys.push({ time, value: structuredClone(value) });
                },
                get numKeys() { check(); return keys.length; },
                keyTime(i) { check(); return keys[i - 1].time; },
                setInterpolationTypeAtKey(i, incoming, outgoing) {
                    check();
                    keys[i - 1].interpolation = [incoming, outgoing];
                }
            };
        }
    };
}

function shapeLayer() {
    const transform = channels("Anchor Point", "Position", "Opacity"), vectors = [];
    // Exercise the preference for separate position dimensions on new layers.
    transform["ADBE Position"].dimensionsSeparated = true;
    const contents = {
        addProperty(match) {
            let fields;
            switch (match) {
                case "ADBE Vector Shape - Group": fields = channels("Vector Shape"); break;
                case "ADBE Vector Graphic - Fill":
                    fields = channels("Vector Fill Color", "Vector Fill Opacity");
                    break;
                case "ADBE Vector Graphic - Stroke":
                    fields = channels("Vector Stroke Color", "Vector Stroke Opacity",
                        "Vector Stroke Width", "Vector Stroke Line Cap", "Vector Stroke Line Join");
                    break;
                default: assert.fail(match);
            }
            vectors.push(fields);
            return this.property(vectors.length);
        },
        property(index) {
            const generation = vectors.length;
            assert.ok(vectors[index - 1]);
            return group(vectors[index - 1],
                () => assert.equal(vectors.length, generation, "Stale vector property"));
        }
    };
    return {
        transform, vectors,
        property(name) {
            if (name === "ADBE Root Vectors Group") return contents;
            assert.equal(name, "ADBE Transform Group");
            return group(transform);
        }
    };
}

// Expose the double for fault injection. Callers cannot supply a script.
function mock(plan) {
    const comps = [], undo = [];
    function addComp(name, width, height, pixelAspect, duration, frameRate) {
        assert.deepEqual(undo, ["begin"]);
        const stack = [];
        const comp = {
            name, width, height, pixelAspect, duration, frameRate, stack,
            layers: {
                addShape() {
                    assert.deepEqual(undo, ["begin"]);
                    stack.unshift(shapeLayer());
                    return stack[0];
                }
            },
            remove() {
                assert.deepEqual(undo, ["begin"]);
                assert.equal(comps.pop(), comp);
            }
        };
        comps.push(comp);
        return comp;
    }
    const app = {
        project: { file: null, numItems: 0, revision: 1, items: { addComp } },
        beginUndoGroup() { undo.push("begin"); },
        endUndoGroup() { undo.push("end"); }
    };
    const run = () => script.runInNewContext({
        app, samples: structuredClone(plan), Shape: class Shape {},
        KeyframeInterpolationType: { HOLD: "hold" }
    }, { contextCodeGeneration: { strings: false, wasm: false } });
    return { run, app, comps, undo };
}

function readLayer(layer, fps, first, last) {
    assert.deepEqual([layer.startTime, layer.inPoint, layer.outPoint, layer.motionBlur],
        [0, (first - 1) / fps, last / fps, false]);
    const { transform, vectors, name } = layer;
    assert.deepEqual(transform["ADBE Anchor Point"].value, [0, 0]);
    assert.equal(vectors.length, 2);
    const [outline, paint] = vectors, path = outline["ADBE Vector Shape"];
    assert.equal(outline.name, name);
    const stroke = paint["ADBE Vector Stroke Width"];
    const prefix = stroke ? "ADBE Vector Stroke " : "ADBE Vector Fill ";
    if (stroke) {
        assert.equal(paint[prefix + "Line Cap"].value, 1);
        assert.equal(paint[prefix + "Line Join"].value, 2);
        assert.ok(stroke.value > 0);
    }
    assert.equal(paint[prefix + "Opacity"].value, 100);
    const rgba = paint[prefix + "Color"].value;
    assert.equal(rgba.length, 4);
    assert.equal(rgba[3], 1);
    const color = rgba.slice(0, 3).map(x => x * 255);
    const closed = path.value.closed;
    function vertices(shape) {
        const zeros = shape.vertices.map(() => [0, 0]);
        assert.equal(shape.closed, closed);
        assert.deepEqual(shape.inTangents, zeros);
        assert.deepEqual(shape.outTangents, zeros);
        return shape.vertices;
    }
    function sample(channel, frame) {
        assert.equal(channel.keys.length, last - first + 1);
        const key = channel.keys[frame - first];
        assert.equal(key.time, (frame - 1) / fps);
        assert.deepEqual(key.interpolation, ["hold", "hold"]);
        return key.value;
    }
    const keys = [];
    for (let frame = first; frame <= last; frame++) {
        const position = sample(transform["ADBE Position"], frame);
        const opacity = sample(transform["ADBE Opacity"], frame) / 100;
        const key = { frame, position, opacity };
        if (path.keys.length) key.points = vertices(sample(path, frame));
        keys.push(key);
    }
    const [section, letter, palette] = layer.comment.split(" ");
    return { name, section, letter: Number(letter), palette, color, width: stroke ? stroke.value : 0,
        closed, points: vertices(path.value), keys };
}

// Return the canonical v1 layout in draw order, reconstructed from recorded writes.
// Layer comments carry section, letter and palette. Layer points record the initial
// assignment even when keys override it. Compare opacity with 1e-12 tolerance.
function rehearse(plan) {
    const { run, comps, undo } = mock(plan);
    run();
    assert.deepEqual(undo, ["begin", "end"]);
    assert.equal(comps.length, 1);
    const { width, height, frameRate: fps, duration, pixelAspect, displayStartTime,
        motionBlur, stack } = comps[0];
    assert.deepEqual([pixelAspect, displayStartTime, motionBlur], [1, 0, false]);
    const first = 1 + stack[0].inPoint * fps, last = stack[0].outPoint * fps;
    const layers = stack.reverse().map(layer => readLayer(layer, fps, first, last));
    return { version: 1, width, height, fps, count: duration * fps, first, last, layers };
}

module.exports = { rehearse, mock };
