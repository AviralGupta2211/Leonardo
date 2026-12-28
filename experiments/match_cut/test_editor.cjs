"use strict";
// node experiments/match_cut/test_editor.cjs
// Rehearse only the sibling script. All paths and headers below live in memory.
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const { Script } = require("node:vm");

assert.equal(process.argv.length, 2, "Run without arguments");
const script = new Script(readFileSync(join(__dirname, "editor.jsx"), "utf8"), {
    filename: "editor.jsx"
});
const root = "/Synthetic%20Cut/";
const mix = "Audio/Mix.wav";
const audio = [mix, ...["case", "latch", "room", "skin", "spring"].map(s => "Audio/Stems/" + s + ".wav")];
const png = (dir, frame) => dir + "/" + String(frame).padStart(4, "0") + ".png";
const live = png("Live", 1), detail = png("Detail", 1);
const AlphaMode = { IGNORE: 1, STRAIGHT: 2 };
const ImportAsType = { FOOTAGE: 3 };

// Deliberately incomplete stubs, with no pixels or samples.
function pictureHeader(alpha) {
    const bytes = Buffer.alloc(64);
    bytes.write("89504e470d0a1a0a0000000d49484452", 0, "hex");
    bytes.writeUInt32BE(1920, 16);
    bytes.writeUInt32BE(1080, 20);
    bytes[24] = alpha ? 16 : 8;
    bytes[25] = alpha ? 6 : 2;
    bytes.write("0000000049454e44ae426082", 52, "hex");
    return { bytes, length: bytes.length };
}

function waveHeader(extended) {
    const stride = extended ? 6 : 4, size = extended ? 40 : 16;
    // Canonical PCM16, or extended PCM24 with odd-sized, padded metadata.
    const bytes = Buffer.alloc(20 + size + (extended ? 10 : 0) + 8);
    const length = bytes.length + 258000 * stride;
    bytes.write("RIFF");
    bytes.writeUInt32LE(length - 8, 4);
    bytes.write("WAVEfmt ", 8);
    bytes.writeUInt32LE(size, 16);
    bytes.writeUInt16LE(extended ? 65534 : 1, 20);
    bytes.writeUInt16LE(2, 22);
    bytes.writeUInt32LE(48000, 24);
    bytes.writeUInt32LE(48000 * stride, 28);
    bytes.writeUInt16LE(stride, 32);
    bytes.writeUInt16LE(stride * 4, 34);
    if (extended) {
        bytes.writeUInt16LE(22, 36);
        bytes.writeUInt16LE(24, 38);
        bytes.writeUInt32LE(3, 40);
        bytes.write("0100000000001000800000aa00389b71", 44, "hex");
        bytes.write("JUNK", 20 + size);
        bytes.writeUInt32LE(1, 24 + size);
    }
    bytes.write("data", bytes.length - 8);
    bytes.writeUInt32LE(length - bytes.length, bytes.length - 4);
    return { bytes, length };
}

function mock() {
    const files = new Map(), media = new Map(), closed = new Set(), opened = new Set();
    const imports = [], comps = [], undo = [];
    const folders = new Map(["", "Live", "Detail", "Audio", "Audio/Stems"].map(s => [s, {}]));
    const hooks = { comp() {}, layer() {} };

    class Folder {
        constructor(fullName) {
            this.fullName = fullName;
            this.name = fullName.split("/").pop();
            const path = fullName.slice(root.length);
            this.exists = folders.has(path);
            this.alias = !!folders.get(path)?.alias;
        }
        getFiles(mask) {
            assert.ok(this.exists && !this.alias);
            return [...files.values()].reverse().filter(file =>
                file.parent.fullName === this.fullName && (!mask || mask === file.name));
        }
    }
    class File {
        constructor(fullName) {
            this.fullName = fullName;
            this.path = fullName.slice(root.length);
            this.name = fullName.split("/").pop();
            this.exists = true;
            this.alias = false;
        }
        get parent() { return new Folder(this.fullName.slice(0, this.fullName.lastIndexOf("/"))); }
        open(mode) {
            assert.equal(mode, "r");
            assert.equal(undo.length, 0);
            assert.ok(this.exists && !this.alias && !opened.has(this.path));
            opened.add(this.path);
            return true;
        }
        seek(offset, origin) {
            assert.equal(origin, 0);
            assert.ok(opened.has(this.path));
            this.position = offset;
            return true;
        }
        read(count) {
            assert.equal(this.encoding, "BINARY");
            assert.ok(count > 0 && count <= 40 && this.position + count <= this.bytes.length);
            const start = this.position;
            this.position += count;
            return this.bytes.toString("latin1", start, this.position);
        }
        close() {
            assert.ok(opened.delete(this.path));
            closed.add(this.path);
            return true;
        }
    }
    function add(path, header) {
        files.set(path, Object.assign(new File(root + path), header));
    }
    for (const [dir, count, hasAlpha] of [["Live", 142, false], ["Detail", 27, true]]) {
        for (let frame = 1; frame <= count; frame++) add(png(dir, frame), pictureHeader(hasAlpha));
        const path = png(dir, 1);
        media.set(path, {
            path, count, width: 1920, height: 1080, pixelAspect: 1, hasVideo: true, hasAudio: false,
            mainSource: {
                hasAlpha, isStill: false, conformFrameRate: 30,
                alphaMode: hasAlpha ? AlphaMode.STRAIGHT : AlphaMode.IGNORE
            },
            get frameRate() { return this.mainSource.conformFrameRate; },
            get duration() { return this.count / this.frameRate; }
        });
    }
    for (const path of audio) {
        add(path, waveHeader(path === audio[1]));
        media.set(path, {
            path, name: files.get(path).name, hasAudio: true, hasVideo: false, duration: 258000 / 48000
        });
    }

    class ImportOptions {
        constructor(file) { this.file = file; }
        canImportAs(type) { return type === ImportAsType.FOOTAGE && !this.file.unsupported; }
    }
    function importFile(input) {
        assert.deepEqual(undo, ["begin"]);
        const path = input.file.path, item = media.get(path);
        assert.ok(item, path);
        assert.equal(input.importAs, ImportAsType.FOOTAGE);
        assert.equal(input.sequence, path.endsWith(".png"));
        if (input.sequence) assert.equal(input.forceAlphabetical, false);
        imports.push(path);
        app.project.numItems++;
        app.project.revision++;
        app.project.dirty = true;
        return item;
    }
    function addComp(name, width, height, pixelAspect, duration, frameRate) {
        assert.deepEqual(undo, ["begin"]);
        const stack = [];
        const layers = {
            add(source) {
                const layer = {
                    source, enabled: true, audioEnabled: source.path !== mix, stretch: 100,
                    timeRemapEnabled: false, scale: Object.freeze([100, 100]),
                    property(group) {
                        assert.equal(group, "ADBE Transform Group");
                        return { property: key => {
                            assert.equal(key, "ADBE Scale");
                            return { value: this.scale };
                        } };
                    }
                };
                hooks.layer(layer);
                stack.unshift(layer);
                return layer;
            }
        };
        const comp = { name, width, height, pixelAspect, duration, frameRate, layers, stack };
        hooks.comp(comp);
        comps.push(comp);
        return comp;
    }
    const app = {
        project: { file: null, numItems: 0, revision: 1, dirty: false, importFile, items: { addComp } },
        beginUndoGroup() {
            assert.equal(opened.size, 0);
            assert.equal(closed.size, 175);
            assert.deepEqual(closed, new Set(files.keys()));
            undo.push("begin");
        },
        endUndoGroup() { undo.push("end"); }
    };
    const run = () => script.runInNewContext({
        app, File, Folder, ImportOptions, ImportAsType, AlphaMode, $: { fileName: root + "editor.jsx" }
    });
    return { run, app, files, folders, add, media, hooks, imports, comps, undo, opened, closed };
}

test("one native composition, two full sequences, one audible mix and five editable stems", () => {
    const m = mock();
    m.run();
    assert.deepEqual(m.undo, ["begin", "end"]);
    assert.deepEqual(m.imports, [live, detail, ...audio]);
    assert.equal(m.comps.length, 1);
    const [comp] = m.comps;
    assert.deepEqual([comp.width, comp.height, comp.pixelAspect, comp.frameRate,
        comp.duration, comp.displayStartTime], [1920, 1080, 1, 24, 5.375, 0]);
    const [first, insert, last, ...tracks] = comp.stack;
    assert.equal(first.source, m.media.get(live));
    assert.equal(last.source, first.source);
    assert.equal(insert.source, m.media.get(detail));
    for (const [layer, count] of [[first, 142], [insert, 27]]) {
        const item = layer.source;
        assert.deepEqual([item.frameRate, item.duration, item.mainSource.alphaMode],
            [24, count / 24, AlphaMode.IGNORE]);
    }
    function times(layer, origin, start, stop) {
        assert.deepEqual([layer.startTime, layer.inPoint, layer.outPoint, layer.stretch, layer.timeRemapEnabled],
            [origin / 24, start / 24, stop / 24, 100, false]);
    }
    times(first, 0, 0, 31);
    times(insert, 31, 31, 58);
    times(last, 0, 58, 129);
    assert.deepEqual(tracks.map(l => l.source.path), audio);
    for (const track of tracks) {
        times(track, 0, 0, 129);
        assert.equal(track.audioEnabled, track.source.path === mix);
    }
    assert.throws(m.run, /new, empty, unsaved/);
    assert.equal(m.imports.length, 8);
    assert.deepEqual(m.undo, ["begin", "end"]);
});

// Read the recorded layer clocks, so a one-frame slip, gap or hidden overlap fails.
function verifyTimeline(comp) {
    assert.equal(comp.stack.length, 9, "three pictures, one mix and five stems");
    assert.deepEqual(comp.stack.slice(3).map(layer => layer.source.path), audio,
        "each sound layer must keep its own source, even when silent");
    for (let frame = 1; frame <= 129; frame++) {
        const t = (frame - 1) / comp.frameRate, visible = [], heard = [];
        for (const layer of comp.stack) {
            if (t < layer.inPoint || t >= layer.outPoint) continue;
            const item = layer.source, time = (t - layer.startTime) * 100 / layer.stretch;
            if (item.hasVideo && layer.enabled) {
                const index = Math.round(time * item.frameRate);
                assert.ok(index >= 0 && index < item.count);
                visible.push(png(item.path.split("/")[0], index + 1));
            }
            if (item.hasAudio && layer.audioEnabled) {
                const first = Math.round(time * 48000);
                const stop = Math.round((time + 100 / layer.stretch / comp.frameRate) * 48000);
                heard.push([item.path, first, stop]);
            }
        }
        const expected = frame >= 32 && frame <= 58 ? png("Detail", frame - 31) : png("Live", frame);
        assert.deepEqual(visible, [expected], "picture frame " + frame);
        assert.deepEqual(heard, [[mix, 2000 * (frame - 1), 2000 * frame]], "audio frame " + frame);
    }
}

test("a silent layer can be missing, doubled or substituted without changing playback", () => {
    const m = mock();
    m.run();
    const [comp] = m.comps, stack = comp.stack;
    const silent = stack[4];
    assert.equal(silent.audioEnabled, false);
    stack.push({ ...silent });
    assert.throws(() => verifyTimeline(comp), /five stems/);
    stack.pop();
    const last = stack.pop();
    assert.throws(() => verifyTimeline(comp), /five stems/);
    stack.push({ ...silent });
    assert.throws(() => verifyTimeline(comp), /own source/);
    stack[8] = last;
    verifyTimeline(comp);
});

test("resolve every frame and sample interval, then challenge both joins and the mix", () => {
    const m = mock();
    m.run();
    const [comp] = m.comps;
    verifyTimeline(comp);
    for (const [index, key, bad, failure] of [
        [0, "outPoint", 32 / 24, /picture frame 32/],
        [1, "inPoint", 32 / 24, /picture frame 32/],
        [2, "startTime", 1 / 24, /picture frame 59/],
        [3, "startTime", 1 / 48000, /audio frame 1/],
        [4, "audioEnabled", true, /audio frame 1/]
    ]) {
        const layer = comp.stack[index], saved = layer[key];
        layer[key] = bad;
        assert.throws(() => verifyTimeline(comp), failure);
        layer[key] = saved;
    }
});

function rejected(m, error) {
    assert.throws(m.run, error);
    assert.equal(m.opened.size + m.undo.length + m.imports.length + m.comps.length, 0);
}

test("refuse absent, saved, occupied, previously used or dirty projects before reading files", () => {
    for (const state of [null, { file: {} }, { numItems: 1 }, { revision: 2 }, { dirty: true }]) {
        const m = mock();
        m.app.project = state && Object.assign(m.app.project, state);
        rejected(m, /new, empty, unsaved/);
        assert.equal(m.closed.size, 0);
    }
});

test("reject incomplete, substituted, additional or unsafe entries before the undo group", () => {
    for (const path of ["Live/0142.png", "Live/0040.png", "Detail/0027.png", ...audio]) {
        const m = mock();
        m.files.delete(path);
        rejected(m, /inventory|Missing/);
    }
    for (const path of ["Live/0143.png", "Detail/0000.png", "Audio/Stems/other.wav"]) {
        const m = mock();
        m.add(path, {});
        rejected(m, /inventory/);
    }
    for (const [before, after] of [["Live/0142.png", "Live/142.png"], ["Detail/0009.png", "Detail/0009.PNG"],
        [audio[5], "Audio/Stems/string.wav"]]) {
        const m = mock();
        m.files.delete(before);
        m.add(after, {});
        rejected(m, /Missing or unsafe/);
    }
    for (const path of ["", "Detail", "Audio", "Audio/Stems"]) {
        const m = mock();
        m.folders.get(path).alias = true;
        rejected(m, /folder/);
    }
    for (const path of ["Live/0130.png", mix, audio[2]]) {
        const m = mock();
        m.files.get(path).alias = true;
        rejected(m, /unsafe/);
    }
    const m = mock();
    const frame = m.files.get("Detail/0009.png");
    m.files.set(frame.path, { ...frame, parent: frame.parent });
    rejected(m, /unsafe/);
});

test("inspect even unused handles and muted tracks, closing each header on failure", () => {
    for (const [path, change, failure] of [
        ["Live/0142.png", f => f.bytes.writeUInt32BE(1280, 16), /PNG format/],
        ["Live/0058.png", f => f.bytes[63] = 0, /PNG format/],
        ["Detail/0011.png", f => f.bytes[25] = 2, /Inconsistent PNG/],
        ["Detail/0026.png", f => f.open = () => false, /Cannot read/],
        ["Detail/0027.png", f => f.read = () => "", /Short read/],
        [mix, f => f.bytes.writeUInt32LE(44100, 24), /stereo 48/],
        [audio[1], f => f.bytes[44] = 3, /stereo 48/],
        [audio[2], f => f.bytes[22] = 1, /stereo 48/],
        [audio[3], f => f.bytes.writeUInt32LE(257999 * 4, f.bytes.length - 4), /PCM length/],
        [audio[4], f => f.length--, /RIFF/],
        [audio[5], f => f.unsupported = true, /Cannot import/]
    ]) {
        const m = mock();
        change(m.files.get(path));
        rejected(m, failure);
    }
});

test("invalid host imports abort before assembly and close the undo group", () => {
    for (const [path, change, failure] of [
        [live, s => s.count--, /Picture format/],
        [detail, s => s.pixelAspect = 1.1, /Picture format/],
        [live, s => s.mainSource.isStill = true, /Expected sequence/],
        [detail, s => Object.freeze(s.mainSource), /Unexpected alpha/],
        [live, s => Object.freeze(s.mainSource), /Picture format/],
        [mix, s => s.duration -= 1 / 48000, /Audio format/],
        [audio[5], s => s.hasVideo = true, /Audio format/]
    ]) {
        const m = mock();
        change(m.media.get(path));
        assert.throws(m.run, failure);
        assert.deepEqual(m.undo, ["begin", "end"]);
        assert.equal(m.comps.length, 0);
    }
});

test("refuse host clock, resizing and switch errors and retain one undo boundary", () => {
    for (const [hook, change, failure] of [
        ["comp", c => c.frameRate = 23.976, /Picture format/],
        ["layer", l => l.stretch = 101, /Layer timing/],
        ["layer", l => l.timeRemapEnabled = true, /Layer timing/],
        ["layer", l => l.scale = [99, 100], /native size/],
        ["layer", l => Object.defineProperty(l, "inPoint", { value: 1 }), /Layer timing/],
        ["layer", l => Object.defineProperty(l, "audioEnabled", { writable: false }), /Audio switch/]
    ]) {
        const m = mock();
        m.hooks[hook] = change;
        assert.throws(m.run, failure);
        assert.deepEqual(m.undo, ["begin", "end"]);
        assert.equal(m.comps.length, 1);
    }
});
