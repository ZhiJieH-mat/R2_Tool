"""LM DC leakage analysis (Ohmic R_dc / Power-law SCLC / Poole-Frenkel) & raw data table workspace."""

from __future__ import annotations

from typing import Optional

import numpy as np
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,QCheckBox,QHBoxLayout,
    QLabel,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from core.models.leakage import LMAnalysisSI, analyze_lm_si
from io_layer import unit_converter as U
from state.project_store import ProjectStore
from ui.plot_widgets.diagnostic_plot import InteractiveDiagnosticPlot
from ui.theme import make_card, new_table, ro_item, style_axes


class LMDataWorkspace(QWidget):
    """LM 漏电分析与数据表 workspace (R_dc 仅作直流参考，绝不覆盖交流 R₂)."""


    def __init__(self, store: ProjectStore, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.store = store
        self._current_lm: Optional[U.LMDatasetSI] = None
        self._last_analysis: Optional[LMAnalysisSI] = None

        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(6)

        top_row = QHBoxLayout()
        self.summary_lbl = QLabel("请选择一条 LM 漏电流记录 (注: 直流 R_dc 仅作参考，绝不覆盖交流 R₂)")
        self.summary_lbl.setWordWrap(True)
        top_row.addWidget(self.summary_lbl, 1)

        self.branch=QComboBox()
        self.branch.addItems(["至峰值","峰值后"])
        self.median=QCheckBox("使用中位电流密度拟合")
        top_row.addWidget(self.branch)
        top_row.addWidget(self.median)
        self.branch.currentIndexChanged.connect(lambda:self.render_lm(self._current_lm))
        self.median.toggled.connect(lambda:self.render_lm(self._current_lm))
        root.addLayout(top_row)

        splitter = QSplitter(Qt.Orientation.Vertical)
        self.plot = InteractiveDiagnosticPlot(figsize=(8.5, 4.0), enable_span=False, enable_point_exclude=False)
        splitter.addWidget(self.plot)

        tbl_card, tbl_lay = make_card("LM 逐点数据表 (V, E, J_leak, R_dc)")
        self.data_table = new_table(["#", "V (V)", "E (MV/m)", "J_leak (μA/cm²)", "J_median (μA/cm²)", "拟合输入 J (μA/cm²)", "R (GΩ)", "状态", "参与拟合"])
        tbl_lay.addWidget(self.data_table)
        splitter.addWidget(tbl_card)

        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        root.addWidget(splitter, 1)

    def render_lm(self, ds: Optional[U.LMDatasetSI]) -> None:
        self._current_lm = ds
        self._last_analysis = None
        self.plot.figure.clear()
        self.data_table.setRowCount(0)
        if ds is None:
            self.summary_lbl.setText("请选择一条 LM 漏电流记录 (注: 直流 R_dc 仅作参考，绝不覆盖交流 R₂)")
            self.plot.canvas.draw_idle()
            return

        res = analyze_lm_si(ds,self.branch.currentIndex(),self.median.isChecked())
        self._last_analysis = res
        r_dc_g = U.ohm_to_gohm(res.r_dc_ohm) if np.isfinite(res.r_dc_ohm) else float("nan")
        self.summary_lbl.setText(
            f"<b>{ds.name}</b> | R_dc={r_dc_g:.2f} GΩ, 幂律 n={res.power_n:.3f}, "
            f"PF R²={res.pf_r2:.4f}, 有效点={res.n_used} (不覆盖交流 R₂)"
        )

        cols = res.columns
        n = len(cols["V"])
        self.data_table.setRowCount(n)
        for i in range(n):
            r_val = cols["R_GOhm"][i]
            vals = [
                str(i),
                f"{cols['V'][i]:.3f}",
                f"{cols['E_MVm'][i]:.3f}",
                f"{cols['J_uA_cm2'][i]:.5f}",
                f"{cols['median_uA_cm2'][i]:.5f}",
                f"{cols['median_uA_cm2' if self.median.isChecked() else 'J_uA_cm2'][i]:.5f}",
                f"{r_val:.2f}" if np.isfinite(r_val) else "-",
                str(int(cols["status"][i])),
                "是" if cols["fit_used"][i] else "否",
            ]
            for c, val in enumerate(vals):
                self.data_table.setItem(i, c, ro_item(val))

        n_plots = len(res.plots)
        if n_plots > 0:
            axes = self.plot.figure.subplots(1, n_plots)
            if n_plots == 1:
                axes = [axes]
            for ax, (xlabel, ylabel, curves) in zip(axes, res.plots):
                for x, y, lbl in curves:
                    ax.plot(x, y, "o-" if lbl == "实测" else "--", ms=3.5, lw=1.3, label=lbl)
                ax.legend(fontsize=7.5)
                style_axes(ax, ylabel, xlabel, ylabel)
            self.plot.figure.tight_layout()
        self.plot.canvas.draw_idle()

