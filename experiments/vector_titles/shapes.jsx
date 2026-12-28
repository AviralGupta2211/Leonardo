// The packager supplies the validated, one-based IRIS samples.
(function () {
    var plan = /*__LAYOUT__*/null;
    if (!plan) throw Error("Use the packaged IRIS shapes");
    var project = app.project;
    if (!project || project.file !== null || project.numItems !== 0 || project.revision !== 1)
        throw Error("Start with a new, empty, unsaved project");

    var comp = null, duration = plan.count / plan.fps;
    var start = (plan.first - 1) / plan.fps, stop = plan.last / plan.fps;

    function close(a, b) {
        return Math.abs(a - b) < 0.000001;
    }

    function polygon(points, closed) {
        var shape = new Shape(), zeros = [], i;
        for (i = 0; i < points.length; i++) zeros.push([0, 0]);
        shape.vertices = points;
        shape.inTangents = zeros;
        shape.outTangents = zeros;
        shape.closed = closed;
        return shape;
    }

    function hold(property) {
        var i, type = KeyframeInterpolationType.HOLD;
        if (property.numKeys !== plan.last - plan.first + 1) throw Error("Missing IRIS keys");
        for (i = 1; i <= property.numKeys; i++) {
            if (!close(property.keyTime(i), (plan.first + i - 2) / plan.fps))
                throw Error("Unexpected IRIS key time");
            property.setInterpolationTypeAtKey(i, type, type);
        }
    }

    function draw(source) {
        var layer = comp.layers.addShape();
        layer.name = source.name;
        layer.comment = source.section + " " + source.letter + " " + source.palette;
        layer.motionBlur = false;
        layer.startTime = 0;
        layer.outPoint = stop;
        layer.inPoint = start;
        if (!close(layer.startTime, 0) || !close(layer.inPoint, start) || !close(layer.outPoint, stop))
            throw Error("Unexpected timing in " + source.name);

        // Adding a sibling rebuilds the indexed group. Acquire handles afterwards.
        var contents = layer.property("ADBE Root Vectors Group"), stroke = source.width > 0;
        contents.addProperty("ADBE Vector Shape - Group");
        contents.addProperty(stroke ? "ADBE Vector Graphic - Stroke" : "ADBE Vector Graphic - Fill");
        var outline = contents.property(1), paint = contents.property(2);
        outline.name = source.name;
        var path = outline.property("ADBE Vector Shape");
        path.setValue(polygon(source.points, source.closed));
        var c = source.color, color = [c[0] / 255, c[1] / 255, c[2] / 255, 1];
        if (stroke) {
            paint.property("ADBE Vector Stroke Color").setValue(color);
            paint.property("ADBE Vector Stroke Opacity").setValue(100);
            paint.property("ADBE Vector Stroke Width").setValue(source.width);
            paint.property("ADBE Vector Stroke Line Cap").setValue(1); // Butt
            paint.property("ADBE Vector Stroke Line Join").setValue(2); // Round
        } else {
            paint.property("ADBE Vector Fill Color").setValue(color);
            paint.property("ADBE Vector Fill Opacity").setValue(100);
        }

        var transform = layer.property("ADBE Transform Group");
        transform.property("ADBE Anchor Point").setValue([0, 0]);
        var position = transform.property("ADBE Position");
        if (position.dimensionsSeparated) position.dimensionsSeparated = false;
        var opacity = transform.property("ADBE Opacity");
        var i, key, time;
        for (i = 0; i < source.keys.length; i++) {
            key = source.keys[i];
            time = (key.frame - 1) / plan.fps;
            position.setValueAtTime(time, key.position);
            opacity.setValueAtTime(time, 100 * key.opacity);
            if (key.points) path.setValueAtTime(time, polygon(key.points, source.closed));
        }
        hold(position);
        hold(opacity);
        if (path.numKeys) hold(path);
    }

    app.beginUndoGroup("Build IRIS vector titles");
    try {
        comp = project.items.addComp("IRIS", plan.width, plan.height, 1, duration, plan.fps);
        comp.displayStartTime = 0;
        comp.motionBlur = false;
        if (comp.width !== plan.width || comp.height !== plan.height || comp.pixelAspect !== 1 ||
            !close(comp.frameRate, plan.fps) || !close(comp.duration, duration) ||
            !close(comp.displayStartTime, 0)) throw Error("Unexpected IRIS composition format");
        // Each added layer goes above the previous one.
        for (var i = 0; i < plan.layers.length; i++) draw(plan.layers[i]);
    } catch (problem) {
        if (comp) {
            try { comp.remove(); }
            catch (cleanup) { throw Error(problem + " / Could not remove IRIS: " + cleanup); }
        }
        throw problem;
    } finally {
        app.endUndoGroup();
    }
}());
