"""PM pulse polarization (-YDPU-- / XUNDP) & switching kinetics (KAI / NLS / Merz) workspace."""

from __future__ import annotations

from typing import List, Optional

import numpy as np
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from core.models.kinetics import PMAnalysisSI, analyze_pm_si
from io_layer import unit_converter as U
from state.project_store import ProjectStore
from ui.plot_widgets.diagnostic_plot import InteractiveDiagnosticPlot
from ui.theme import make_card, new_table, ro_item, style_axes, traffic_light_badge


class PMKineticsWorkspace(QWidget):
    """PM / 脉冲翻转动力学 workspace (vertical QSplitter, -YDPU-- P0 readout + KAI/NLS/Merz)."""


    def __init__(self, store: ProjectStore, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.store = store
        self._current_pm: Optional[U.PMDatasetSI] = None
        self._last_analysis: Optional[PMAnalysisSI] = None

        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(6)

        top_row = QHBoxLayout()
        self.summary_lbl = QLabel("请选择一条 PM 记录查看 -YDPU-- / XUNDP 脉冲分析与 P₀ 读数")
        self.summary_lbl.setWordWrap(True)
        top_row.addWidget(self.summary_lbl, 1)

        root.addLayout(top_row)

        splitter = QSplitter(Qt.Orientation.Vertical)

        self.plot = InteractiveDiagnosticPlot(figsize=(8.5, 4.2), enable_span=False, enable_point_exclude=False)
        splitter.addWidget(self.plot)

        tbl_card, tbl_lay = make_card("PM 脉冲关键指标")
        self.metrics_table = new_table(["指标", "数值", "单位", "说明 / SOP 状态"])
        tbl_lay.addWidget(self.metrics_table)
        splitter.addWidget(tbl_card)

        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        root.addWidget(splitter, 1)

    def render_pm(self, ds: Optional[U.PMDatasetSI]) -> None:
        self._current_pm = ds
        self._last_analysis = None
        self.plot.figure.clear()
        self.metrics_table.setRowCount(0)
        if ds is None:
            self.summary_lbl.setText("请选择一条 PM 记录查看 -YDPU-- / XUNDP 脉冲分析与 P₀ 读数")
            self.plot.canvas.draw_idle()
            return

        res = analyze_pm_si(ds)
        self._last_analysis = res
        self.summary_lbl.setText(f"<b>{ds.name}</b> ({res.sequence}) | {res.summary_text}")

        rows = []
        if res.p0_cm2 is not None:
            rows.append(("P₀ (退极化后剩极化)", f"{U.C_m2_to_uC_cm2(res.p0_cm2):.5f}", "μC/cm²", "-YDPU-- 读数"))
        if res.pr_cm2 is not None:
            rows.append(("Pr (剩极化)", f"{U.C_m2_to_uC_cm2(res.pr_cm2):.5f}", "μC/cm²", "(P−U)/2"))
        if res.eta_pct is not None:
            rows.append(("保留率 η_P", f"{res.eta_pct:.2f}", "%", "P₀ / Pr"))
        if res.dp1_cm2 is not None:
            rows.append(("D − Y", f"{U.C_m2_to_uC_cm2(res.dp1_cm2):.5f}", "μC/cm²", "第一脉冲对"))
        if res.dp2_cm2 is not None:
            rows.append(("P − U", f"{U.C_m2_to_uC_cm2(res.dp2_cm2):.5f}", "μC/cm²", "第二脉冲对"))

        min_dur_s = min((float(np.ptp(pw.t_s)) for pw in ds.pulses.values() if len(pw.t_s) > 1), default=float("nan"))
        if np.isfinite(min_dur_s):
            rows.append(("最短脉宽", f"{U.s_to_us(min_dur_s):.2f}", "μs", "按采样时间跨度计算"))

        self.metrics_table.setRowCount(len(rows))
        for r, vals in enumerate(rows):
            for c, val in enumerate(vals):
                self.metrics_table.setItem(r, c, ro_item(val))

        n_plots = len(res.plots)
        if n_plots > 0:
            axes = self.plot.figure.subplots(1, n_plots)
            if n_plots == 1:
                axes = [axes]
            for ax, (xlabel, ylabel, curves) in zip(axes, res.plots):
                for x, y, lbl in curves:
                    ax.plot(x,y,lw=1.5 if lbl in ("U","D") else 1.3,ls="--" if lbl in ("U","D") else "-",label=lbl)
                ax.legend(fontsize=7.5)
                style_axes(ax, ylabel, xlabel, ylabel)
            self.plot.figure.tight_layout()
        self.plot.canvas.draw_idle()

