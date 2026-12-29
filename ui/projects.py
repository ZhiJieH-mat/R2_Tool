"""Workspace integration, project snapshots and provenance."""
import json
from pathlib import Path
from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt
from state import session
from r2kinetics import Kinetics,cell,YES
from ui.workspaces.research import Research

def table_snapshot(t):
    return [[[it.text(),it.checkState()==YES] if (it:=t.item(i,j)) else ["",False]
             for j in range(t.columnCount())] for i in range(t.rowCount())]

def restore_table(t,rows):
    t.blockSignals(True)
    try:
        t.setRowCount(len(rows))
        for i,row in enumerate(rows):
            for j,(txt,checked) in enumerate(row):
                if t.columnCount()==8 and j==6:
                    txt="、".join(v for v in txt.split("、") if not v.endswith("(v9下限)"))
                warn=t.columnCount()==8 and j in (0,6) and "前沿占比" in row[6][0]
                t.setItem(i,j,cell(txt, j==1 or (t.columnCount()==8 and j in (2,3,4)),checked if j==0 else None,warn=warn))
        t.resizeColumnsToContents()
    finally:t.blockSignals(False)

class Projects:
    def setup_projects(self,bar):
        self.selected_uid=None
        self._active_cvm_uid=None
        self.project_path=None
        self.kin=Kinetics()
        self.kin.current_pm=self.current_pm
        self.kin.register=self._register_pm_files
        self.kin.pm_button.setEnabled(True)
        self.kin.audit=lambda:session.log(self.store,"动力学拟合",model=self.kin.method.currentText(),
            polarity=self.kin.pol.currentText(),files=list(dict.fromkeys(self.kin.sources)),
            selected=[i+1 for i,r in enumerate(self.kin.rows) if r["selected"]],merz=self.kin.m)
        self.pages={k:Research(self,k) for k in ("峰值","敏感性","Liu","扫描","联合","CVM")}
        def group(*items):
            widget=W.QTabWidget()
            for title,child in items:widget.addTab(child,title)
            return widget
        self.pzm_tabs=group(("电滞与应变",self.pzm_ws),("电流峰与矫顽场",self.pages["峰值"]),("R₂ 敏感性扫描",self.pages["敏感性"]))
        self.es_tabs=group(("全圈与谐波",self.es_ws),("Liu 与四行模型",self.pages["Liu"]),("窗口扫描",self.pages["扫描"]),("共享参数回归",self.pages["联合"]))
        self.pm_tabs=group(("脉冲与初态",self.pm_ws),("KAI / Wang / NLS / Merz",self.kin))
        self.lm_tabs=group(("LM 导电模型",self.lm_ws),("CVM 偏置与摘要",self.pages["CVM"]))
        for v,title in [(self.pzm_tabs,"PZM 电滞与应变"),(self.es_tabs,"电致伸缩与谐波"),(self.pm_tabs,"PM 与翻转动力学"),
                        (self.lm_tabs,"LM 漏电与 CVM 介电"),(self.val_ws,"跨模块联合验证")]:
            self.tabs.addTab(v,title)
        menu=self.menuBar().addMenu("项目")
        for title,key,fn in [("打开项目（新窗口）","Ctrl+O",self.open_project),("保存项目","Ctrl+S",self.save_project),
                             ("项目另存为","Ctrl+Shift+S",lambda:self.save_project(True)),("导入数据","Ctrl+I",self._on_import_clicked),
                             ("导出标准 DAT 模板","Ctrl+T",self._on_export_templates_clicked),
                             ("处理历史","Ctrl+H",self.history_dialog)]:
            act=menu.addAction(title)
            act.setShortcut(key)
            act.triggered.connect(lambda checked=False,fn=fn:fn())
        self.tag=W.QComboBox()
        self.tag.setEditable(True)
        self.tag.setInsertPolicy(W.QComboBox.NoInsert)
        self.tag.setCompleter(None)
        self.tag_defaults=["","FM1","FM2","高场后"]
        self.tag.addItems(list(dict.fromkeys([*self.tag_defaults,
            *self.store.settings.get("round_choices",[]),*self.store.tags.values()])))
        self.tag.setToolTip("可直接输入新轮次并按回车。每条记录只对应一个轮次，用于区分实验条件与测量顺序。")
        self.tag.setMaximumWidth(210)
        self.tag.setMinimumWidth(100)
        bar.insertWidget(1,W.QLabel("当前记录轮次"))
        bar.insertWidget(2,self.tag)
        self.add_rounds=W.QPushButton("＋ 自定义轮次")
        self.add_rounds.clicked.connect(self.edit_rounds)
        bar.insertWidget(3,self.add_rounds)
        self.tag.currentTextChanged.connect(
            lambda text: None if self.tag.lineEdit().isModified() else self.set_tag(text))
        self.tag.lineEdit().editingFinished.connect(lambda:self.set_tag(self.tag.currentText()))
        self.status_lbl.setWordWrap(True)
        self._windows=[]
        if not any(getattr(self.store,key) for key in session.DATA):
            self.status_lbl.setText("请导入数据，或按 Ctrl+O 打开项目。Ctrl+S 保存项目。")
        self.tag.lineEdit().setPlaceholderText("未标注")

        from ui.publication import setup
        setup(self,menu,bar)
        self.pzm_ws.plot.rectangle_selected.connect(self.apply_rectangle)
        self.pzm_ws.r2_committed.connect(lambda r:session.log(self.store,"R₂ (GΩ), 0 表示未扣",value=r))

    def _register_pm_files(self, records):
        new = [d for d in records if d.uid not in self.store.pm]
        if not new:
            return
        for ds in new:
            self.store.add_pm(ds)
        target = next(d for d in new if d.source == new[-1].source)
        self.tree_panel.refresh(select_uid=target.uid)
        self._on_record_selected("PM",target.uid)

    def apply_rectangle(self,mode,mask):
        import numpy as np
        ds=self.pzm_ws._current_ds
        if ds is None or mask.shape != (ds.n,):
            return
        inside=set(np.flatnonzero(mask).tolist())
        old=set(self.store.get_recipe(ds.uid).excluded_indices)
        if mode=="fit":
            excluded=set(range(ds.n))-inside
            label="框选拟合"
        elif mode=="drop":
            excluded=old | inside
            label="框选剔除"
        elif mode=="restore":
            excluded=old - inside
            label="框选恢复"
        else:
            return
        if mode!="restore" and ds.n-len(excluded)<4:
            self.status_lbl.setText("拟合至少需保留 4 点，原选区未改变")
            return
        if excluded != old:
            self.store.set_excluded_indices(ds.uid,sorted(excluded),save=True)
            self.pzm_ws.render_dataset(ds)
            self._mark_dirty(self.TAB_ES)
        self.status_lbl.setText(f"{label} · 框内 {len(inside)} 点 · 参与拟合 {ds.n-len(excluded)}/{ds.n} 点")

    def export_points(self,ws):
        import csv
        if ws._last_analysis is None:return
        cols=ws._last_analysis.columns
        p,_=W.QFileDialog.getSaveFileName(self,"逐点导出","points.csv","CSV (*.csv)")
        if p:
            try:
                with open(p,"w",encoding="utf-8-sig",newline="") as f:
                    out=csv.writer(f)
                    out.writerow(cols)
                    out.writerows(zip(*cols.values()))
            except Exception as exc:W.QMessageBox.warning(self,"导出失败",str(exc))

    def current_pm(self):
        ds=self.store.pm.get(self._active_pm_uid)
        if not ds:return []
        return [p for p in self.store.pm.values() if p.source==ds.source and p.sequence=="XUNDP"]

    def edit_rounds(self):
        text,ok=W.QInputDialog.getMultiLineText(self,"自定义轮次",
            "每行输入一个轮次，重复名称自动合并。确认后将首项应用到当前记录。")
        if not ok:return
        names=list(dict.fromkeys(t.strip() for t in text.splitlines() if t.strip()))
        if names:
            self._remember_rounds(names)
            self.set_tag(names[0])

    def _remember_rounds(self,names):
        changed=False
        for name in names:
            if name and self.tag.findText(name)<0:
                self.tag.addItem(name)
                changed=True
        if changed:
            self.store.settings["round_choices"]=[self.tag.itemText(i)
                for i in range(len(self.tag_defaults),self.tag.count())]
            self.store.save_settings()

    def set_tag(self,tag):
        tag=tag.strip()
        self._remember_rounds([tag])
        self.tag.blockSignals(True)
        self.tag.setCurrentIndex(self.tag.findText(tag))
        self.tag.setEditText(tag)
        self.tag.blockSignals(False)
        if not self.selected_uid:return
        if self.store.tags.get(self.selected_uid,"")==tag:return
        self.store.tags[self.selected_uid]=tag
        if self.tabs.currentIndex()==self.TAB_VAL:self.val_ws._apply_inputs_and_redraw()
        session.log(self.store,"设定轮次",uid=self.selected_uid,tag=tag)
        self.store.save_recipes()
        self.status_lbl.setText("当前轮次 "+(tag or "未标注")+"")

    def select_scope(self,uid):
        self.selected_uid=uid
        tag=self.store.tags.get(uid,"")
        self.tag.blockSignals(True)
        self.tag.setCurrentIndex(self.tag.findText(tag))
        self.tag.setEditText(tag)
        self.tag.blockSignals(False)

    def history_dialog(self):
        dialog=W.QDialog(self)
        dialog.setWindowTitle("处理历史")
        layout=W.QVBoxLayout(dialog)
        box=W.QPlainTextEdit()
        box.setReadOnly(True)
        box.setPlainText(json.dumps(session.clean(dict(history=self.store.history)),ensure_ascii=False,indent=2))
        layout.addWidget(box)
        dialog.resize(850,600)
        dialog.exec()

    def snapshot(self):
        k=self.kin
        v=self.val_ws
        return dict(selected=self.selected_uid,active=[self._active_pzm_uid,self._active_pm_uid,self._active_lm_uid,self._active_cvm_uid],
          tabs=[x.currentIndex() for x in self.groups()],
          val=[getattr(v,x+"_spin").value() for x in ("p0","eps","cvm","pzm")],notes=v.notes_edit.text(),
          options={key:[page.cut.value(),page.side.currentIndex(),page.center.isChecked(),page.p0.value()] for key,page in self.pages.items()},
          lm=[self.lm_ws.branch.currentIndex(),self.lm_ws.median.isChecked()],
          kinetics=dict(table=table_snapshot(k.table),fields=table_snapshot(k.fields),sources=getattr(k,"sources",[]),
                        model=k.method.currentIndex(),pol=k.pol.currentIndex(),fitted=k.fitted,band=k.band.currentIndex()))

    def groups(self):return [self.tabs,self.pzm_tabs,self.es_tabs,self.pm_tabs,self.lm_tabs]

    def save_project(self,as_new=False):
        p=self.project_path
        if not p or as_new:
            p,_=W.QFileDialog.getSaveFileName(self,"保存完整项目","研究.r2proj.json","工作台项目 (*.r2proj.json)")
            if not p:return
            if not p.lower().endswith(".r2proj.json"):p+=".r2proj.json"
        try:
            self.write_project(p)
            self.status_lbl.setText("已保存 "+str(p))
        except Exception as exc:W.QMessageBox.warning(self,"保存失败",str(exc))

    def write_project(self,p):
        session.log(self.store,"保存项目",path=str(p),settings=dict(self.store.settings))
        session.save(self.store,p,self.snapshot())
        self.project_path=str(p)

    def open_project(self):
        p,_=W.QFileDialog.getOpenFileName(self,"打开项目","","工作台项目 (*.r2proj.json)")
        if not p:return
        try:
            child=type(self)(project=p)
            self._windows.append(child)
            child.show()
        except Exception as exc:W.QMessageBox.warning(self,"打开失败",str(exc))

    def restore(self,u):
        self._active_pzm_uid,self._active_pm_uid,self._active_lm_uid,self._active_cvm_uid=u["active"]
        for kind in session.DATA:
            if u["selected"] in getattr(self.store,kind):
                self.tree_panel.refresh(select_uid=u["selected"])
                self._on_record_selected(kind.upper(),u["selected"])
        values=u["val"]
        if len(values)==6:values=values[:2]+values[4:]
        for x,val in zip(("p0","eps","cvm","pzm"),values):
            getattr(self.val_ws,x+"_spin").setValue(val)
        self.val_ws.notes_edit.setText(u["notes"])
        for key,(cut,side,center,p0) in u["options"].items():
            page=self.pages[key]
            page.cut.setValue(cut)
            page.side.setCurrentIndex(side)
            page.center.setChecked(center)
            page.p0.setValue(p0)
        self.lm_ws.branch.setCurrentIndex(u["lm"][0])
        self.lm_ws.median.setChecked(u["lm"][1])
        k=self.kin
        data=u["kinetics"]
        if data["table"]:
            k.pol.setCurrentIndex(data["pol"])
            k.method.setCurrentIndex(data["model"])
            k.sources=data["sources"]
            k.pm_data=[r for r in self.store.pm.values() if r.source in k.sources and r.sequence=="XUNDP"]
            k.pol.setEnabled(len(k.pm_data)==len(k.sources))
            if k.pol.isEnabled(): k.path=k.sources[0]
            restore_table(k.table,data["table"])
            restore_table(k.fields,data["fields"])
            k.bands()
            k.band.setCurrentIndex(data["band"])
            k.note.setText("已恢复动力学数据、手动修订和选点")
            if data["fitted"]:k.run()
        self._dirty_tabs=dict.fromkeys(range(5),True)
        for widget,index in zip(self.groups(),u["tabs"]):widget.setCurrentIndex(index)
        self._refresh_tab_if_dirty(self.tabs.currentIndex())
        self.select_scope(u["selected"])
        self.val_ws._apply_inputs_and_redraw()

