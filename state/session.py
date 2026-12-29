"""Portable project data, no GUI or executable serialization."""
import json, os, tempfile, math
from datetime import datetime
from pathlib import Path
from dataclasses import asdict
import numpy as np
from io_layer import unit_converter as U
from .project_store import ProjectStore, ProcessingRecipe

DATA=dict(pzm=U.PZMDatasetSI,pm=U.PMDatasetSI,lm=U.LMDatasetSI,cvm=U.CVMSummarySI)
def log(store,action,**details):
    store.history.append(dict(time=datetime.now().isoformat(timespec="seconds"),action=action,
                              state_tag=store.param_registry.state_tag,details=details))

def clean(v):
    if isinstance(v,np.ndarray): return {"array":[clean(x) for x in v.tolist()]}
    if isinstance(v,np.generic): return clean(v.item())
    if isinstance(v,float) and not math.isfinite(v): return {"special":str(v)}
    if isinstance(v,dict): return {k:clean(x) for k,x in v.items()}
    if isinstance(v,(tuple,list)): return [clean(x) for x in v]
    return v

def hook(v):
    if set(v)=={"array"} and isinstance(v["array"],list):
        a=np.asarray(v["array"],float)
        a.setflags(write=False)
        return a
    if set(v)=={"special"} and v["special"] in ("inf","-inf","nan"): return float(v["special"])
    return v

def save(store,path,ui):
    payload=dict(version=1,settings=store.settings,recipes={k:v.to_dict() for k,v in store.recipes.items()},
        registry=store.param_registry.to_dict(),tags=store.tags,history=store.history,ui=ui,
        datasets={k:[asdict(d) for d in getattr(store,k).values()] for k in DATA})
    path=Path(path)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False,mode="w",encoding="utf8") as f:
        tmp=Path(f.name)
        try:
            json.dump(clean(payload),f,ensure_ascii=False,allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        except Exception:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try: os.replace(tmp,path)
    finally: tmp.unlink(missing_ok=True)

def load(path):
    obj=json.loads(Path(path).read_text(encoding="utf8"),object_hook=hook)
    if obj.get("version")!=1: raise ValueError("不支持的项目版本")
    store=ProjectStore()
    for k,cls in DATA.items():
        for row in obj["datasets"][k]:
            if k=="pm": row["pulses"]={s:U.PulseWaveSI(**p) for s,p in row["pulses"].items()}
            getattr(store,"add_"+k)(cls(**row))
    store.settings.update(obj["settings"])
    store.param_registry.load_dict(obj["registry"])
    store.tags=obj["tags"]
    store.history=obj["history"]
    store.recipes.update({k:ProcessingRecipe.from_dict(v) for k,v in obj["recipes"].items()})
    return store,obj["ui"]

