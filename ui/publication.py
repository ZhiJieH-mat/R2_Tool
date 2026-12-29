"""Origin numeric tables, native single-record exchange and publication figures."""
from pathlib import Path
import csv, re, tempfile
from itertools import zip_longest
import numpy as np
from PySide6 import QtWidgets as W
from matplotlib.backends.backend_qtagg import NavigationToolbar2QT
from core.models.kinetics import analyze_pm_si
from core.models.leakage import analyze_lm_si

def setup(w,menu,bar):
    menu.addAction("导出处理溯源 JSON",w.val_ws._export_recipe_dialog)
    w.tree_panel.export_requested.connect(lambda recs,ext:export(w,recs,ext))
    b=W.QPushButton("导出 Origin 绘图数据")
    b.clicked.connect(lambda:export(w))
    bar.addWidget(b)
    for t in w.tabs.findChildren(NavigationToolbar2QT):
        t.addAction("SCI 导出",lambda checked=False,t=t:save_fig(w,t.canvas.figure))

def report(w,path,sheets,writer):
    d=getattr(getattr(w,"store",None),"pzm",{}).get(getattr(w,"_active_pzm_uid",None))
    if d:
        import r2core
        from openpyxl import load_workbook
        page=w.val_ws
        sheets["Summary"].append(["四模型数据源",f"{d.sample_id} / {w.store.tags.get(d.uid,'')} / {d.name} / {d.uid}"])
        if page.bundle:
            with tempfile.TemporaryDirectory() as tmp:
                fn=Path(tmp)/"model.xlsx"
                r2core.write_validation_xlsx(fn,page.bundle)
                book=load_workbook(fn,data_only=True)
                for sh in book:
                    sheets[sh.title]=[list(row) for row in sh.values]
                book.close()
        else:sheets["Summary"].append(["模型不可用",page.origins.text()])
    else:sheets["Summary"].append(["四模型","未选择 PZM"])
    append_report(w,sheets)
    return writer(path,sheets)

def record(w,k,d):
    props={"TfaModule":k,"SampleName":d.sample_id,"Measurement Status":d.status}
    if k!="CVM":props.update({"Thickness [nm]":d.thickness_m*1e9,"Area [mm2]":d.area_m2*1e6})
    out=Origin()
    out.summary.update({"记录":("",[d.name]),"来源文件":("",[d.source]),"UID":("",[d.uid]),"轮次":("",[w.store.tags.get(d.uid,"")]),"测量状态":("1",[d.status])})
    def summary(name,unit,v):out.summary[name]=(unit,[v])
    def add(name,u,v):out[name]=(u,np.atleast_1d(v))
    def raw(names,units,vals):
        for name,u,v in zip(names.split(),units.split(),vals):add(name,u,v)
    extra={}
    if k=="PZM":
        props.update({"Channel":d.channel,"SingleLoop":"YES","Hysteresis Frequency [Hz]":d.freq_hz,"Hysteresis Amplitude [V]":d.amp_v})
        h="Time [s]\tV+ [V]\tP1 [uC/cm2]\tD1 [nm]"
        vals=[d.t_s,d.v_v,d.d_cm2*100,d.u_m*1e9]
        if d.i_a is not None:
            h+="\tI1 [A]"
            vals.append(d.i_a)
        raw("t V D_raw u_raw I_raw","s V μC/cm² nm A",vals)
        p=w.pzm_ws._run_pipeline(d)
        b=w.pzm_ws._run_pipeline(d,baseline=True)
        r=w.store.settings.get("r2_gohm",0)
        leak=d.v_v/(r*1e9) if r and not d.is_spliced_p1 else np.zeros_like(d.v_v)
        raw("E D_before D_after D_leak S_before S_after active I_leak","MV/m μC/cm² μC/cm² μC/cm² % % 1 A",
            [p.e_vm/1e6,b.d_ref_cm2*100,p.d_ref_cm2*100,p.leak_cm2*100,b.s_corr*100,p.s_corr*100,p.active_mask,leak])
        if d.i_a is not None:add("I_after","A",d.i_a-leak)
        kat,harm=w.es_ws._run_for_ds(d)
        add("D_Kat","μC/cm²",kat["d_uC"])
        add("S_Kat","%",kat["s_hf"]*100)
        add("Kat_in_fit","1",np.isfinite(kat["s_pred_k"]) if kat["ok_k"] else np.zeros(d.n))
        for key in ("a","k"):
            if kat.get("ok_"+key):
                add("S_fit_"+key,"%",kat["s_pred_"+key]*100)
                add("resid_"+key,"nm",kat["resid_"+key+"_nm"])
                summary("Q_"+key,"m⁴/C²",kat["q_"+key])
                summary("RMSE_"+key,"nm",kat["rmse_"+key+"_nm"])
                summary("R_squared_"+key,"1",kat["r2_"+key])
        summary("d_c","pm/V",kat["d_c"])
        summary("剔除点数","1",len(w.store.get_recipe(d.uid).excluded_indices))
        summary("Katsouras参拟点数","1",kat["n_valid"] if kat["ok_k"] else 0)
        summary("全圈判定","",kat["note"] or "拟合成功")
        summary("去漂移","",w.strain_combo.currentText())
        if harm is not None:
            for key,v in vars(harm).items():
                for tail,u,f in [("_mv","pm/V",1e12),("_m_s","nm/s",1e9),("_m","nm",1e9),("_deg","°",1),("_pct","%",1),("_m2_V2","m²/V²",1),("_pts","1",1)]:
                    if key.endswith(tail):
                        summary("harm_"+key.removesuffix(tail) if tail!="_pts" else "harm_n_pts",u,v*f)
                        break
    elif k=="PM":
        props.update({"Pulse Sequence":d.sequence,"Pund Amplitude [V]":d.amp_v})
        vals=[]
        for sym in d.sequence:
            a=d.pulses[sym]
            vals.extend([a.t_raw_s,a.v_v,a.i_a,a.p_cm2*100])
            raw(" ".join(sym+"_raw_"+j for j in "tVIP"),"s V A μC/cm²",vals[-4:])
        h="\t".join(["Time [s]\tV [V]\tI [A]\tP [uC/cm2]"]*len(d.sequence))
        a=analyze_pm_si(d)
        extra=a.columns
        summary("脉冲序列","",d.sequence)
        summary("分析说明","",a.summary_text)
        for key in ("p0_cm2","pr_cm2","dp1_cm2","dp2_cm2"):
            v=getattr(a,key)
            if v is not None:summary(key.split("_")[0],"μC/cm²",v*100)
        if a.eta_pct is not None:summary("eta","%",a.eta_pct)
        for key,v in extra.items():
            if key.endswith("_delta"):summary(key+"_end","μC/cm²",v[-1])
    elif k=="LM":
        h="Voltage [V]\tLeakage Current Density [uA/cm2]\tMedian Current Density [uA/cm2]\tCurrent Range [1]\tMeasurement Status [1]"
        vals=[d.v_v,d.j_leak_am2*100,d.j_med_am2*100,d.i_range,d.point_status]
        median=w.lm_ws.median.isChecked()
        lm=analyze_lm_si(d,w.lm_ws.branch.currentIndex(),median)
        extra=lm.columns
        for key,u,value in [("支路","",w.lm_ws.branch.currentText()),("电流来源","","J_median" if median else "J_leak"),
                ("R_dc","GΩ",lm.r_dc_ohm/1e9),("n","1",lm.power_n),("RMSE_Ohm","μA/cm²",lm.rmse_ohm_am2*100),
                ("RMSE_Power","μA/cm²",lm.rmse_pow_am2*100),("PF_R_squared","1",lm.pf_r2),("参拟点数","1",lm.n_used),("分析说明","",lm.summary_text)]:
            summary(key,u,value)
        add("range","1",d.i_range)
        j=vals[2 if median else 1]
        add("J_selected","μA/cm²",j)
        for m in ("Ohm","Power"):
            if m in extra:add(m+"_resid","μA/cm²",j-extra[m])
    else:
        props.update({"EpsAv [1]":d.eps_r,"d33av [nm/V]":d.d33_av_mv*1e9,"TanDav [1]":d.tan_d_av})
        h="Bias [V]\tC [F]\ttan(delta)\td33 [nm/V]\tphi33"
        vals=list(np.asarray(d.bias_rows,float).reshape(-1,5).T)
        vals[3]=vals[3]*1e9
        raw("Bias C tan_delta d33 phase","V pF 1 pm/V °",[vals[0],vals[1]*1e12,vals[2],vals[3]*1000,vals[4]])
        summary("eps_r","1",d.eps_r)
        summary("tan_avg","1",d.tan_d_av)
        summary("d33_avg","pm/V",d.d33_av_mv*1e12)
    for key,v in extra.items():
        unit=next((u for end,u in [("MVm","MV/m"),("GOhm","GΩ"),("V","V"),("mA","mA"),("us","μs"),("ms","ms")] if key.endswith(end)),None)
        add(key,unit or ("1" if key in ("status","fit_used") else "μA/cm²" if k=="LM" else "μC/cm²"),v)
    for key,(u,v) in list(out.items()):
        if u=="A":out[key]=("mA",v*1000)
    return out,(props,h,vals)

def numeric(v):
    if isinstance(v,str):
        try:v=float(v)
        except ValueError:return None
    return float(v) if isinstance(v,(float,int,np.number,np.bool_)) and np.isfinite(v) else None

class Origin(dict):
    """Only sample-aligned columns belong in the mapping itself."""
    def __init__(self):
        super().__init__()
        self.curves={}
        self.summary={}

def clean(x):
    if isinstance(x,str):
        return "'"+x if x.startswith("=") else x
    return numeric(x)

def rows(out,comment):
    yield list(out)
    yield [u for u,v in out.values()]
    yield [" ".join(comment.splitlines())]*len(out)
    for row in zip_longest(*(v for u,v in out.values())):
        yield list(map(clean,row))

def write(path,out,comment,dat=None):
    if path.suffix.lower()==".xlsx":
        from openpyxl import Workbook
        b=Workbook(write_only=True)
        for title,data in [("实验与逐点数据",out),("拟合曲线数据",out.curves),("汇总参数与判定",out.summary)]:
            if data and any(len(v) for u,v in data.values()):
                sh=b.create_sheet(title)
                for row in rows(data,comment):sh.append(row)
        if not b.sheetnames:raise ValueError("没有可用数据")
        b.save(path)
    elif path.suffix.lower()==".dat":
        props,h,vals=dat
        with path.open("w",encoding="utf-8") as f:
            for k,v in props.items():print(k,v,sep=": ",file=f)
            print(h,file=f)
            for row in zip_longest(*vals,fillvalue=np.nan):print(*row,sep="\t",file=f)
            for row in rows(out,comment):print("# "+"\t".join("" if x is None else str(x) for x in row),file=f)
    else:
        if not out or not any(len(v) for u,v in out.values()):
            raise ValueError("没有原始采样点，请选择 Excel 导出汇总。")
        with path.open("w",newline="",encoding="utf-8-sig") as f:csv.writer(f).writerows(rows(out,comment))

def unit(k):
    if k in ("Psw","pred","residual","A","A_input","RMSE"):return "μC/cm²"
    if k in ("group","E_group","Ec+","Ec−"):return "MV/m"
    if k=="X1000_E":return "m/GV"
    if k in ("lo_uC2","hi_uC2"):return "μC²/cm⁴"
    if k in ("Q","Q 全圈","单圈 Q","共享 b","约束 Q","q_in","q_out","q_mean"):return "m⁴/C²"
    if k in ("总 d33","d33"):return "pm/V"
    for key,u in [("_MVm","MV/m"),("_ms","ms"),("_pct","%"),("_pm_v","pm/V"),("_m4_c2","m⁴/C²"),("_uC_cm2","μC/cm²"),("_nm","nm")]:
        if k.endswith(key):return u
    return next((u for u in ("μC/cm²","MV/m","GΩ","m⁴/C²","pm/V","nm","mA","%","kJ/m³") if u in k),"1")

def table(cols,head,data,prefix=""):
    for k,values in zip(head,zip(*data)):
        u=unit(k) if any(numeric(v) is not None for v in values) else ""
        cols[prefix+k]=(u,values)

def kinetics(k):
    out=Origin()
    keys=["index","group","E_MVm","t_ms","Psw","selected","fit_used","pred","residual"]
    for key in keys:
        out[key]=(unit(key),[numeric(r.get(key)) for r in k.rows])
    out.curves.update(k.export_curves)
    # One audit row per source point, including unchecked and invalid records.
    data=[]
    for i,r in enumerate(k.rows):
        row={key:v for key,v in r.items() if key not in ("used","source","pred","residual")}
        row["来源文件"]=str(k.sources[i])
        row["模型"]=k.method.currentText()
        row["信号"]=k.pol.currentText() if k.pol.isEnabled() else "CSV"
        for key in ("index","group","E_MVm","t_ms","Psw","A_input"):
            if numeric(row.get(key)) is not None:row[key]=numeric(row[key])
        if k.m and "X1000_E" in row:
            row["ln_t0_fit"]=k.m["slope"]*row["X1000_E"]+k.m["intercept"]
            row["ln_t0_residual"]=row["ln_t0"]-row["ln_t0_fit"]
        data.append(row)
    names=list(dict.fromkeys(key for row in data for key in row))
    table(out.summary,names,[[row.get(key) for key in names] for row in data])
    for key,v in k.m.items():
        if key not in ("Ea_vm","t_inf_s"):out.summary["Merz_"+key]=(unit(key),[v])
    out.summary["拟合提示"]=("",[k.result.text()])
    return out

def liu_curves(out,bundle):
    if not bundle:return
    for zero,fit in (("raw",bundle.liu_raw),("centered",bundle.liu_cen)):
        for side,b in (("pos",fit.pos),("neg",fit.neg)):
            if "g" not in b or "fit_mean" not in b:continue
            prefix=f"Liu_{zero}_{side}_"
            g=b["g"]
            out.curves[prefix+"D2"]=("μC²/cm⁴",g*1e4)
            q,c=b["fit_mean"]
            for name,y in [("in",b["ys_in"]),("out",b["ys_out"]),("mean",b["y_mean"]),("fit",q*g+c)]:
                out.curves[prefix+"S_"+name]=("%",y*100)

def current(w):
    i=w.tabs.currentIndex()
    note=w.val_ws.notes_edit.text()
    if i==4:
        v=w.val_ws
        values=v.validation_bundle()
        d=w.store.pzm.get(w._active_pzm_uid)
        out=record(w,"PZM",d)[0] if d else Origin()
        table(out.summary,values.keys(),[values.values()])
        liu_curves(out,v.bundle)
        return out,note+" "+v.origins.text()
    tab=w.tabs.currentWidget()
    page=tab.currentWidget()
    if page is w.kin:
        if not page.fitted:raise ValueError("请先按勾选拟合")
        return kinetics(page),note+" "+page.method.currentText()+" "+(page.pol.currentText() if page.pol.isEnabled() else "CSV")
    k=["PZM","PZM","PM","CVM" if tab.currentIndex() else "LM"][i]
    d=getattr(w.store,k.lower()).get(getattr(w,"_active_"+k.lower()+"_uid"))
    if not d:raise ValueError("请先选择对应记录")
    out,_=record(w,k,d)
    note=conditions(w,d)
    if page in w.pages.values() and page.kind!="CVM":
        page.compute()
        if not page.data:raise ValueError(page.note.text())
        table(out.summary,page.head,page.data,page.kind+"_")
        if page.kind=="Liu":liu_curves(out,page.bundle)
        note+=" "+page.note.text()
    return out,note

def archive(records):
    names=list(dict.fromkeys(key for rec in records for key in rec))
    units={key:u for rec in records for key,(u,v) in rec.items()}
    result=[[key+(f" ({units[key]})" if units[key] not in ("","1") else "") for key in names]]
    for rec in records:
        for row in zip_longest(*(rec.get(key,("",[]))[1] for key in names)):
            result.append([clean(x) for x in row])
    return result

def append_report(w,sheets):
    d=w.store.pzm.get(w._active_pzm_uid)
    if d and w.val_ws.bundle:
        kat=w.val_ws.bundle.kat
        sheets["Summary"]+=[["手动剔除点数",len(w.store.get_recipe(d.uid).excluded_indices)],
            ["Katsouras 参拟点数",kat.n_valid if kat.ok_k else 0],["残差定义","全圈位移预测减实测；Liu 仍使用完整时序"]]
    for kind,name in [("PZM","PZM_全圈与谐波"),("PM","PM_汇总"),("LM","LM_导电拟合"),("CVM","CVM_摘要")]:
        groups=[]
        for item in getattr(w.store,kind.lower()).values():
            try:
                groups.append(record(w,kind,item)[0].summary)
            except (ValueError,KeyError,IndexError,ArithmeticError,np.linalg.LinAlgError) as e:
                groups.append({"记录":("",[item.name]),"来源文件":("",[item.source]),"异常":("",[str(e)])})
        if groups:sheets[name]=archive(groups)
    if w.kin.fitted:
        out=kinetics(w.kin)
        for key in ("pred","residual"):out.summary[key]=out[key]
        sheets["动力学_KAI_Merz"]=archive([out.summary])
    elif w.kin.table.rowCount():
        t=w.kin.table
        sheets["动力学_未拟合"]=[[t.horizontalHeaderItem(j).text() for j in range(t.columnCount())]]+[
            [clean(t.item(i,j).text()) if t.item(i,j) else None for j in range(t.columnCount())] for i in range(t.rowCount())]


def conditions(w,d):
    r=w.store.settings.get("r2_gohm",0) if not getattr(d,"is_spliced_p1",False) else 0
    fields=[d.name,str(d.source),d.uid,w.store.tags.get(d.uid,""),w.val_ws.notes_edit.text()]
    if hasattr(d,"freq_hz"):fields.extend([f"{d.freq_hz} Hz",f"R₂={r or '∞'} GΩ",d.channel])
    if hasattr(d,"area_m2"):fields.append(f"{d.area_m2*1e6:g} mm², {d.thickness_m*1e6:g} μm")
    if hasattr(d,"j_leak_am2"):fields.extend([w.lm_ws.branch.currentText(),w.lm_ws.median.text() if w.lm_ws.median.isChecked() else "J_leak"])
    return " · ".join(fields)

def export(w,recs=None,ext=None):
    try:
        if recs:
            folder=W.QFileDialog.getExistingDirectory(w,"选择导出目录")
            if not folder:return
            path=Path(tempfile.mkdtemp(prefix="R2_",dir=folder))
            for n,(k,uid) in enumerate(recs):
                d=getattr(w.store,k.lower())[uid]
                out,dat=record(w,k,d)
                name=re.sub(r'[^\w.-]',"_",d.name)[:65]
                write(path/f"{n+1:04}_{k}_{name}.{ext}",out,conditions(w,d),dat)
        else:
            out,note=current(w)
            name,fmt=W.QFileDialog.getSaveFileName(w,"导出 Origin 绘图数据","Origin","Excel (*.xlsx);;CSV 仅逐点 (*.csv)")
            if not name:return
            path=Path(name)
            if path.suffix.lower() not in (".csv",".xlsx"):path=Path(name+(".csv" if "csv" in fmt else ".xlsx"))
            write(path,out,note)
        w.status_lbl.setText("已导出 "+str(path))
    except Exception as e:W.QMessageBox.warning(w,"导出未完成",str(e))

def render(fig,path,index=-1,chinese=False,width=85):
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib import rc_context
    from matplotlib.collections import PathCollection
    from matplotlib.patches import Rectangle
    axes=fig.axes if index<0 else [fig.axes[index]]
    cols=2 if len(axes)>1 and width>85 else 1
    count=(len(axes)+cols-1)//cols
    def label(s):
        if chinese:return s
        for a,b in {"峰值居中":"Peak-centered","原始":"Raw","纯电致伸缩":"Pure ES","含耦合项":"Coupled","各模型":"Model","未通过判据，仅供探索":"Exploratory","扣漏后":"Corrected","同法处理位移":"Displacement","未扣漏":"Uncorrected","电滞回线":"Hysteresis","应变蝴蝶曲线":"Displacement","电致伸缩":"Electrostriction","电流":"Current","实测":"Measured","偏置电压":"Bias","相对时间":"Time","时间":"Time","电压":"Voltage","极化":"Polarization","拟合用点":"Fit points","拟合":"Fit","正侧":"Positive","负侧":"Negative","带符号":"Signed","残差":"Residual","应变":"Strain","场强":"Field","均值":"Mean","翻转":"Switching","频率":"Frequency","预测":"Predicted","位移":"Displacement","相位":"Phase","偏移":"Offset","入峰":"Inbound","离峰":"Outbound"}.items():s=s.replace(a,b+" ")
        return re.sub("[一-鿿，。：、（）]+"," ",s).strip()
    fonts=["Times New Roman","SimSun","DejaVu Sans"] if chinese else ["Arial","DejaVu Sans"]
    with rc_context({"font.family":fonts,"font.size":8,"axes.grid":False,"pdf.fonttype":42,"svg.fonttype":"path","savefig.transparent":False}):
        dest=Figure(figsize=(width/25.4,width/25.4*.78*count/cols),layout="constrained",facecolor="white")
        FigureCanvasAgg(dest)
        for n,a in enumerate(axes):
            b=dest.add_subplot(count,cols,n+1)
            b.set(xscale=a.get_xscale(),yscale=a.get_yscale(),xlabel=label(a.get_xlabel()),ylabel=label(a.get_ylabel()),xlim=a.get_xlim(),ylim=a.get_ylim())
            b.set_title(label(a.get_title()),fontsize=8,wrap=True)
            for l in a.lines:
                if not l.get_visible():continue
                x,y=l.get_data()
                tr=l.get_transform()
                if tr==a.get_yaxis_transform():x=b.get_xlim()
                elif tr==a.get_xaxis_transform():y=b.get_ylim()
                b.plot(x,y,color=l.get_color(),ls=l.get_linestyle(),marker=l.get_marker(),ms=3,lw=1,label=label(l.get_label()),alpha=l.get_alpha())
            for c in a.collections:
                if isinstance(c,PathCollection) and c.get_visible():
                    xy=c.get_offsets()
                    b.scatter(*xy.T,s=10,facecolors=c.get_facecolors(),edgecolors=c.get_edgecolors(),label=label(c.get_label()))
            for p in a.patches:
                if isinstance(p,Rectangle) and p.get_visible() and p.get_data_transform()==a.transData:
                    b.bar(p.get_x(),p.get_height(),p.get_width(),bottom=p.get_y(),align="edge",color=p.get_facecolor())
            from matplotlib.ticker import FixedLocator
            for axis,orig in [(b.xaxis,a.xaxis),(b.yaxis,a.yaxis)]:
                if isinstance(orig.get_major_locator(),FixedLocator):
                    axis.set_ticks(orig.get_ticklocs(),[label(t.get_text()) for t in orig.get_ticklabels()])
            b.grid(False)
            if b.get_legend_handles_labels()[0]:b.legend(fontsize=6,frameon=False)
        dest.savefig(path,dpi=600,facecolor="white")

def save_fig(w,fig):
    if not fig.axes:return
    item,ok=W.QInputDialog.getItem(w,"SCI 导出","语言 / 栏宽",["英文 SCI 85 mm","英文 SCI 170 mm","中文期刊 85 mm","中文期刊 170 mm"],0,False)
    if not ok:return
    choices=["整图"]+[f"{i+1} {a.get_title()}" for i,a in enumerate(fig.axes)]
    target,ok=W.QInputDialog.getItem(w,"SCI 导出","范围",choices,0,False)
    if not ok:return
    name,fmt=W.QFileDialog.getSaveFileName(w,"SCI 导出","Figure","SVG (*.svg);;PDF (*.pdf);;PNG (*.png);;TIFF (*.tiff)")
    if not name:return
    if Path(name).suffix.lower() not in (".png",".tiff",".pdf",".svg"):name+="."+fmt.split()[0].lower()
    try:render(fig,name,choices.index(target)-1,item.startswith("中"),85 if "85" in item else 170)
    except Exception as e:W.QMessageBox.warning(w,"无法出图",str(e))


