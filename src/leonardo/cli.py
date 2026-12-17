"""Command-line interface for Leonardo."""
from __future__ import annotations
import argparse,json,shutil,subprocess,sys
from pathlib import Path
from . import __version__
from .backends.blender import BlenderBackend
from .blender.runner import BlenderNotFoundError
from .evaluation import inspect_render
from .learning.skill_store import SkillExperiment,SkillStore
from .planner import BriefPlanner
from .schemas import ScenePlan

def _version(exe):
    if not exe: return "not found"
    try:
        r=subprocess.run([exe,"--version"],capture_output=True,text=True,timeout=10,check=False)
        return (r.stdout or r.stderr).splitlines()[0]
    except (OSError,subprocess.SubprocessError,IndexError): return "found, version unavailable"

def doctor(a):
    blender=shutil.which(a.blender or "blender"); ff=shutil.which("ffmpeg")
    print(json.dumps({"leonardo_version":__version__,"python":sys.version.split()[0],"platform":sys.platform,"blender":_version(blender),"blender_path":blender,"ffmpeg":ff,"ffmpeg_available":bool(ff)},indent=2)); return 0

def plan(a):
    p=BriefPlanner().plan(a.brief,width=a.width,height=a.height,fps=a.fps,duration=a.duration,samples=a.samples)
    print(f"Saved scene plan: {p.save(a.out)}"); print(f"Components: {len(p.components)} | Duration: {p.render.duration_seconds}s"); return 0

def render(a):
    if bool(a.plan)==bool(a.brief): raise ValueError("Provide exactly one creative brief or --plan.")
    p=ScenePlan.load(a.plan) if a.plan else BriefPlanner().plan(a.brief,width=a.width,height=a.height,fps=a.fps,duration=a.duration,samples=a.samples)
    result=BlenderBackend(a.blender).execute(p,a.out); report=inspect_render(a.out,max(2,round(p.render.duration_seconds*p.render.fps)))
    manifest=result.metadata; manifest["artifact_integrity"]={"passed":report.passed,"frame_count":report.frame_count,"invalid_png_frames":list(report.invalid_png_frames),"missing_expected_frames":list(report.missing_expected_frames)}
    (Path(a.out)/"run-manifest.json").write_text(json.dumps(manifest,indent=2))
    print(json.dumps(manifest,indent=2)); return 0 if report.passed else 2

def parser():
    p=argparse.ArgumentParser(prog="leonardo",description="Leonardo autonomous graphics intelligence prototype"); p.add_argument("--version",action="version",version=__version__)
    sub=p.add_subparsers(dest="command",required=True); d=sub.add_parser("doctor"); d.add_argument("--blender"); d.set_defaults(func=doctor)
    def common(x):
        x.add_argument("--out",default="output/scene"); x.add_argument("--width",type=int,default=960); x.add_argument("--height",type=int,default=540); x.add_argument("--fps",type=int,default=24); x.add_argument("--duration",type=float,default=4); x.add_argument("--samples",type=int,default=24)
    q=sub.add_parser("plan"); q.add_argument("brief"); common(q); q.set_defaults(func=plan)
    r=sub.add_parser("render"); g=r.add_mutually_exclusive_group(required=True); g.add_argument("brief",nargs="?"); g.add_argument("--plan"); common(r); r.add_argument("--blender"); r.set_defaults(func=render)
    s=sub.add_parser("skill-record"); s.add_argument("--db",default="output/skills.sqlite3"); s.add_argument("--name",required=True); s.add_argument("--variant",required=True); s.add_argument("--quality",type=float,required=True); s.add_argument("--seconds",type=float,required=True); s.add_argument("--compute",type=float,default=0); s.add_argument("--notes",default="")
    def record(a):
        i=SkillStore(a.db).record(SkillExperiment(a.name,a.variant,a.quality,a.seconds,a.compute,a.notes)); print(f"Recorded experiment {i}"); return 0
    s.set_defaults(func=record)
    ls=sub.add_parser("skills"); ls.add_argument("--db",default="output/skills.sqlite3"); ls.add_argument("--name"); ls.add_argument("--rank",action="store_true")
    def skills(a):
        store=SkillStore(a.db); rows=store.ranked(a.name) if a.rank and a.name else store.experiments(a.name); print(json.dumps(rows,indent=2)); return 0
    ls.set_defaults(func=skills); return p

def main():
    a=parser().parse_args()
    try: raise SystemExit(a.func(a))
    except (ValueError,RuntimeError,BlenderNotFoundError) as e:
        print(f"error: {e}",file=sys.stderr); raise SystemExit(2)
if __name__=="__main__": main()
