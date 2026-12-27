// After import, match the working space to the PNG source profile and check
// against the reference without an extra LUT. Leave project color settings to the editor.
(function () {
    var plan = /*__LAYOUT__*/null;
    var project = app.project;
    if (!plan) throw Error("Use the packaged Edit.jsx");
    if (!project || project.file !== null || project.numItems !== 0 || project.revision !== 1)
        throw Error("Start with a new, empty, unsaved project");

    var root = File($.fileName).parent.fullName + "/";
    var clips = plan.shots.slice(0), png = [], wav = [], pictures = [], sound = [];
    var duration = plan.frames / plan.fps, end = plan.frames + 1;

    function required(path) {
        var file = new File(root + path);
        if (!file.exists) throw Error("Missing " + path);
        return file;
    }

    function close(a, b) {
        return Math.abs(a - b) < 0.000001;
    }

    function checkPicture(item, frames) {
        if (item.width !== plan.size[0] || item.height !== plan.size[1] ||
            item.pixelAspect !== 1 || item.frameRate !== plan.fps ||
            !close(item.duration, frames / plan.fps))
            throw Error("Picture format or timing mismatch in " + item.name);
    }

    function importSequence(file, clip) {
        var options = new ImportOptions(file);
        options.sequence = true;
        options.forceAlphabetical = false;
        var item = project.importFile(options);
        item.name = clip.name;
        item.mainSource.conformFrameRate = plan.fps;
        checkPicture(item, clip.last - clip.first + 1);
        if (clip === plan.title) {
            if (!item.mainSource.hasAlpha) throw Error("Missing title alpha");
            item.mainSource.alphaMode = AlphaMode.STRAIGHT;
            if (item.mainSource.alphaMode !== AlphaMode.STRAIGHT) throw Error("Expected straight alpha");
        }
        return item;
    }

    // Timeline frames are one-based. The out point is the first excluded frame.
    function place(layer, origin, first, stop) {
        var offset = (origin - 1) / plan.fps;
        var from = (first - 1) / plan.fps, to = (stop - 1) / plan.fps;
        layer.startTime = offset;
        layer.inPoint = from;
        layer.outPoint = to;
        if (!close(layer.startTime, offset) || !close(layer.inPoint, from) || !close(layer.outPoint, to))
            throw Error("Layer timing mismatch in " + layer.name);
    }

    function compose(name, cuts) {
        var comp = project.items.addComp(name, plan.size[0], plan.size[1], 1, duration, plan.fps);
        comp.displayStartTime = 0;
        checkPicture(comp, plan.frames);
        if (!close(comp.displayStartTime, 0)) throw Error("Unexpected start time in " + name);
        var i, layer, clip, stop, title = plan.title;
        for (i = sound.length - 1; i >= 0; i--) {
            layer = comp.layers.add(sound[i]);
            place(layer, 1, 1, end);
            layer.audioEnabled = (i === 0);
        }
        for (i = plan.shots.length - 1; i >= 0; i--) {
            clip = plan.shots[i];
            stop = i + 1 < cuts.length ? cuts[i + 1] : end;
            if (!(clip.first <= cuts[i] && cuts[i] < stop && stop <= clip.last + 1))
                throw Error("Cut exceeds handles in " + clip.name);
            place(comp.layers.add(pictures[i]), clip.first, cuts[i], stop);
        }
        var first = title ? title.first : 1;
        var limit = title ? title.last + 1 : end;
        if (title) place(comp.layers.add(pictures[plan.shots.length]), first, first, limit);
        layer = comp.layers.addText(plan.film.toUpperCase());
        layer.enabled = false;
        place(layer, first, first, limit);
    }

    // Check even unused handles and muted tracks before touching the project.
    var i, frame, clip, file, track;
    if (plan.title) clips.push(plan.title);
    for (i = 0; i < clips.length; i++) {
        clip = clips[i];
        for (frame = clip.first; frame <= clip.last; frame++) {
            file = required(clip.folder + "/" + ("000" + frame).slice(-4) + ".png");
            if (frame === clip.first) png.push(file);
        }
    }
    for (i = 0; i < plan.audio.length; i++) wav.push(required("Sound/" + plan.audio[i]));

    app.beginUndoGroup("Import " + plan.film);
    try {
        for (i = 0; i < clips.length; i++) pictures.push(importSequence(png[i], clips[i]));
        // Verify stereo PCM at 48 kHz when packaging. Check AV type and length here.
        for (i = 0; i < wav.length; i++) {
            track = project.importFile(new ImportOptions(wav[i]));
            if (!track.hasAudio || track.hasVideo || !close(track.duration, duration))
                throw Error("Audio format or timing mismatch in " + plan.audio[i]);
            sound.push(track);
        }
        compose("Original", plan.cuts);
        compose("Revision", plan.revised);
    } finally {
        app.endUndoGroup();
    }
}());
