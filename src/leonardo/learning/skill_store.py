"""SQLite evidence ledger; stores benchmark results, not self-modifying code."""
from __future__ import annotations
from dataclasses import asdict,dataclass
from pathlib import Path
import math,sqlite3

@dataclass(frozen=True)
class SkillExperiment:
    skill_name:str
    version:str
    quality_score:float
    elapsed_seconds:float
    compute_cost:float=0.0
    notes:str=""
    def validate(self):
        if not self.skill_name.strip() or not self.version.strip(): raise ValueError("Skill name and version are required.")
        if not 0<=self.quality_score<=1: raise ValueError("quality_score must be between 0 and 1.")
        if self.elapsed_seconds<=0: raise ValueError("elapsed_seconds must be greater than zero.")
        if self.compute_cost<0: raise ValueError("compute_cost cannot be negative.")

class SkillStore:
    def __init__(self,database:str|Path):
        self.database=Path(database); self.database.parent.mkdir(parents=True,exist_ok=True); self._init()
    def _connect(self):
        c=sqlite3.connect(self.database); c.row_factory=sqlite3.Row; return c
    def _init(self):
        with self._connect() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS skill_experiments(id INTEGER PRIMARY KEY AUTOINCREMENT,skill_name TEXT NOT NULL,version TEXT NOT NULL,quality_score REAL NOT NULL,elapsed_seconds REAL NOT NULL,compute_cost REAL NOT NULL,notes TEXT NOT NULL DEFAULT '',created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
            c.execute("CREATE INDEX IF NOT EXISTS idx_skill_name ON skill_experiments(skill_name)")
    def record(self,e:SkillExperiment)->int:
        e.validate()
        with self._connect() as c:
            cur=c.execute("INSERT INTO skill_experiments(skill_name,version,quality_score,elapsed_seconds,compute_cost,notes) VALUES(:skill_name,:version,:quality_score,:elapsed_seconds,:compute_cost,:notes)",asdict(e))
            return int(cur.lastrowid)
    def experiments(self,skill_name:str|None=None):
        with self._connect() as c:
            rows=c.execute("SELECT * FROM skill_experiments WHERE skill_name=? ORDER BY id DESC",(skill_name,)).fetchall() if skill_name else c.execute("SELECT * FROM skill_experiments ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]
    def ranked(self,skill_name:str,*,quality_weight:float=1,time_weight:float=.03,compute_weight:float=.03):
        rows=self.experiments(skill_name)
        for r in rows:
            r["utility_score"]=quality_weight*float(r["quality_score"])-time_weight*math.log1p(float(r["elapsed_seconds"]))-compute_weight*math.log1p(float(r["compute_cost"]))
        return sorted(rows,key=lambda r:float(r["utility_score"]),reverse=True)
