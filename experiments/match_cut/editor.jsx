// Run a copy beside Live/, Detail/ and Audio/ in a trusted, verified package.
// Preflight checks names and headers. The packager owns regular-file, decode
// and content checks. Undo the group or discard the untitled project to roll back.
(function () {
    var project = app.project;
    if (!project || project.file !== null || project.numItems !== 0 ||
        project.revision !== 1 || project.dirty === true)
        throw Error("Start with a new, empty, unsaved project");

    var root = new File($.fileName).parent;
    var fps = 24, frames = 129, width = 1920, height = 1080, sampleRate = 48000;
    var liveFrames = 142, detailFrames = 27, cut = 31, back = cut + detailFrames;
    var stems = ["case.wav", "latch.wav", "room.wav", "skin.wav", "spring.wav"];

    function folder(parent, name) {
        var dir = new Folder(parent.fullName + "/" + name);
        if (!dir.exists || dir.alias) throw Error("Missing or linked folder " + name);
        return dir;
    }

    function inventory(dir, count) {
        var files = dir.getFiles();
        if (!files || files.length !== count) throw Error("Wrong inventory in " + dir.name);
        files.sort(function (a, b) {
            return a.name < b.name ? -1 : (a.name > b.name ? 1 : 0);
        });
        return files;
    }

    function inspect(dir, file, name, check) {
        if (!(file instanceof File) || file.name !== name || !file.exists || file.alias ||
            file.fullName !== dir.fullName + "/" + name)
            throw Error("Missing or unsafe " + dir.name + "/" + name);
        if (!file.open("r")) throw Error("Cannot read " + name);
        try {
            file.encoding = "BINARY";
            return check(file);
        } finally {
            if (!file.close()) throw Error("Cannot close " + name);
        }
    }

    function readAt(file, offset, count) {
        if (offset < 0 || offset + count > file.length || !file.seek(offset, 0))
            throw Error("Invalid offset in " + file.name);
        var data = file.read(count);
        if (data.length !== count) throw Error("Short read in " + file.name);
        return data;
    }

    function big32(s, i) {
        return s.charCodeAt(i) * 16777216 + s.charCodeAt(i + 1) * 65536 +
            s.charCodeAt(i + 2) * 256 + s.charCodeAt(i + 3);
    }

    function png(file) {
        var h = readAt(file, 0, 29);
        if (file.length < 57 || h.substr(0, 16) !== "\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" ||
            big32(h, 16) !== width || big32(h, 20) !== height ||
            (h.charCodeAt(24) !== 8 && h.charCodeAt(24) !== 16) ||
            (h.charCodeAt(25) !== 2 && h.charCodeAt(25) !== 6) ||
            h.charCodeAt(26) !== 0 || h.charCodeAt(27) !== 0 || h.charCodeAt(28) > 1 ||
            readAt(file, file.length - 12, 12) !== "\x00\x00\x00\x00IEND\xaeB\x60\x82")
            throw Error("Wrong PNG format in " + file.name);
        return h.substr(24, 2);
    }

    function le16(s, i) {
        return s.charCodeAt(i) + s.charCodeAt(i + 1) * 256;
    }

    function le32(s, i) {
        return le16(s, i) + le16(s, i + 2) * 65536;
    }

    function pcmStride(fmt) {
        var bits = le16(fmt, 14), stride = 2 * bits / 8;
        var pcm = le16(fmt, 0) === 1 &&
            (fmt.length === 16 || (fmt.length === 18 && le16(fmt, 16) === 0));
        var extended = le16(fmt, 0) === 65534 && fmt.length === 40 &&
            le16(fmt, 16) === 22 && le16(fmt, 18) === bits &&
            (le32(fmt, 20) === 0 || le32(fmt, 20) === 3) &&
            fmt.substr(24) === "\x01\x00\x00\x00\x00\x00\x10\x00\x80\x00\x00\xaa\x00\x38\x9b\x71";
        if ((!pcm && !extended) || (bits !== 16 && bits !== 24 && bits !== 32) ||
            le16(fmt, 2) !== 2 || le32(fmt, 4) !== sampleRate ||
            le32(fmt, 8) !== sampleRate * stride || le16(fmt, 12) !== stride)
            throw Error("Expected stereo 48 kHz integer PCM");
        return stride;
    }

    // AE's duration alone cannot distinguish a resampled file. Skip payloads.
    function wav(file) {
        var h = readAt(file, 0, 12), offset = 12, chunks = 0, stride = 0, found = false;
        var tag, size;
        if (h.substr(0, 4) !== "RIFF" || le32(h, 4) !== file.length - 8 || h.substr(8) !== "WAVE")
            throw Error("Invalid RIFF in " + file.name);
        while (offset < file.length) {
            if (++chunks > 32) throw Error("Too many WAV chunks");
            h = readAt(file, offset, 8);
            tag = h.substr(0, 4);
            size = le32(h, 4);
            offset += 8;
            if (tag === "fmt ") {
                if (stride || (size !== 16 && size !== 18 && size !== 40))
                    throw Error("Invalid WAV format in " + file.name);
                stride = pcmStride(readAt(file, offset, size));
            } else if (tag === "data") {
                if (!stride || found || size !== frames * (sampleRate / fps) * stride)
                    throw Error("Wrong PCM length or layout in " + file.name);
                found = true;
            }
            offset += size + size % 2;
        }
        if (!found || offset !== file.length) throw Error("Incomplete WAV in " + file.name);
    }

    function options(file, sequence) {
        var input = new ImportOptions(file);
        input.sequence = sequence;
        if (sequence) input.forceAlphabetical = false;
        if (!input.canImportAs(ImportAsType.FOOTAGE)) throw Error("Cannot import " + file.name);
        input.importAs = ImportAsType.FOOTAGE;
        return input;
    }

    function sequence(name, count) {
        var dir = folder(root, name), files = inventory(dir, count), format, current, i;
        for (i = 0; i < count; i++) {
            current = inspect(dir, files[i], ("000" + (i + 1)).slice(-4) + ".png", png);
            if (i && current !== format) throw Error("Inconsistent PNG format in " + name);
            format = current;
        }
        return options(files[0], true);
    }

    function close(a, b) {
        return typeof a === "number" && Math.abs(a - b) < 0.000001;
    }

    function checkPicture(item, count) {
        if (item.width !== width || item.height !== height || item.pixelAspect !== 1 ||
            !close(item.frameRate, fps) || !close(item.duration, count / fps))
            throw Error("Picture format or timing mismatch in " + item.name);
    }

    function picture(input, name, count) {
        var item = project.importFile(input), source = item.mainSource;
        if (!item.hasVideo || item.hasAudio || source.isStill) throw Error("Expected sequence " + name);
        item.name = name;
        source.conformFrameRate = fps;
        // Both shots are complete camera frames, including any opaque RGBA plates.
        if (source.hasAlpha) source.alphaMode = AlphaMode.IGNORE;
        if (source.alphaMode !== AlphaMode.IGNORE) throw Error("Unexpected alpha in " + name);
        checkPicture(item, count);
        return item;
    }

    // Zero-based, half-open frame spans. Origin is the comp time of source frame 1.
    function place(comp, item, origin, start, stop, audible) {
        var layer = comp.layers.add(item), scale;
        layer.startTime = origin / fps;
        layer.inPoint = start / fps;
        layer.outPoint = stop / fps;
        if (layer.stretch !== 100 || layer.timeRemapEnabled ||
            !close(layer.startTime, origin / fps) || !close(layer.inPoint, start / fps) ||
            !close(layer.outPoint, stop / fps))
            throw Error("Layer timing mismatch in " + item.name);
        if (item.hasAudio) {
            layer.audioEnabled = audible;
            if (layer.audioEnabled !== audible) throw Error("Audio switch mismatch in " + item.name);
        } else {
            scale = layer.property("ADBE Transform Group").property("ADBE Scale").value;
            if (!layer.enabled || scale[0] !== 100 || scale[1] !== 100)
                throw Error("Expected visible native size in " + item.name);
        }
    }

    if (!root.exists || root.alias) throw Error("Expected a local package folder");
    var liveInput = sequence("Live", liveFrames), detailInput = sequence("Detail", detailFrames);
    var audio = folder(root, "Audio"), dir = folder(audio, "Stems");
    var files = inventory(dir, stems.length), mixes = audio.getFiles("Mix.wav");
    if (!mixes || mixes.length !== 1) throw Error("Missing Audio/Mix.wav");
    inspect(audio, mixes[0], "Mix.wav", wav);
    var inputs = [options(mixes[0], false)], tracks = [], i, track;
    for (i = 0; i < stems.length; i++) {
        inspect(dir, files[i], stems[i], wav);
        inputs.push(options(files[i], false));
    }

    app.beginUndoGroup("Import Match Cut");
    try {
        var live = picture(liveInput, "Live", liveFrames);
        var detail = picture(detailInput, "Detail", detailFrames);
        for (i = 0; i < inputs.length; i++) {
            track = project.importFile(inputs[i]);
            if (!track.hasAudio || track.hasVideo || !close(track.duration, frames / fps))
                throw Error("Audio format or timing mismatch in " + track.name);
            tracks.push(track);
        }
        var comp = project.items.addComp("Match Cut", width, height, 1, frames / fps, fps);
        comp.displayStartTime = 0;
        checkPicture(comp, frames);
        if (!close(comp.displayStartTime, 0)) throw Error("Unexpected composition start");
        // AE prepends layers. The return shares all the Live handles and its original clock.
        for (i = tracks.length - 1; i >= 0; i--) place(comp, tracks[i], 0, 0, frames, i === 0);
        place(comp, live, 0, back, frames);
        place(comp, detail, cut, cut, back);
        place(comp, live, 0, 0, cut);
    } finally {
        app.endUndoGroup();
    }
}());
