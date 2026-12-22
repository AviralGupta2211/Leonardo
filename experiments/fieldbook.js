"use strict";
const $ = id => document.getElementById(id);
const film = $("film"), canvas = $("picture"), ctx = canvas.getContext("2d");
const chart = $("graph"), plot = chart.getContext("2d");
const names = {net:"Net", sustain:"Sustain", direct:"Direct"};
let shot = "original", route = "net", frame = 58, generation = 0;
const selected = () => window.films[shot][route];
const bound = (v,lo,hi) => Math.min(hi,Math.max(lo,v));
const n3 = n => String(n).padStart(3,"0");
const number = x => x === null ? "—" : x.toFixed(5);
function graph() {
  const w = chart.width, h = chart.height, step = w/96;
  const y = score => 3 + (1-score)*(h-12)/2;
  plot.clearRect(0,0,w,h);
  selected().frames.forEach((f,i) => {
    const yy=y(f.min_block_ssim);
    plot.fillStyle=f.min_block_ssim>=.92 ? "#84d7b7" : "#c1986b";
    plot.fillRect(i*step+2,yy,step-4,h-yy);
  });
  plot.fillStyle="#8cdabf";
  plot.fillRect(0,y(.92),w,2);
  plot.fillStyle="#fff";
  plot.fillRect((frame-.5)*step-1.5,0,3,h);
}
function updateFrame(n) {
  frame = bound(n,1,96);
  $("time").value = frame;
  $("counter").textContent = n3(frame)+" / 096";
  const row = selected().frames[frame-1];
  $("mean").textContent=number(row.ssim);
  $("local").textContent=number(row.min_block_ssim);
  $("temporal").textContent=number(row.temporal_mae);
  graph();
}
function draw(source=film) {
  if (source===film && film.readyState<2) return;
  const cut=Math.round(Number($("wipe").value)*19.2);
  if(cut) ctx.drawImage(source,0,0,cut,1080,0,0,cut,1080);
  if(cut<1920) ctx.drawImage(source,1920+cut,0,1920-cut,1080,cut,0,1920-cut,1080);
}
function seek(n) {
  film.pause();
  updateFrame(n);
  if(film.readyState>=1) film.currentTime=(frame-.65)/24;
}
function mirror() {
  if (!film.paused && !film.seeking && film.readyState>=2) {
    updateFrame(Math.floor(film.currentTime*24)+1);
    draw();
  }
}
function videoFrame(_,metadata) {
  if(!film.paused && !film.seeking) {
    updateFrame(Math.round(metadata.mediaTime*24)+1);
    draw();
  }
  film.requestVideoFrameCallback(videoFrame);
}
if ("requestVideoFrameCallback" in film) film.requestVideoFrameCallback(videoFrame);
else film.addEventListener("timeupdate",mirror);
function toggle() {
  if (film.paused) film.play().catch(e=>{
    if(e.name!=="AbortError") $("notice").textContent="Playback unavailable here. Open the two-take film above.";
  });
  else film.pause();
}
function closeups(ticket) {
  const probe=window.films[shot].net;
  const row=probe.frames[probe.worst-1];
  const [x,y]=row.min_block_xyxy;
  const u=bound(x-232,0,1440),v=bound(y-112,0,840);
  $("detailFrame").textContent="Frame "+n3(probe.worst)+" · x "+x+"  y "+y;
  $("detailName").textContent=names[route]+" · same exposure";
  [["detailA","direct"],["detailB",route]].forEach(([id,arm])=>{
    const img=new Image();
    img.onload=()=>{
      if(ticket!==generation) return;
      const c=$(id).getContext("2d");
      c.drawImage(img,u,v,480,240,0,0,480,240);
      c.strokeStyle="#ffd18c";
      c.lineWidth=1;
      c.strokeRect(x-u-.5,y-v-.5,17,17);
    };
    img.src="media/"+arm+"-"+shot+".png";
  });
}
function select(newShot,newRoute) {
  const ticket=++generation;
  film.pause();
  shot=newShot;
  route=newRoute;
  const name=names[route], item=selected(), base=window.films[shot].direct;
  const ratio=base/item.charged;
  for(const id of ["net","sustain","original","edit"])
    $(id).setAttribute("aria-pressed",String(id===shot || id===route));
  $("challenger").textContent=name.toUpperCase();
  $("ratio").textContent=ratio.toFixed(2)+"×";
  $("verdict").textContent=item.passed?"NUMERICAL PASS":"REJECTED";
  $("verdict").classList.toggle("pass",item.passed);
  $("conclusion").textContent=item.passed?
    "Sustain passed the six checks but cost more than Direct. "+(shot==="edit"?
    "The successful edit took "+item.success.toFixed(2)+" s. The total includes an earlier failed attempt.":
    "A single animation call preserved the poses and changed pixels by at most one code."):
    "This time ratio comes at unequal quality. Net missed the local floor in every frame. The 10× goal requires both speed and fidelity.";
  const max=Math.max(base,item.charged);
  $("times").innerHTML=[["Direct",base,""],[name+" · charged",item.charged,"candidate"],["10× budget",base/10,"goal"]]
    .map(([title,seconds,kind])=>'<label>'+title+'<span>'+seconds.toFixed(2)+' s</span></label><div class="bar '+kind+'"><i style="width:'+100*seconds/max+'%"></i></div>').join("");
  $("fileShot").textContent=shot==="original"?"Three gears":"Two gears";
  $("downloads").innerHTML=["sustain","direct","net"].map(arm=>{
    const key=arm+"-"+shot;
    return '<div><strong>'+names[arm]+'</strong><a download href="projects/'+key+'.blend">Editable .blend ↓</a>'+
      '<a download href="masters/'+key+'.mp4">Lossless RGB ↓</a><a href="media/'+key+'.png">Detail frame ↗</a></div>';
  }).join("");
  $("notice").textContent="";
  $("worst").textContent="Jump to frame "+n3(item.worst)+" · lowest score →";
  closeups(ticket);
  ctx.clearRect(0,0,1920,1080);
  updateFrame(item.worst);
  film.onloadedmetadata=()=>{if(ticket===generation) seek(frame);};
  film.src="media/compare-"+route+"-"+shot+".mp4";
  film.load();
  playLabel();
}
function playLabel(){ $("play").textContent=film.paused ? "▶ Play" : "Ⅱ Pause"; }
film.onplay=playLabel;
film.onpause=playLabel;
film.onseeked=()=>draw();
film.onloadeddata=()=>draw();
film.onerror=()=>{$("notice").textContent="Video unavailable. Check the media folder or open the film above.";};
$("play").onclick=toggle;
$("back").onclick=()=>seek(frame-1);
$("next").onclick=()=>seek(frame+1);
$("worst").onclick=()=>seek(selected().worst);
$("time").oninput=e=>seek(Number(e.target.value));
$("wipe").oninput=e=>{$("split").style.left=e.target.value+"%";draw();};
chart.onclick=e=>seek(Math.floor((e.clientX-chart.getBoundingClientRect().left)*96/chart.clientWidth)+1);
for(const s of ["original","edit"]) $(s).onclick=()=>select(s,route);
for(const r of ["net","sustain"]) $(r).onclick=()=>select(shot,r);
document.addEventListener("keydown",event=>{
  if (event.altKey || event.metaKey || event.ctrlKey || event.target.tagName==="INPUT") return;
  if(event.code==="Space" && event.target.tagName!=="BUTTON") { event.preventDefault(); toggle(); }
  if(["ArrowRight","ArrowLeft"].includes(event.code)){
    event.preventDefault();
    seek(frame+(event.code==="ArrowRight"?1:-1));
  }
});
select(shot,route);
