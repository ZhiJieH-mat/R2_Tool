import csv
import numpy as np
from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt
from matplotlib.figure import Figure
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg,NavigationToolbar2QT
from core.models.research import record,peaks,sensitivity,C
from state.session import log

HEADERS = dict(center="居中", cut_pct="下限 %", polarity="极性",lo_uC2="下界 (μC/cm²)²",
    hi_uC2="上界 (μC/cm²)²",n_in="入峰点数",n_out="离峰点数",q_in="入峰 Q",q_out="离峰 Q",
    r2_in="入峰 R²",r2_out="离峰 R²",q_mean="平均 Q",gap_nm="间隙 nm",
    rel_gap_pct="相对间隙 %",dq_pct="Q 差异 %",ok="通过",status="判定")

def fmt(x):
    if isinstance(x,(bool,np.bool_)): return "是" if x else "否"
    if isinstance(x,str): return {"pos":"正侧","neg":"负侧"}.get(x,x)
    return f"{x:.6g}" if isinstance(x,float) else str(x)

class Research(W.QWidget):
    def __init__(self,win,kind):
        super().__init__()
        self.win,self.kind=win,kind
        layout=W.QVBoxLayout(self)
        bar=W.QHBoxLayout()
        layout.addLayout(bar)
        def button(label,fn):
            b=W.QPushButton(label)
            b.clicked.connect(fn)
            bar.addWidget(b)
            return b
        self.cut=W.QSpinBox()
        self.cut.setRange(1,99)
        self.cut.setValue(70)
        self.side=W.QComboBox()
        self.side.addItems(["正侧","负侧"])
        self.center=W.QCheckBox("峰值居中")
        self.p0=W.QDoubleSpinBox()
        self.p0.setDecimals(6)
        self.p0.setRange(-1000,1000)
        self.p0.setValue(5.6)
        if kind in ("Liu","峰值"):
            bar.addWidget(W.QLabel("D² 下限 %"))
            bar.addWidget(self.cut)
            bar.addWidget(self.center)
        if kind=="Liu":
            bar.addWidget(self.side)

        if kind=="联合":
            bar.addWidget(W.QLabel("P₀ (μC/cm²)"))
            bar.addWidget(self.p0)
        if kind=="敏感性":
            self.zoom_valid=W.QCheckBox("仅缩放有效区间（隐藏过扣极值）")
            self.zoom_valid.setChecked(True)
            self.zoom_valid.setToolTip("只用面积与 Pr 非负、矫顽场方向正常的有限点确定纵轴；表格保留所有档位。")
            self.zoom_valid.toggled.connect(self.refresh)
            bar.addWidget(self.zoom_valid)
        bar.addStretch()
        self.note=W.QLabel()
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        self.fig=Figure(figsize=(7,3),layout="constrained")
        self.canvas=FigureCanvasQTAgg(self.fig)
        layout.addWidget(NavigationToolbar2QT(self.canvas,self))
        split=W.QSplitter(Qt.Vertical)
        self.table=W.QTableWidget()
        self.table.setEditTriggers(W.QAbstractItemView.NoEditTriggers)
        split.addWidget(self.canvas)
        split.addWidget(self.table)
        split.setSizes([330,190])
        layout.addWidget(split,1)
        for signal in (self.cut.valueChanged,self.side.currentIndexChanged,self.center.toggled,self.p0.valueChanged):
            signal.connect(self.refresh)

    def refresh(self,*args):
        if not self.isVisible() and not getattr(self,"force",False): return
        self.compute()

    def compute(self):
        self.table.clear()
        self.table.setRowCount(0)
        self.fig.clear()
        self.bundle=None
        self.data=[]
        try:
            self.draw()
            self.table.setColumnCount(len(self.head))
            self.table.setHorizontalHeaderLabels([HEADERS.get(k,k) for k in self.head])
            self.table.setRowCount(len(self.data))
            for i,row in enumerate(self.data):
                for j,x in enumerate(row):
                    self.table.setItem(i,j,W.QTableWidgetItem(fmt(x)))
            self.table.resizeColumnsToContents()
            for ax in self.fig.axes:
                ax.grid(alpha=.25)
                if ax.get_legend_handles_labels()[0]: ax.legend(fontsize=7)
        except Exception as err:
            self.data=[]
            self.note.setText(str(err))
        self.canvas.draw_idle()

    def showEvent(self,event):
        super().showEvent(event)
        self.compute()

    def draw(self):
        w=self.win
        st=w.store
        if self.kind=="CVM":
            d=st.cvm.get(w._active_cvm_uid)
            if d is None: raise ValueError("请在样品树选择 CVM 记录")
            self.note.setText(f"{d.name}  ·  εr {d.eps_r:.6g}   tanδ {d.tan_d_av:.5g}   d33 {d.d33_av_mv*1e12:.5g} pm/V   状态 {d.status}")
            self.head=["偏置 V","C (pF)","tanδ","d33 (pm/V)","相位 °"]
            self.data=[[v,c*1e12,t,u*1e12,p] for v,c,t,u,p in d.bias_rows]
            if self.data:
                for ax,k in zip(self.fig.subplots(1,3),(1,2,3)):
                    ax.plot(*np.array(self.data).T[[0,k]],".-")
                    ax.set(xlabel="偏置电压 (V)",ylabel=self.head[k])
            return
        r2=float(st.settings.get("r2_gohm",0)) or np.inf
        mode=w.pref_combo.currentData()
        zero=w.init_zero_chk.isChecked()
        drift=w.strain_combo.currentData()
        v=w.val_ws
        label=f"R₂ {fmt(r2) if np.isfinite(r2) else '∞'} GΩ  ·  "
        if self.kind=="联合":
            ds=st.joint_pzm_datasets()
            if not ds: raise ValueError("请在项目树勾选参与联合回归的记录")
            if any(d.is_spliced_p1 or st.get_recipe(d.uid).excluded_indices or d.n<=8 or not np.isfinite(d.u_m).all() for d in ds):
                raise ValueError("联合回归需要完整的独立回线。请检查拼接、缺失、排除点及记录长度。")
            records=[record(d) for d in ds]
            if len({(d.sample_id,st.tags.get(d.uid,"")) for d in ds})>1:
                label+="跨样品或跨轮次，核查共享参数假设 · "
            j=C.joint_q(records,r2,mode,self.p0.value(),zero)
            if j is None: raise ValueError("无法联合拟合")
            self.head=["记录","单圈 Q","联合残差 nm","共享 a","共享 b","约束 Q","约束 RMS nm","条件数","样品","轮次"]
            self.data=[[d.name,j.loop_q[i],j.loop_rms[i],j.lin,j.q,j.q_con,j.rms_con_nm,j.cond,d.sample_id,st.tags.get(d.uid,"")] for i,d in enumerate(ds)]
            if mode!="low_abs":label+="当前基准下约束项不代表 PM 初态约束 · "
            self.note.setText(label+f"{w.pref_combo.currentText()}  起点归零 {'是' if zero else '否'}  ·  每圈独立截距和漂移，共享 b={j.q:.6g}，约束 Q={j.q_con:.6g}，95% 置信区间 {j.ci_q_con}  "+" ".join(C.check_joint_warnings(records)))
            self.fig.subplots().bar(range(1,len(ds)+1),j.loop_rms)
            self.fig.axes[0].set(xlabel="勾选记录序号",ylabel="RMS (nm)")
            return
        ds=st.pzm.get(w._active_pzm_uid)
        if ds is None: raise ValueError("请先选择 PZM 记录")
        if ds.is_spliced_p1: raise ValueError("拼接 P1 未开放此分析，请选择独立通道")
        rec=record(ds)
        e=rec.v/rec.thickness_um
        label=ds.name+f"  状态 {ds.status} · 完整时序（含标记点） · "+label
        centered=self.center.isChecked()
        cut=self.cut.value()/100
        if self.kind=="敏感性":
            self.head=["R₂ GΩ","Pr μC/cm²","Ec+","Ec−","偏移 MV/m","∮E dD kJ/m³","首尾差比","Q 全圈","提示"]
            self.data=list(sensitivity(rec,C.Options(mode=mode,init_zero=zero,p0=v.p0_spin.value(),drift=drift)))
            self.note.setText(label+w.pref_combo.currentText()+"  ·  虚线为未扣除参考")
            for ax,k in zip(self.fig.subplots(1,3),(1,4,5)):
                ax.semilogx([r[0] for r in self.data[1:]],[r[k] for r in self.data[1:]],"o-")
                ax.axhline(self.data[0][k],ls="--",color="gray")
                ax.set(xlabel="R₂ (GΩ)",ylabel=self.head[k])
                if self.zoom_valid.isChecked():
                    good=[r[k] for r in self.data if np.all(np.isfinite(r[1:6])) and r[1]>=0 and r[2]>0 and r[3]<0 and r[5]>=0]
                    if len(good)>=2:
                        pad=max(np.ptp(good)*.1,abs(np.mean(good))*.005,1e-6)
                        ax.set_ylim(min(good)-pad,max(good)+pad)
                    else:self.note.setText(label+"有效档位不足，显示全范围")
        elif self.kind=="扫描":
            rows=[]
            for center in (False,True):
                for row in C.scan_liu_windows(rec,r2,center,drift,cuts=np.arange(50,91)/100):
                    rows.append(dict(center=center,**row))
            self.head=list(rows[0])
            self.data=[list(r.values()) for r in rows]
            self.note.setText(label+w.strain_combo.currentText()+" · 各极性峰值平方的 50%–90% 逐档扫描，实心点通过")
            for ax,pol in zip(self.fig.subplots(1,2),("pos","neg")):
                for c in (False,True):
                    sub=[r for r in rows if r["center"]==c and r["polarity"]==pol]
                    x,y=np.array([(r["cut_pct"],r["q_mean"]) for r in sub]).T
                    mask=[r["ok"] for r in sub]
                    line=ax.plot(x,y,label="居中" if c else "原始")[0]
                    ax.scatter(x[mask],y[mask],s=12,color=line.get_color())
                ax.set(title="正侧" if pol=="pos" else "负侧",xlabel="D² 下限 %",ylabel="Q (m⁴/C²)")
        elif self.kind=="峰值":
            fit=C.fit_liu(rec,r2,cut,centered,drift)
            a,b,c=self.fig.subplots(1,3)
            if rec.has_current:a.plot(e,rec.i*1000,color="silver")
            b.plot(e,fit.d_uC)
            c.plot(fit.d_uC**2,100*fit.s_hf,color="silver")
            self.head=["侧","I峰 mA","峰场 MV/m","Ec MV/m","Q","入/离峰差 nm","几何判定","峰落窗"]
            for sg,k,ec,overlap,s in peaks(rec,fit):
                for tag in ("idx_in","idx_out"):
                    ix=s.get(tag,[])
                    if rec.has_current:a.plot(e[ix],rec.i[ix]*1000)
                    c.plot(fit.d_uC[ix]**2,100*fit.s_hf[ix])
                if k is not None:a.scatter(e[k],rec.i[k]*1000)
                if np.isfinite(ec):b.scatter(ec,0)
                self.data.append([sg,rec.i[k]*1000 if k is not None else np.nan,e[k] if k is not None else np.nan,ec,s.get("q_mean"),s.get("gap_nm"),s.get("status"),overlap if k is not None else "缺电流"])
            shift=np.mean([r[3] for r in self.data])
            self.note.setText(label+f"表观中心偏移 {shift:.5g} MV/m，补偿场取反号。总电流峰仅用于重叠检查。")
            for ax,y in zip((a,b,c),("I (mA)","D (μC/cm²)","S (%)")): ax.set(xlabel="D²" if ax is c else "E (MV/m)",ylabel=y)
        else:
            pol=["pos","neg"][self.side.currentIndex()]
            self.bundle=C.evaluate_validation(rec,r2,drift,cut,pol,False,v.p0_spin.value(),v.eps_spin.value(),v.cvm_spin.value(),v.pzm_spin.value(),v.notes_edit.text(),excluded_indices=st.get_recipe(ds.uid).excluded_indices)
            self.head=["模型","判定","Q","电致伸缩 pm/V","耦合 pm/V","总 d33","CVM误差 %","PZM误差 %","拟合细节"]
            self.data=[[r.model,r.grade_label,r.q33,r.d_es,r.d_c,r.d_pred,r.cvm_pct,r.pzm_pct,r.fit_info] for r in self.bundle.rows]
            fit=self.bundle.liu_cen if centered else self.bundle.liu_raw
            self.note.setText(label+w.strain_combo.currentText()+" · 全圈拟合应用手动剔除，Liu 保留完整时序。使用联合验证页输入。居中开关仅影响分支图。")
            sides = (("正侧", "D > 0", 1, fit.pos, "#A53B18"),
                     ("负侧", "D < 0", -1, fit.neg, "#174AAA"))
            details = []
            for ax,(name,sign,direction,branch,color) in zip(self.fig.subplots(1,2),sides):
                x = fit.d_uC**2
                y = fit.s_hf*100
                ax.plot(x,y,color="#dee2e7",lw=1.0,zorder=1)
                ax.plot(x,np.where(direction*fit.d_uC>0,y,np.nan),color=color,
                        lw=1.5,alpha=.48,zorder=2)
                if "g" in branch:
                    for key,text,ink,style in (("ys_in","入峰","#006C8E","-"),
                                               ("ys_out","离峰","#D57900","--"),
                                               ("y_mean","两支平均","#303541","-.")):
                        ax.plot(branch["g"]*1e4,branch[key]*100,label=text,
                                color=ink,ls=style,lw=1.8,zorder=3)
                value = fmt(branch["q_mean"]) if np.isfinite(branch.get("q_mean",np.nan)) else "—"
                verdict = "通过" if branch.get("ok") else "未通过"
                ax.set_title(f"{name}（{sign}）  ·  Q = {value}  ·  {verdict}",
                             fontsize=10,fontweight="bold",color=color,pad=7)
                ax.set(xlabel="D² (μC²/cm⁴)",ylabel="S (%)")
                details.append(name+"："+branch.get("status","未计算"))
            self.note.setText(self.note.text()+"\n"+"    |    ".join(details))


    def excel(self):
        self.compute()
        if not self.bundle:return
        p,_=W.QFileDialog.getSaveFileName(self,"四行模型对照","Models.xlsx","Excel (*.xlsx)")
        if p:
            try:C.write_validation_xlsx(p,self.bundle)
            except Exception as exc:self.note.setText(str(exc))

    def export(self):
        self.compute()
        if not self.data:return
        p,_=W.QFileDialog.getSaveFileName(self,"导出",self.kind+".csv","CSV (*.csv)")
        if p:
            try:
                with open(p,"w",encoding="utf-8-sig",newline="") as f:
                    writer=csv.writer(f)
                    writer.writerow(self.head+["说明"])
                    for row in self.data:writer.writerow(row+[self.note.text()])
                log(self.win.store,"导出",panel=self.kind,context=self.note.text())
            except OSError as exc:self.note.setText(str(exc))

