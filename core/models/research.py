"""Explicit SI boundary for established full-loop and branch algorithms."""
import numpy as np
import r2core as C

def record(ds):
    return C.Record(ds.name,ds.thickness_m*1e6,ds.area_m2*1e6,ds.freq_hz,ds.amp_v,
        ds.t_s,ds.v_v,ds.d_cm2*100,ds.u_m*1e9,status=ds.status,i=ds.i_a,
        channel=ds.channel,i_range=ds.i_range_a,source=ds.source,timestamp=ds.timestamp)

def sensitivity(rec,opt):
    for resistance in C.PRESET_R2:
        x=C.compute(rec,resistance,opt)
        yield [resistance,x.pr,x.ec_up,x.ec_down,x.e_bias,x.area,x.closure,x.q_full," / ".join(x.cross_notes)]

def peaks(rec,liu):
    e=rec.v/rec.thickness_um
    for sg,s in [(1,liu.pos),(-1,liu.neg)]:
        k=None
        if rec.i is not None:
            ids=np.flatnonzero((sg*e>0)&(sg*rec.i>0))
            if ids.size: k=int(ids[np.argmax(sg*rec.i[ids])])
        z=liu.d_uC
        hits=np.flatnonzero((sg*z[:-1]<=0)&(sg*z[1:]>0)&(sg*np.diff(e)>0))
        ec=np.nan
        if len(hits)==1:
            j=hits[0]
            ec=e[j]-z[j]*np.diff(e)[j]/np.diff(z)[j]
        overlap=k is not None and (k==s.get("pk") or any(k in s.get(t,[]) for t in ("idx_in","idx_out")))
        yield sg,k,ec,overlap,s

