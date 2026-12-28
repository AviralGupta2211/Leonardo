/* One motion clock shared by the offline editor and Node. No source mutation. */
const Motion = (() => {
  "use strict";
  const knobs = Object.freeze({
    x: [436, 1484, 1428],
    y: [302, 778, 530],
    tracking: [-18, 26, 0],
    weight: [75, 140, 100],
    duration: [20, 52, 34],
    delay: [0, 16, 0]
  });
  const defaults = Object.freeze({
    ...Object.fromEntries(Object.entries(knobs).map(([k, d]) => [k, d[2]])),
    primary: "#f5f4ec", accent: "#ff9754", caption: true
  });

  function settings(patch) {
    if (!patch || Object.getPrototypeOf(patch) !== Object.prototype ||
        Object.keys(patch).some(k => !Object.prototype.hasOwnProperty.call(defaults, k))) {
      throw Error("Unrecognized direction");
    }
    const cfg = {...defaults, ...patch};
    for (const [key, [lo, hi]] of Object.entries(knobs)) {
      const n = cfg[key];
      if (!Number.isInteger(n) || n < lo || n > hi) throw Error("Check " + key);
    }
    for (const key of ["primary", "accent"]) {
      if (typeof cfg[key] !== "string" || !/^#[0-9a-fA-F]{6}$/.test(cfg[key])) {
        throw Error("Check the palette");
      }
      cfg[key] = cfg[key].toLowerCase();
    }
    if (typeof cfg.caption !== "boolean") throw Error("Check caption");
    return cfg;
  }

  function key(layer, i, cfg) {
    // The declared end of the caption animation is 34 frames after frame 277.
    const t = Math.min(34, Math.max(i - cfg.delay, 0) * 34 / cfg.duration);
    const a = layer.keys[Math.floor(t)], b = layer.keys[Math.ceil(t)];
    const f = t - Math.floor(t);
    const blend = (x, y) => x + f * (y - x);
    const pair = (v, w) => [blend(v[0], w[0]), blend(v[1], w[1])];
    const p = pair(a.position, b.position);
    const spread = layer.section === "word" ? (layer.letter - 1.5) * cfg.tracking : 0;
    const visible = layer.section !== "caption" || cfg.caption;
    const value = {
      frame: 277 + i,
      position: [p[0] + (cfg.x - defaults.x + spread), p[1] + (cfg.y - defaults.y)],
      opacity: visible ? blend(a.opacity, b.opacity) : 0
    };
    if (a.points) value.points = a.points.map((u, j) => pair(u, b.points[j]));
    return value;
  }

  function apply(base, patch) {
    const cfg = settings(patch);
    return {...base, layers: base.layers.map(layer => ({
      ...layer,
      color: cfg[layer.palette].slice(1).match(/../g).map(hex => parseInt(hex, 16)),
      width: layer.width * (cfg.weight / 100),
      points: layer.points.map(p => p.slice()),
      keys: Array.from({length: 84}, (_, i) => key(layer, i, cfg))
    }))};
  }
  return Object.freeze({apply, settings, defaults, knobs});
})();
if (typeof module !== "undefined") module.exports = Motion;
