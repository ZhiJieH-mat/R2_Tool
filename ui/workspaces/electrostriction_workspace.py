"""Electrostriction Q33 fitting (Katsouras full-loop) & 400-pt harmonics workspace."""

from __future__ import annotations

from typing import Dict, List, Optional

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

from core.models.electrostriction import (
    compute_harmonics_si,
    fit_katsouras_si,
    predict_d33_si,
)
from io_layer import unit_converter as U
from state.project_store import ProjectStore
from ui.plot_widgets.diagnostic_plot import InteractiveDiagnosticPlot
from ui.theme import make_card, new_table, ro_item, style_axes


class ElectrostrictionWorkspace(QWidget):
    """电致伸缩 Q₃₃ 拟合与谐波分析 workspace."""


    def __init__(self, store: ProjectStore, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.store = store
        self._current_ds: Optional[U.PZMDatasetSI] = None
        self._last_kat: Optional[Dict] = None

        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(6)

        top_row = QHBoxLayout()
        self.summary_lbl = QLabel("请选择 PZM 记录进行电致伸缩 Q₃₃ 与谐波分析")
        top_row.addWidget(self.summary_lbl, 1)

        root.addLayout(top_row)

        splitter = QSplitter(Qt.Orientation.Vertical)
        self.plot = InteractiveDiagnosticPlot(figsize=(8.5, 4.2), enable_span=False, enable_point_exclude=False)
        splitter.addWidget(self.plot)

        tables_box = QWidget()
        t_lay = QVBoxLayout(tables_box)
        t_lay.setContentsMargins(0, 0, 0, 0)
        t_lay.setSpacing(6)

        kat_card, kat_lay = make_card("Katsouras 全回线与 400点同步谐波结果")
        self.fit_table = new_table(
            ["模型 / 分支", "Q₃₃ (m⁴/C²)", "d_c (pm/V)", "d_ES(Q) (pm/V)", "d_total (pm/V)", "RMSE (nm)", "R²", "状态"]
        )
        self.fit_table.setMaximumHeight(130)
        kat_lay.addWidget(self.fit_table)
        t_lay.addWidget(kat_card)

        joint_card, joint_lay = make_card("联合多圈 RMS 对比表 (点击列头可排序)")
        self.joint_table = new_table(
            ["记录名", "Q_A (m⁴/C²)", "Q_K (m⁴/C²)", "d_c (pm/V)", "RMSE_K (nm)", "2ω u₂ (nm)", "HRMS (nm)"],
            sortable=True,
        )
        self.joint_table.setMaximumHeight(150)
        joint_lay.addWidget(self.joint_table)
        t_lay.addWidget(joint_card)

        splitter.addWidget(tables_box)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        root.addWidget(splitter, 1)

    def _run_for_ds(self, ds: U.PZMDatasetSI):
        s = self.store.settings
        rec = self.store.get_recipe(ds.uid)
        r2_gohm = float(s.get("r2_gohm", 0.0))
        from core.models.research import C,record
        fit=C.fit_katsouras(record(ds),r2=r2_gohm if r2_gohm>0 and not ds.is_spliced_p1 else np.inf,
                             drift=s.get("strain_mode","unified"),excluded_indices=rec.excluded_indices)
        kat=vars(fit).copy()
        kat.update(d_c_mv=fit.d_c*1e-12,rmse_a_m=fit.rmse_a_nm*1e-9,rmse_k_m=fit.rmse_k_nm*1e-9)
        harm = compute_harmonics_si(ds)
        return kat, harm

    def render_dataset(self, ds: Optional[U.PZMDatasetSI]) -> None:
        self._current_ds = ds
        self._last_kat = None
        self.plot.figure.clear()
        self.fit_table.setRowCount(0)
        if ds is None:
            self.summary_lbl.setText("请选择 PZM 记录进行电致伸缩 Q₃₃ 与谐波分析")
            self.plot.canvas.draw_idle()
            self._render_joint_table()
            return

        kat, harm = self._run_for_ds(ds)
        self._last_kat = kat
        p0_si = float(U.uC_cm2_to_C_m2(float(self.store.settings.get("p0_uC_cm2", 5.6))))
        eps_r = float(self.store.settings.get("eps_r", 16.0))

        if not kat.get("ok_k"):
            self.summary_lbl.setText(f"<b>{ds.name}</b> | {kat.get('note', '拟合失败')}")
            self.plot.canvas.draw_idle()
            self._render_joint_table()
            return

        q_a = float(kat["q_a"])
        q_k = float(kat["q_k"])
        dc_mv = float(kat["d_c_mv"])
        rmse_a_nm = float(U.m_to_nm(kat["rmse_a_m"]))
        rmse_k_nm = float(U.m_to_nm(kat["rmse_k_m"]))
        r2_a = float(kat["r2_a"])
        r2_k = float(kat["r2_k"])

        d_es_a = float(U.mV_to_pmV(predict_d33_si(q_a, p0_si, eps_r)))
        d_es_k = float(U.mV_to_pmV(predict_d33_si(q_k, p0_si, eps_r)))
        dc_pm = float(U.mV_to_pmV(dc_mv))
        d_tot_k = d_es_k + dc_pm

        self.summary_lbl.setText(
            f"<b>{ds.name}</b> | Q_K={q_k:.4f} m⁴/C², d_c={dc_pm:.2f} pm/V, "
            f"RMSE={rmse_k_nm:.2f} nm | 2ω u₂={U.m_to_nm(harm.u2_m) if harm else np.nan:.3f} nm, "
            f"HRMS={U.m_to_nm(harm.h_rms_m) if harm else np.nan:.3f} nm"
        )

        rows = [
            ("纯电致伸缩 Q_A", f"{q_a:.5f}", "0.00", f"{d_es_a:.2f}", f"{d_es_a:.2f}", f"{rmse_a_nm:.2f}", f"{r2_a:.5f}", "基准对照"),
            ("Katsouras (Q_K + d_c)", f"{q_k:.5f}", f"{dc_pm:.2f}", f"{d_es_k:.2f}", f"{d_tot_k:.2f}", f"{rmse_k_nm:.2f}", f"{r2_k:.5f}", "pass" if r2_k > 0.95 else "exploratory"),
        ]
        self.fit_table.setRowCount(len(rows))
        for r, vals in enumerate(rows):
            for c, val in enumerate(vals):
                self.fit_table.setItem(r, c, ro_item(val))

        e_mv = U.vm_to_mvm(ds.e_vm)
        u_nm = U.m_to_nm(kat["s_hf"]*ds.thickness_m)
        u_fit_nm = U.m_to_nm(kat["s_pred_k"] * ds.thickness_m)
        res_nm = u_fit_nm - u_nm

        ax1, ax2 = self.plot.figure.subplots(1, 2)
        ax1.plot(e_mv, u_nm, ".", color="#64748b", ms=3, label="实测 u")
        ax1.plot(e_mv, u_fit_nm, "-", color="#2563eb", lw=1.6, label="Katsouras 拟合")
        ax1.legend(fontsize=8)
        style_axes(ax1, "Katsouras 全回线应变拟合", "E (MV/m)", "u (nm)")

        ax2.plot(e_mv, res_nm, "-", color="#dc2626", lw=1.1)
        ax2.axhline(0.0, color="#94a3b8", ls="--", lw=0.8)
        style_axes(ax2, f"拟合残差 (RMSE={rmse_k_nm:.2f} nm)", "E (MV/m)", "Δu (nm)")

        self.plot.figure.tight_layout()
        self.plot.canvas.draw_idle()
        self._render_joint_table()

    def _render_joint_table(self) -> None:
        self.joint_table.setSortingEnabled(False)
        self.joint_table.setRowCount(0)
        joint_list: List[U.PZMDatasetSI] = self.store.joint_pzm_datasets()
        for ds in joint_list:
            kat, harm = self._run_for_ds(ds)
            if not kat.get("ok_k"):
                continue
            r = self.joint_table.rowCount()
            self.joint_table.insertRow(r)
            vals = [
                ds.name,
                f"{kat['q_a']:.4f}",
                f"{kat['q_k']:.4f}",
                f"{U.mV_to_pmV(kat['d_c_mv']):.2f}",
                f"{U.m_to_nm(kat['rmse_k_m']):.2f}",
                f"{U.m_to_nm(harm.u2_m) if harm else np.nan:.3f}",
                f"{U.m_to_nm(harm.h_rms_m) if harm else np.nan:.3f}",
            ]
            for c, val in enumerate(vals):
                self.joint_table.setItem(r, c, ro_item(val))
        self.joint_table.setSortingEnabled(True)

