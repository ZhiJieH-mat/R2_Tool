"""PZM hysteresis & strain diagnostic workspace with reusable-artist R2 slider."""

from __future__ import annotations

from typing import Optional

import numpy as np
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QSlider, QDoubleSpinBox, QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.diagnostics import diagnose_pzm_si
from core.pipelines.preprocess import PreprocessedPZMSI, run_pzm_pipeline_si
from io_layer import unit_converter as U
from state.project_store import ProjectStore
from ui.plot_widgets.diagnostic_plot import InteractiveDiagnosticPlot
from ui.theme import make_card, style_axes, traffic_light_badge


class PZMWorkspace(QWidget):
    """PZM 电滞与应变诊断 workspace."""

    r2_changed = Signal(float)  # emits r2_gohm (0.0 = ∞)
    r2_committed = Signal(float)
    recipe_updated = Signal()

    def __init__(self, store: ProjectStore, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.store = store
        self._current_ds: Optional[U.PZMDatasetSI] = None
        self._last_proc: Optional[PreprocessedPZMSI] = None
        self._artists = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(6)

        ctrl_card, ctrl_lay = make_card("PZM 诊断与 R₂ 情景扫描")
        self.diag_lbl = QLabel("请从左侧选择一条 PZM 记录")
        self.diag_lbl.setWordWrap(True)
        ctrl_lay.addWidget(self.diag_lbl)

        slider_row = QHBoxLayout()
        slider_row.addWidget(QLabel("R₂ 情景滑块:"))
        self.r2_slider = QSlider(Qt.Orientation.Horizontal)
        self.r2_slider.setRange(0, 200)  # 0 = ∞, 1..200 -> 0.1..20.0 GΩ
        self.r2_slider.setValue(0)
        self.r2_slider.valueChanged.connect(self._on_slider_moved)
        self._background = None
        self.r2_slider.sliderReleased.connect(self._on_slider_released)
        slider_row.addWidget(self.r2_slider, 1)

        self.r2_input = QDoubleSpinBox()
        self.r2_input.setDecimals(6)
        self.r2_input.setRange(0, 1e9)
        self.r2_input.setSuffix(" GΩ")
        self.r2_input.setSpecialValueText("∞（不扣除）")
        self.r2_input.setSingleStep(0.1)
        self.r2_input.setKeyboardTracking(False)
        self.r2_input.setToolTip("输入电阻后按回车。0 表示不扣除。滑块范围 0.1–20 GΩ，手动值不按档位取整。")
        self.r2_input.valueChanged.connect(self._manual_r2)
        slider_row.addWidget(self.r2_input)
        self.r2_reset = QPushButton("不扣除")
        self.r2_reset.clicked.connect(lambda: self.r2_input.setValue(0))
        slider_row.addWidget(self.r2_reset)
        self.sync_r2_from_settings()
        ctrl_lay.addLayout(slider_row)
        root.addWidget(ctrl_card)

        self.plot = InteractiveDiagnosticPlot(figsize=(8.5, 5.5))
        self.plot.point_toggled.connect(self._on_point_toggled)
        root.addWidget(self.plot, 1)

    def set_r2_locked(self, locked: bool, reason: str = "") -> None:
        self.r2_slider.setEnabled(not locked)
        self.r2_input.setEnabled(not locked)
        self.r2_reset.setEnabled(not locked)
        if locked and reason:
            self.r2_slider.setToolTip(reason)
        else:
            self.r2_slider.setToolTip("拖动时固定坐标预览，松手后重算坐标并保存")

    def sync_r2_from_settings(self) -> None:
        r2_gohm = float(self.store.settings.get("r2_gohm", 0.0))
        self.r2_slider.blockSignals(True)
        self.r2_slider.setValue(0 if r2_gohm <= 0 else max(1,min(200,round(r2_gohm*10))))
        self.r2_slider.blockSignals(False)
        self.r2_input.blockSignals(True)
        self.r2_input.setValue(r2_gohm)
        self.r2_input.blockSignals(False)

    def _manual_r2(self, value):
        self.store.settings["r2_gohm"] = value
        self.sync_r2_from_settings()
        self._commit_r2(value)

    def _slider_to_gohm(self, val: int) -> float:
        return 0.0 if val <= 0 else val / 10.0

    def _on_slider_moved(self, val: int) -> None:
        r2_gohm = self._slider_to_gohm(val)
        self.r2_input.blockSignals(True)
        self.r2_input.setValue(r2_gohm)
        self.r2_input.blockSignals(False)
        self.store.settings["r2_gohm"] = r2_gohm
        self.r2_changed.emit(r2_gohm)
        if self._current_ds is not None:
            if self.r2_slider.isSliderDown():
                self._fast_update_artists(self._current_ds)
        if not self.r2_slider.isSliderDown():
            self._on_slider_released()

    def _on_slider_released(self) -> None:
        self._commit_r2(float(self.store.settings.get("r2_gohm",0)))

    def _commit_r2(self,r2_gohm):
        self.store.settings["r2_gohm"] = r2_gohm
        if self._current_ds is not None:
            self.render_dataset(self._current_ds)
        self.store.save_settings()
        self.r2_committed.emit(r2_gohm)

    def _on_point_toggled(self, idx: int) -> None:
        if self._current_ds is None:
            return
        self.store.toggle_excluded_index(self._current_ds.uid, idx, save=True)
        self.render_dataset(self._current_ds)
        self.recipe_updated.emit()

    def _run_pipeline(self, ds: U.PZMDatasetSI, baseline=False) -> PreprocessedPZMSI:
        s = self.store.settings
        rec = self.store.get_recipe(ds.uid)
        r2_gohm = float(s.get("r2_gohm", 0.0))
        r2_ohm = float("inf") if baseline or r2_gohm <= 0 else float(U.gohm_to_ohm(r2_gohm))
        return run_pzm_pipeline_si(
            ds,
            r2_ohm=r2_ohm,
            mode=str(s.get("p_ref_mode", "low_abs")),
            p0_cm2=float(U.uC_cm2_to_C_m2(float(s.get("p0_uC_cm2", 5.6)))),
            init_zero=bool(s.get("init_zero", True)),
            drift_mode=str(s.get("strain_mode", "unified")),
            phase_shift_pts=int(s.get("phase_shift_pts", 0)),
            excluded_indices=rec.excluded_indices,
        )

    def render_dataset(self, ds: Optional[U.PZMDatasetSI]) -> None:
        self._current_ds = ds
        self._background = None
        self._artists.clear()
        self.plot.figure.clear()
        if ds is None:
            self._last_proc = None
            self.plot.set_hover_series()
            self.set_r2_locked(False)
            self.diag_lbl.setText("请从左侧选择一条 PZM 记录")
            self.plot.canvas.draw_idle()
            return

        proc = self._run_pipeline(ds)
        self._last_proc = proc
        diag = diagnose_pzm_si(ds)
        summary_txt = "；".join(diag.badges) if diag.badges else "正常"
        badge = traffic_light_badge(diag.level, summary_txt)
        exc_count = len(self.store.get_recipe(ds.uid).excluded_indices)
        p1_note = " | <b>三圈拼接 P1 保护已启用</b>" if ds.is_spliced_p1 else ""
        self.diag_lbl.setText(
            f"{badge} &nbsp; <b>{ds.name}</b> (参与拟合 {ds.n-exc_count}/{ds.n} 点，剔除 {exc_count} 点){p1_note}"
        )
        self.set_r2_locked(ds.is_spliced_p1, "三圈拼接 P1 记录禁止 R₂ 漏电扣除")

        e_mv = U.vm_to_mvm(proc.e_vm)
        d_uc = U.C_m2_to_uC_cm2(proc.d_ref_cm2)
        u_nm = U.m_to_nm(proc.s_corr * ds.thickness_m)
        i_ma = U.A_to_mA(ds.i_a) if ds.has_current else np.zeros_like(e_mv)
        mask = proc.active_mask
        exc = ~mask

        axes = self.plot.figure.subplots(2, 2)
        ax_de, ax_ue, ax_ie, ax_ud2 = axes[0, 0], axes[0, 1], axes[1, 0], axes[1, 1]

        r=float(self.store.settings.get("r2_gohm",0))
        compare=r>0 and not ds.is_spliced_p1
        if not ds.has_current:i_ma=np.full_like(e_mv,np.nan)
        if compare:
            base=self._run_pipeline(ds,baseline=True)
            bd=base.d_ref_cm2*100
            bu=base.s_corr*ds.thickness_m*1e9
            for ax,x,y in ((ax_de,e_mv,bd),(ax_ue,e_mv,bu),(ax_ie,e_mv,i_ma),(ax_ud2,bd[mask]**2,bu[mask])):
                ax.plot(x,y,"--",lw=1.6,color="#94a3b8",label="未扣漏")
        leak=ds.v_v/(r*1e6) if compare else np.zeros_like(e_mv)
        (l_leak,)=ax_ie.plot(e_mv,leak,color="#c96a15",lw=1.1,visible=compare,label="V/R₂")
        (l_de,) = ax_de.plot(e_mv, d_uc, color="#2563eb", lw=1.4)
        (l_de_x,) = ax_de.plot(e_mv[exc], d_uc[exc], "rx", ms=6, mew=1.5, linestyle="None")
        style_axes(ax_de, "电滞回线 D-E", "E (MV/m)", "D (μC/cm²)")

        (l_ue,) = ax_ue.plot(e_mv, u_nm, color="#059669", lw=1.4)
        (l_ue_x,) = ax_ue.plot(e_mv[exc], u_nm[exc], "rx", ms=6, mew=1.5, linestyle="None")
        style_axes(ax_ue, "应变蝴蝶曲线 u-E", "E (MV/m)", "u (nm)")

        (l_ie,) = ax_ie.plot(e_mv, i_ma-leak, color="#7c3aed", lw=1.2)
        style_axes(ax_ie, "电流 I-E" if ds.has_current else "无实测电流", "E (MV/m)", "I (mA)")

        d2 = d_uc ** 2
        (l_ud2,) = ax_ud2.plot(d2[mask], u_nm[mask], "-", color="#0284c7", lw=1.2)
        (l_ud2_x,) = ax_ud2.plot(d2[exc], u_nm[exc], "rx", ms=6, mew=1.5, linestyle="None")
        style_axes(ax_ud2, "电致伸缩 u-D²", "D² ((μC/cm²)²)", "u (nm)")

        if compare:
            for line,ax in zip((l_de,l_ue,l_ie,l_ud2),(ax_de,ax_ue,ax_ie,ax_ud2)):
                line.set_label("扣漏后" if ax!=ax_ue else "同法处理位移")
                ax.legend(fontsize=7,loc="best")
        self._artists = {
            "leak":l_leak,
            "de": l_de,
            "de_x": l_de_x,
            "ue": l_ue,
            "ue_x": l_ue_x,
            "ie": l_ie,
            "ud2": l_ud2,
            "ud2_x": l_ud2_x,
            "axes": (ax_de, ax_ue, ax_ie, ax_ud2),
        }

        self.plot.figure.tight_layout()
        self.plot.set_hover_series(
            pick_axes=ax_de,
            pick_x=e_mv,
            pick_y=d_uc,
            t_ms=U.s_to_ms(ds.t_s),
            e_mv_m=e_mv,
            d_uC_cm2=d_uc,
            u_nm=u_nm,
        )
        self.plot.canvas.draw_idle()

    def _fast_update_artists(self, ds: U.PZMDatasetSI) -> None:
        """60fps reusable-artist update during R2 slider drag (no figure.clear)."""
        if not self._artists:
            self.render_dataset(ds)
            return
        proc = self._run_pipeline(ds)
        self._last_proc = proc
        e_mv = U.vm_to_mvm(proc.e_vm)
        d_uc = U.C_m2_to_uC_cm2(proc.d_ref_cm2)
        u_nm = U.m_to_nm(proc.s_corr * ds.thickness_m)
        mask = proc.active_mask
        exc = ~mask
        d2 = d_uc ** 2

        r=float(self.store.settings.get("r2_gohm",0))
        if ds.is_spliced_p1:r=0
        if (r>0)!=self._artists["leak"].get_visible():
            self.render_dataset(ds)
            return
        leak=ds.v_v/(r*1e6) if r>0 else np.zeros_like(e_mv)
        self._artists["leak"].set_ydata(leak)
        if ds.has_current:self._artists["ie"].set_ydata(ds.i_a*1e3-leak)
        self._artists["de"].set_data(e_mv, d_uc)
        self._artists["de_x"].set_data(e_mv[exc], d_uc[exc])
        self._artists["ue"].set_data(e_mv, u_nm)
        self._artists["ue_x"].set_data(e_mv[exc], u_nm[exc])
        self._artists["ud2"].set_data(d2[mask], u_nm[mask])
        self._artists["ud2_x"].set_data(d2[exc], u_nm[exc])
        canvas = self.plot.canvas
        lines = [self._artists[k] for k in ("de","de_x","ue","ue_x","ud2","ud2_x","ie","leak") if self._artists[k].get_visible()]
        if self._background is None or self._background[0] is not canvas.get_renderer():
            for line in lines:
                line.set_visible(False)
            try:
                canvas.draw()
                self._background = (canvas.get_renderer(), canvas.copy_from_bbox(self.plot.figure.bbox))
            finally:
                for line in lines:
                    line.set_visible(True)
        canvas.restore_region(self._background[1])
        for line in lines:
            line.axes.draw_artist(line)
        canvas.blit()
