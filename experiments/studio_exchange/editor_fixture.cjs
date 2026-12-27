"use strict";
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { createHash } = require("node:crypto");
const { runInNewContext } = require("node:vm");

// Only the reviewed sibling template and these two literals enter the mock.

const template = readFileSync(join(__dirname, "edit.jsx"), "utf8");
const marker = "/*__LAYOUT__*/null";
assert.equal(template.split(marker).length, 2);

const shot = (name, folder, first, last) => ({ name, folder, first, last });
const forge = {
    film: "Forge", size: [1920, 1080], fps: 24, frames: 96,
    shots: [shot("Survey", "Shots/01", 1, 39), shot("Contact", "Shots/02", 37, 72),
            shot("Drive", "Shots/03", 73, 96)],
    cuts: [1, 37, 73], revised: [1, 40, 73], title: null,
    audio: ["Mix.wav", "Bearings.wav", "Mesh.wav"]
};
const iris = {
    film: "Iris", size: [1920, 1080], fps: 24, frames: 360,
    shots: [shot("Signature", "Shots/01", 1, 64), shot("Focus", "Shots/02", 57, 136),
            shot("Pupil", "Shots/03", 129, 208), shot("Lock", "Shots/04", 201, 280),
            shot("Portrait", "Shots/05", 273, 360)],
    cuts: [1, 61, 133, 205, 277], revised: [1, 65, 133, 205, 277],
    title: shot("Titles", "Titles", 277, 360),
    audio: ["Mix.wav", "Air.wav", "Focus.wav", "Blades.wav", "Mount.wav", "Contacts.wav"]
};

const png = (clip, frame = clip.first) => clip.folder + "/" + String(frame).padStart(4, "0") + ".png";

function mock(plan, missing) {
    const files = new Set(), checked = new Set(), media = new Map();
    const imports = [], comps = [], undo = [];
    for (const clip of plan.shots.concat(plan.title || [])) {
        for (let f = clip.first; f <= clip.last; f++) files.add(png(clip, f));
        media.set(png(clip), {
            width: 1920, height: 1080, pixelAspect: 1, count: clip.last - clip.first + 1,
            mainSource: { conformFrameRate: 30, hasAlpha: clip === plan.title },
            get frameRate() { return this.mainSource.conformFrameRate; },
            get duration() { return this.count / this.frameRate; }
        });
    }
    for (const name of plan.audio) {
        files.add("Sound/" + name);
        media.set("Sound/" + name, {
            name, hasAudio: true, hasVideo: false, duration: plan.frames * 2000 / 48000
        });
    }

    const root = "Test%20Package", $ = { fileName: root + "/Edit.jsx" };
    function File(name) {
        if (name === $.fileName) return { parent: { fullName: root } };
        assert.ok(name.startsWith(root + "/"));
        const path = name.slice(root.length + 1);
        return { path, get exists() { checked.add(path); return files.has(path) && path !== missing; } };
    }
    function ImportOptions(file) { this.file = file; this.sequence = false; }
    function importFile(options) {
        assert.deepEqual(undo, ["begin"]);
        const path = options.file.path, source = media.get(path);
        assert.ok(source, path);
        assert.equal(options.sequence, !!source.mainSource);
        if (options.sequence) assert.equal(options.forceAlphabetical, false);
        imports.push(path);
        return source;
    }
    function addComp(name, width, height, pixelAspect, duration, frameRate) {
        assert.deepEqual(undo, ["begin"]);
        const stack = [];
        function insert(layer) { stack.unshift(layer); return layer; }
        const layers = {
            add: source => insert({ source, enabled: true, audioEnabled: true }),
            addText: text => insert({ text, enabled: true })
        };
        const comp = { name, width, height, pixelAspect, duration, frameRate, layers, stack };
        comps.push(comp);
        return comp;
    }
    const app = {
        project: { file: null, numItems: 0, revision: 1, importFile, items: { addComp } },
        beginUndoGroup() {
            assert.deepEqual(checked, files);
            assert.equal(imports.length + comps.length, 0);
            undo.push("begin");
        },
        endUndoGroup() { undo.push("end"); }
    };
    const script = template.replace(marker, JSON.stringify(plan));
    const run = () => runInNewContext(script,
        { app, $, File, ImportOptions, AlphaMode: { STRAIGHT: 1 } });
    return { run, app, media, imports, comps, undo, script };
}

// Resolve the clocks of the simulated layers. Never read or execute a script from a package.
function resolve(plan) {
    const { run, media, comps, script } = mock(plan);
    run();
    const source = new Map([...media].map(([path, item]) => [item, path]));
    const sha256 = createHash("sha256").update(script).digest("hex");
    const edits = {};
    for (const comp of comps) {
        const count = Math.round(comp.duration * comp.frameRate);
        const timeline = [];
        for (let f = 0; f < count; f++) {
            const paths = [];
            for (const layer of comp.stack) {
                if (!layer.enabled || f < Math.round(layer.inPoint * comp.frameRate) ||
                    f >= Math.round(layer.outPoint * comp.frameRate)) continue;
                const name = source.get(layer.source);
                const index = f - Math.round(layer.startTime * comp.frameRate);
                if (layer.source.hasAudio) {
                    if (!layer.audioEnabled) continue;
                    assert.equal(index, f);
                    paths.push(name);
                } else {
                    assert.ok(index >= 0 && index < layer.source.count);
                    paths.push(name.replace(/(\d{4})\.png$/, (_, first) =>
                        String(Number(first) + index).padStart(4, "0") + ".png"));
                }
            }
            timeline.push(paths);
        }
        edits[comp.name] = timeline;
    }
    return { sha256, edits };
}

module.exports = { mock, png, forge, iris, resolve };
if (require.main === module) {
    assert.equal(process.argv.length, 3);
    const plan = [forge, iris].find(p => p.film === process.argv[2]);
    assert.ok(plan, "Expected Forge or Iris");
    process.stdout.write(JSON.stringify(resolve(plan)) + "\n");
}
