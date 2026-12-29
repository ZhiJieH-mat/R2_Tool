
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from io_layer import unit_converter as U
from io_layer.exporters import export_recipe_json, write_xlsx
from state.project_store import ProjectStore
from ui.plot_widgets.diagnostic_plot import InteractiveDiagnosticPlot
from ui.theme import make_card, new_table, ro_item, style_axes


class ValidationWorkspace(QWidget):
    """跨模块联合验证 workspace: d33 = 2 * Q33 * eps0 * eps_r * P0 + d_c vs CVM / PZM."""

    def __init__(
        self,
        store: ProjectStore,
        export_dir: Optional[Path] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.store = store
        self.export_dir = export_dir
        self.plot_redraw_count = 0

        self._debounce_timer = QTimer(self)
        self._debounce_timer.setSingleShot(True)
        self._debounce_timer.setInterval(180)
        self._debounce_timer.timeout.connect(self._apply_inputs_and_redraw)

        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(6)

        in_card, in_lay = make_card("跨模块联合验证参数 (实测 d₃₃ 仅用于对照，不进入拟合)")
        grid = QGridLayout()
        grid.setSpacing(6)

        self.p0_spin = self._mk_spin(-50.0, 50.0, 6, float(store.settings.get("p0_uC_cm2", 5.6)), " μC/cm²")
        self.eps_spin = self._mk_spin(0.1, 10000.0, 3, float(store.settings.get("eps_r", 16.0)), "")
        self.cvm_spin = self._mk_spin(-1000.0, 1000.0, 2, float(store.settings.get("cvm_d33_pm_v", -37.5)), " pm/V")
        self.pzm_spin = self._mk_spin(-1000.0, 1000.0, 2, float(store.settings.get("pzm_d33_pm_v", -38.08)), " pm/V")
        self.notes_edit = QLineEdit()
        self.notes_edit.setPlaceholderText("实验条件与分析备注")

        labels = [
            ("P₀（手填）", self.p0_spin, 0, 0),
            ("εᵣ（手填）", self.eps_spin, 0, 2),
            ("实测 CVM d₃₃", self.cvm_spin, 1, 0),
            ("实测 PZM d₃₃", self.pzm_spin, 1, 2),
        ]
        for text, widget, r, c in labels:
            grid.addWidget(QLabel(text),r,c)
            grid.addWidget(widget,r,c+1)
        grid.addWidget(QLabel("实验条件与分析备注"), 2, 0)
        grid.addWidget(self.notes_edit, 2, 1, 1, 3)
        in_lay.addLayout(grid)

        btn_row = QHBoxLayout()
        self.origins=QLabel()
        self.origins.setWordWrap(True)
        btn_row.addWidget(self.origins,1)
        self.export_xlsx_btn = QPushButton("导出完整分析报告 (.xlsx)")
        self.export_xlsx_btn.clicked.connect(self._export_excel_dialog)
        btn_row.addWidget(self.export_xlsx_btn)

        in_lay.addLayout(btn_row)
        root.addWidget(in_card)

        self.head=["项目","Q₃₃ (m⁴/C²)","d_ES (pm/V)","d_c (pm/V)","d₃₃ (pm/V)","与 CVM 偏差 (%)","与 PZM 偏差 (%)","判定"]
        self.summary_table = new_table(self.head)
        self.summary_table.setMinimumHeight(175)
        self.summary_table.setMaximumHeight(225)
        self.summary_table.verticalHeader().setDefaultSectionSize(26)
        root.addWidget(self.summary_table)

        self.plot = InteractiveDiagnosticPlot(figsize=(8.0, 3.6), enable_span=False, enable_point_exclude=False)
        root.addWidget(self.plot, 1)

        self._apply_inputs_and_redraw()

    def _mk_spin(self, lo: float, hi: float, dec: int, val: float, suffix: str) -> QDoubleSpinBox:
        sp = QDoubleSpinBox()
        sp.setRange(lo, hi)
        sp.setDecimals(dec)
        sp.setValue(val)
        if suffix:
            sp.setSuffix(suffix)
        sp.valueChanged.connect(self._schedule_redraw)
        return sp

    def _schedule_redraw(self) -> None:
        self._debounce_timer.start()

    def flush_inputs(self) -> None:
        if self._debounce_timer.isActive():
            self._debounce_timer.stop()
            self._apply_inputs_and_redraw()

    def validation_bundle(self):
        self._apply_inputs_and_redraw()
        result=dict(sample_id=self.sample_id,source=self.origins.text(),
                    p0_uC_cm2=self.p0_spin.value(),eps_r=self.eps_spin.value(),
                    cvm_d33_pm_v=self.cvm_spin.value(),pzm_d33_pm_v=self.pzm_spin.value(),
                    notes=self.notes_edit.text())
        for key,row in zip(("Liu_raw","Liu_center","Kat_pure","Kat_coupled"),self.rows):
            for name,val in zip(("Q_m4_c2","d_ES_pm_v","dc_pm_v","d33_pm_v","CVM_pct","PZM_pct","grade"),row[1:]):
                result[key+"_"+name]=val
        return result

    def _apply_inputs_and_redraw(self):
        import math
        from core.models.research import record,C
        self._debounce_timer.stop()
        w=self.window()
        synced = dict(
            p0_uC_cm2=self.p0_spin.value(),
            eps_r=self.eps_spin.value(),
            cvm_d33_pm_v=self.cvm_spin.value(),
            pzm_d33_pm_v=self.pzm_spin.value(),
        )
        if any(self.store.settings.get(k) != val for k, val in synced.items()):
            self.store.settings.update(synced)
            if hasattr(w, "_mark_dirty"):
                w._mark_dirty(w.TAB_PZM, w.TAB_ES)
        d=self.store.pzm.get(getattr(w,"_active_pzm_uid",None))
        self.sample_id=d.sample_id if d else ""
        self.bundle=None
        note="请选择 PZM 记录。P₀、εᵣ 和实测对照值由用户输入。"
        if d and d.is_spliced_p1:
            note=d.name+" · 拼接 P1 不参与拟合，请选择独立通道"
        elif d:
            page=w.pages["Liu"]
            pol=["pos","neg"][page.side.currentIndex()]
            r=float(self.store.settings.get("r2_gohm",0)) or math.inf
            note=f"{d.sample_id} · {d.name} · {self.store.tags.get(d.uid) or '未标注'} · R₂ {r if math.isfinite(r) else '∞'} GΩ · {w.strain_combo.currentText()} · Liu {page.side.currentText()} D² ≥ {page.cut.value():g}% · Liu 完整时序 · 全圈手动剔除 {len(self.store.get_recipe(d.uid).excluded_indices)} 点"
            try:
                self.bundle=C.evaluate_validation(record(d),r,w.strain_combo.currentData(),page.cut.value()/100,pol,False,
                    self.p0_spin.value(),self.eps_spin.value(),self.cvm_spin.value(),self.pzm_spin.value(),self.notes_edit.text(),excluded_indices=self.store.get_recipe(d.uid).excluded_indices)
            except (ValueError,ArithmeticError,RuntimeError) as exc:
                note+=" · 拟合失败 "+str(exc)
        self.origins.setText(note)
        names=["Liu · 原始 D","Liu · 峰值居中 D","Katsouras · 纯电致伸缩","Katsouras · 含耦合项"]
        self.rows=[]
        def number(x):
            return float(x) if x is not None and math.isfinite(x) else None
        for i,name in enumerate(names):
            if self.bundle:
                a=self.bundle.rows[i]
                self.rows.append([name,*map(number,(a.q33,a.d_es,a.d_c,a.d_pred,a.cvm_pct,a.pzm_pct)),a.grade_label])
            else:self.rows.append([name]+[None]*6+["无可用拟合"])
        for k,v in [("CVM",self.cvm_spin),("PZM",self.pzm_spin)]:
            self.rows.append(["实测 "+k,None,None,None,v.value(),None,None,"手填对照"])
        self.summary_table.setRowCount(len(self.rows))
        for i,row in enumerate(self.rows):
            for j,val in enumerate(row):
                text="—" if val is None else val if isinstance(val,str) else f"{val:.5f}" if j==1 else f"{val:.2f}"
                self.summary_table.setItem(i,j,ro_item(text))
        self.summary_table.resizeColumnsToContents()
        self.plot.figure.clear()
        ax=self.plot.figure.add_subplot(111)
        colors=["#3267ad","#71a8dc","#bd7624","#e9aa54","#008571","#246960"]
        labels=["Liu\n原始 D","Liu\n峰值居中 D","Katsouras\n纯电致伸缩","Katsouras\n含耦合项","实测 CVM","实测 PZM"]
        ax.axhline(0,color="#64748b",lw=.8)
        for i,row in enumerate(self.rows):
            val=row[4]
            if val is None:
                ax.text(i,0,"—",ha="center",va="center")
                continue
            bar=ax.bar(i,val,color=colors[i],width=.63)
            if i<4 and self.bundle.rows[i].grade!="pass":
                bar[0].set_hatch("///")
                bar[0].set_edgecolor("#354867")
                labels[i]+=" *"
            ax.bar_label(bar,fmt="%.2f",padding=3,fontsize=8)
        ax.set_xticks(range(6),labels)
        ax.set_xlim(-.55,5.55)
        ax.margins(y=.2)
        title="各模型 d₃₃ 预测与实测对照"
        if any(x.endswith("*") for x in labels):title+="   * 未通过判据，仅供探索"
        style_axes(ax,title,"","d₃₃ (pm/V)")
        self.plot.figure.tight_layout()
        self.plot.canvas.draw_idle()
        self.plot_redraw_count+=1

    def export_excel_report(self, path: str | Path) -> Path:
        bundle = self.validation_bundle()
        sheets = {
            "Summary": [
                ["字段", "数值"],
                ["Sample ID", bundle["sample_id"]],
                ["P0 (uC/cm2)", bundle["p0_uC_cm2"]],
                ["eps_r", bundle["eps_r"]],
                ["CVM d33 (pm/V)", bundle["cvm_d33_pm_v"]],
                ["PZM d33 (pm/V)", bundle["pzm_d33_pm_v"]],
                ["Notes", bundle["notes"]],
                ["最近载入",self.origins.text()],
            ],
            "PZM_Records": [
                ["UID", "Name", "Sample", "Thickness(um)", "Area(mm2)", "Freq(Hz)", "Channel"]
            ]
            + [
                [ds.uid, ds.name, ds.sample_id, U.m_to_um(ds.thickness_m), U.m2_to_mm2(ds.area_m2), ds.freq_hz, ds.channel]
                for ds in self.store.pzm.values()
            ],
            "联合验证":[self.head]+self.rows,
            "Recipes": [
                ["UID", "Joint", "Excluded_Count", "Notes"]
            ]
            + [
                [uid, rec.joint_selected, len(rec.excluded_indices), rec.notes]
                for uid, rec in self.store.recipes.items()
            ],
            "Settings": [[k, str(v)] for k, v in self.store.settings.items()],
        }
        sheets["Summary"]=[row for row in sheets["Summary"] if row[1] is not None]
        from ui.publication import report
        return report(self.window(),path,sheets,write_xlsx)

    def _export_excel_dialog(self) -> None:
        base = str(self.export_dir or Path.home())
        path, _ = QFileDialog.getSaveFileName(self, "导出完整分析报告 (.xlsx)", str(Path(base) / "R2_Validation.xlsx"), "Excel (*.xlsx)")
        if path:
            self.export_excel_report(path)

    def _export_recipe_dialog(self) -> None:
        base = str(self.export_dir or Path.home())
        path, _ = QFileDialog.getSaveFileName(self, "导出 JSON 配方", str(Path(base) / "R2_Recipe.json"), "JSON (*.json)")
        if path:
            export_recipe_json(
                path,
                {
                    "validation": self.validation_bundle(),
                    "settings": dict(self.store.settings),
                    "recipes": {uid: r.to_dict() for uid, r in self.store.recipes.items()},
                },
            )
