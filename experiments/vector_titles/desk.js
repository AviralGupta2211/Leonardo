/* Pure client-side preview. The page embeds the original motion and optional proxies. */
function openDesk(base, initial, frames, template) {
  "use strict";
  const el = id => document.getElementById(id);
  const text = (id, value) => { el(id).textContent = value; };
  const pressed = id => el(id).getAttribute("aria-pressed") === "true";
  const set = (id, value) => el(id).setAttribute("aria-pressed", String(value));
  const toggle = id => set(id, !pressed(id));
  const group = {x:"placement", y:"placement", tracking:"type", weight:"type",
                 duration:"motion", delay:"motion"};
  const names = {x:"X", y:"Y", tracking:"Tracking", weight:"Stroke",
                 duration:"Length", delay:"Delay"};
  const units = {weight:"%", duration:" fr", delay:" fr"};
  const art = el("art"), screen = el("screen");
  const context = art.getContext("2d");
  const state = [Motion.settings(initial)];
  const presets = {
    studio: Motion.defaults,
    glacier: Motion.settings({x:1466, y:477, tracking:15, weight:119, duration:45,
                              delay:4, primary:"#e4f2ff", accent:"#65dafd", caption:false}),
    copper: Motion.settings({x:1430, y:609, tracking:-12, weight:131, duration:22,
                             delay:6, primary:"#ffe8c8", accent:"#fba562", caption:true})
  };
  const images = frames.map(src => {
    const img = new Image();
    img.src = src;
    return img;
  });
  let index = 0, cfg = state[0], current, frame = 311, playing = false;
  let pointer = null, requestId = 0, lastPainted = null;

  const clamp = (n, lo, hi) => Math.min(hi, Math.max(lo, Math.round(n)));
  const pad = (n, k=2) => String(n).padStart(k, "0");
  const which = () => pressed("compare") ? base : current;
  function label() {
    text("drag", pressed("compare") ? "Original vector layout" :
          (frames.length ? "Drag the title to move it" : "Transparent background"));
    el("save").disabled = el("note").disabled = pressed("compare");
    el("undo").disabled = !index;
    el("redo").disabled = index === state.length - 1;
    el("reset").disabled = JSON.stringify(cfg) === JSON.stringify(Motion.defaults);
  }

  function render(f) {
    frame = clamp(f, 277, 360);
    el("scrub").value = frame;
    text("clock", "00:00:" + pad(Math.floor((frame-1)/24)) + ":" + pad((frame-1)%24));
    text("counter", "Frame " + pad(frame, 4) + " of 0360");
    el("head").style.left = ((frame-277)*99.7/83) + "%";
    if (frames.length && lastPainted !== frame) {
      const im = images[frame-277];
      im.id = "back";
      im.alt = "";
      if (im !== el("back")) el("back").replaceWith(im);
    }
    lastPainted = frame;
    Stage.paint(context, which(), frame);
    label();
  }

  function show(next) {
    cfg = Motion.settings(next);
    current = Motion.apply(base, cfg);
    set("compare", false);
    for (const k of Object.keys(Motion.knobs)) {
      const [lo, hi] = Motion.knobs[k], slider = el(k);
      slider.value = cfg[k];
      slider.style.setProperty("--fill", (100*(cfg[k]-lo)/(hi-lo)) + "%");
      text(k + "-n", cfg[k] + (units[k] || " px"));
    }
    for (const [key, preset] of Object.entries(presets)) {
      set(key, JSON.stringify(cfg) === JSON.stringify(preset));
      el(key).onclick = () => { show(preset); remember(); };
    }
    el("caption").checked = cfg.caption;
    for (const k of ["primary","accent"]) {
      el(k).value = cfg[k];
      text(k[0] + "hex", cfg[k].toUpperCase());
    }
    text("notice", "");
    render(frame);
  }
  function remember() {
    if (JSON.stringify(cfg) !== JSON.stringify(state[index])) {
      state.splice(++index, Infinity, cfg);
      if (state.length > 100) { state.shift(); index--; }
    }
    label();
  }
  function edit(patch) { show({...cfg, ...patch}); }
  for (const [name, [lo, hi]] of Object.entries(Motion.knobs)) {
    const label = document.createElement("label");
    label.className = "range";
    const input = document.createElement("input");
    const out = document.createElement("output");
    input.type = "range";
    input.id = name;
    input.min = lo;
    input.max = hi;
    input.setAttribute("aria-label", names[name]);
    out.id = name + "-n";
    label.append(names[name], input, out);
    el(group[name]).append(label);
    input.oninput = () => edit({[name]:Number(input.value)});
    input.onchange = remember;
  }
  for (const k of ["primary","accent"]) {
    el(k).oninput = () => edit({[k]:el(k).value});
    el(k).onchange = remember;
  }
  el("caption").onchange = () => { edit({caption:el("caption").checked}); remember(); };
  el("reset").onclick = () => { show(Motion.defaults); remember(); };
  el("undo").onclick = () => { if (index) show(state[--index]); };
  el("redo").onclick = () => { if (index+1<state.length) show(state[++index]); };
  el("guide").onclick = () => {toggle("guide"); screen.classList.toggle("guides",pressed("guide"));};
  el("plate").onclick = () => {toggle("plate"); screen.classList.toggle("check",pressed("plate"));};
  el("compare").onclick = () => {toggle("compare"); render(frame);};
  el("loop").onclick = () => toggle("loop");
  if (!frames.length) {
    el("plate").click();
    el("plate").disabled = true;
  }
  for (let k = 0; k < 10 && images.length; k++) {
    const img = images[Math.round(83*k/9)].cloneNode();
    img.removeAttribute("id");
    img.alt = "";
    el("stills").append(img);
  }
  function pause() {
    playing = false;
    cancelAnimationFrame(requestId);
    text("play","▶");
    el("play").setAttribute("aria-label","Play");
  }
  function seek(f) { pause(); render(f); }
  el("play").onclick = () => {
    if (playing) { pause(); return; }
    playing = true;
    text("play","Ⅱ");
    el("play").setAttribute("aria-label","Pause");
    const start = frame === 360 ? 0 : frame - 277;
    const time = performance.now();
    const tick = now => {
      if (!playing) return;
      const i = start + Math.max(0, Math.floor((now-time)*.024));
      if (i >= 84 && !pressed("loop")) { seek(360); return; }
      if (frame !== 277+i%84) render(277+i%84);
      requestId = requestAnimationFrame(tick);
    };
    requestId = requestAnimationFrame(tick);
  };
  el("scrub").oninput = () => seek(Number(el("scrub").value));
  el("prev").onclick = () => seek(frame-1);
  el("next").onclick = () => seek(frame+1);
  document.querySelectorAll("[data-frame]").forEach(b => b.onclick = () => seek(Number(b.dataset.frame)));
  art.onpointerdown = e => {
    if (e.button !== 0 || !e.isPrimary) return;
    pause();
    art.setPointerCapture(e.pointerId);
    pointer = {id:e.pointerId, startX:e.clientX, startY:e.clientY, x:cfg.x, y:cfg.y};
  };
  art.onpointermove = e => {
    if (!pointer || pointer.id !== e.pointerId) return;
    const box = art.getBoundingClientRect();
    edit({x:clamp(pointer.x+(e.clientX-pointer.startX)*1920/box.width,...Motion.knobs.x),
          y:clamp(pointer.y+(e.clientY-pointer.startY)*1080/box.height,...Motion.knobs.y)});
  };
  art.onlostpointercapture = e => {
    if (pointer?.id === e.pointerId) { pointer = null; remember(); }
  };
  document.addEventListener("keydown", e => {
    if (e.altKey || e.target.tagName === "INPUT" || e.target.tagName==="SUMMARY") return;
    if (e.metaKey || e.ctrlKey) {
      if (e.key.toLowerCase() === "z") {
        e.preventDefault();
        el(e.shiftKey ? "redo":"undo").click();
      }
      return;
    }
    if (e.code === "Space" && e.target.tagName === "BUTTON") return;
    const action = {Space:"play", ArrowLeft:"prev", ArrowRight:"next", KeyO:"compare"}[e.code];
    if (action) { e.preventDefault(); el(action).click(); }
  });
  document.addEventListener("visibilitychange", () => { if (document.hidden) pause(); });

  function download(blob, name) {
    if (!blob) { text("notice","Export unavailable. Try again."); return; }
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = name;
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href),30000);
    text("notice","Requested " + name);
  }
  el("note").onclick = () => download(new Blob([JSON.stringify(cfg,null,2)+"\n"],
    {type:"application/json"}),"IRIS-direction.json");
  el("save").onclick = () => download(new Blob([Stage.jsx(template,current)],
    {type:"text/plain;charset=utf-8"}),"IRIS.jsx");
  el("still").onclick = () => {
    const name = "IRIS-" + pad(frame,4) + ".png";
    art.toBlob(data => download(data,name),"image/png");
  };
  pause();
  show(initial);
}
