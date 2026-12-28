"use strict";
// Only the packager calls this driver. No path, process or snippet comes from a look.
const fs = require("node:fs");
const {apply, settings} = require("./direction.js");
const {rehearse} = require("./fixture.cjs");
const {base, change} = JSON.parse(fs.readFileSync(0, "utf8"));
const note = settings(change);
const target = apply(base, note);
const observed = rehearse(target);
const undo = apply(base, {});
process.stdout.write(JSON.stringify({note, target, observed, undo}));
