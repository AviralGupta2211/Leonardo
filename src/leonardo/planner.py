"""Deterministic planner baseline; later LLM planners implement the same contract."""
from __future__ import annotations
import re
from .schemas import ComponentSpec, RenderSettings, ScenePlan

class BriefPlanner:
    def plan(self,brief: str,*,width:int=960,height:int=540,fps:int=24,duration:float=4.0,samples:int=24)->ScenePlan:
        if not brief or not brief.strip(): raise ValueError("Please provide a non-empty creative brief.")
        slug=re.sub(r"[^a-z0-9]+","-",brief.lower()).strip("-")[:48] or "leonardo-scene"
        c=[]
        def add(name,kind,loc,dim,mat="titanium",parent="root",bevel=.04):
            c.append(ComponentSpec(name,kind,parent,dim,loc,material=mat,bevel=bevel))
        c.append(ComponentSpec("root","empty"))
        add("pelvis","cube",(0,0,2.1),(1.1,.64,.58),"gunmetal")
        add("torso","cube",(0,0,2.95),(1.48,.74,1.15),bevel=.1)
        add("chest_core","sphere",(0,-.405,3.03),(.42,.16,.42),"energy","torso",0)
        add("neck","cylinder",(0,0,3.66),(.34,.34,.32),"brass","torso")
        add("head","cube",(0,-.01,4.02),(.7,.62,.6),"gunmetal",bevel=.08)
        add("visor","cube",(0,-.34,4.08),(.48,.055,.16),"energy","head",.025)
        for side,x in (("L",-1.0),("R",1.0)):
            sh=f"shoulder_{side}"; arm=f"upper_arm_{side}"; el=f"elbow_{side}"
            add(sh,"sphere",(x,0,3.42),(.48,.48,.48),"brass",bevel=0)
            add(arm,"cube",(x*1.12,0,2.91),(.48,.54,.91),parent=sh,bevel=.07)
            add(el,"cylinder",(x*1.12,0,2.4),(.27,.27,.27),"brass",arm)
            add(f"forearm_{side}","cube",(x*1.12,-.015,1.99),(.43,.52,.7),"gunmetal",el,.06)
            add(f"hand_{side}","cube",(x*1.12,-.02,1.56),(.42,.42,.35),parent=el,bevel=.05)
            add(f"piston_{side}","cylinder",(x*.82,.37,2.72),(.12,.12,.86),"chrome",sh,.015)
        for side,x in (("L",-.38),("R",.38)):
            hip=f"hip_{side}"; knee=f"knee_{side}"
            add(hip,"sphere",(x,0,1.91),(.4,.43,.4),"brass",bevel=0)
            add(f"thigh_{side}","cube",(x,0,1.38),(.48,.57,.91),parent=hip,bevel=.07)
            add(knee,"cylinder",(x,-.01,.9),(.3,.3,.3),"gunmetal",hip)
            add(f"shin_{side}","cube",(x,.015,.48),(.44,.53,.75),parent=knee,bevel=.06)
            add(f"foot_{side}","cube",(x,-.24,.15),(.56,.9,.28),"gunmetal",knee,.06)
        for side,x in (("L",-.48),("R",.48)):
            for i,z in enumerate((2.62,2.88,3.14,3.4)):
                add(f"torso_fastener_{side}_{i}","cylinder",(x,-.385,z),(.055,.055,.055),"chrome","torso",0)
        plan=ScenePlan(slug,brief.strip(),components=tuple(c),render=RenderSettings(width,height,fps,duration,samples))
        plan.validate(); return plan
