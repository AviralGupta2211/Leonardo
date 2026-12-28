/* Straight-alpha vector preview. Each layer retains its own editable path. */
const Stage = (() => {
  "use strict";
  function paint(context, plan, frame) {
    if (!Number.isInteger(frame) || frame < plan.first || frame > plan.last) {
      throw Error("Invalid frame");
    }
    const g = context;
    g.save();
    g.clearRect(0, 0, plan.width, plan.height);
    for (const layer of plan.layers) {
      const k = layer.keys[frame - plan.first];
      if (k.frame !== frame) throw Error("Layer clock");
      const pts = k.points || layer.points;
      if (k.opacity <= 0) continue;
      g.save();
      g.translate(...k.position);
      g.globalAlpha = k.opacity;
      g.strokeStyle = g.fillStyle = "rgb(" + layer.color.join(",") + ")";
      g.beginPath();
      g.moveTo(...pts[0]);
      for (let i = 1; i < pts.length; i++) g.lineTo(...pts[i]);
      if (layer.closed) g.closePath();
      if (layer.width) {
        g.lineJoin = "round";
        g.lineCap = "butt";
        g.lineWidth = layer.width;
        g.stroke();
      } else g.fill();
      g.restore();
    }
    g.restore();
  }

  function jsx(template, plan) {
    const parts = template.split("/*__LAYOUT__*/null");
    if (parts.length !== 2) throw Error("Unknown template");
    // Data only. Reject characters outside the numeric layout and short names.
    const text = JSON.stringify(plan);
    if (/[^a-zA-Z0-9 .,"{}\[\]:-]/.test(text)) throw Error("Unexpected data");
    return parts[0] + text + parts[1];
  }
  return Object.freeze({paint, jsx});
})();
if (typeof module !== "undefined") module.exports = Stage;
