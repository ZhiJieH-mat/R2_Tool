"""Interactive diagnostic matplotlib plot widget with rectangle selector, point exclusion, and hover readout."""

from __future__ import annotations

import io
from typing import Dict, Optional, Tuple

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from matplotlib.widgets import RectangleSelector
from PySide6.QtCore import Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget


class InteractiveDiagnosticPlot(QWidget):
    """Reusable matplotlib canvas with:
    - NavigationToolbar2QT
    - Toggleable RectangleSelector ("框选拟合区间") -> emits rectangle_selected(mode, mask)
    - Toggleable point-click outlier exclusion ("点选剔除") -> emits point_toggled(idx)
    - Live cross-subplot hover cursor readout ("#idx | t | E | D | u")
    """

    rectangle_selected = Signal(str, object)
    point_toggled = Signal(int)

    def __init__(
        self,
        *,
        figsize: Tuple[float, float] = (8.0, 5.2),
        enable_span: bool = True,
        enable_point_exclude: bool = True,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.figure = Figure(figsize=figsize, dpi=100)
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.toolbar = NavigationToolbar2QT(self.canvas, self)

        self._span_selector: Optional[RectangleSelector] = None
        self._hover_data: Dict[str, np.ndarray] = {}
        self._pick_axes = None
        self._pick_x: Optional[np.ndarray] = None
        self._pick_y: Optional[np.ndarray] = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(4)

        bar = QHBoxLayout()
        bar.setSpacing(6)
        bar.addWidget(self.toolbar, 1)

        self._tools = {}
        self._rect_enabled = enable_span
        tools = QHBoxLayout()
        tools.setSpacing(5)
        for mode,text,tip in (
            ("fit","框选拟合","仅保留 D-E 矩形内的点参与全圈回归，替换原选区"),
            ("drop","框选剔除","新增剔除 D-E 矩形内的点，保留原有剔除"),
            ("restore","框选恢复","仅恢复 D-E 矩形内已剔除的点"),
            ("point","点选剔除","单击 D-E 曲线上的点剔除，再点恢复"),
        ):
            btn = QPushButton(text)
            btn.setToolTip(tip)
            btn.setCheckable(True)
            btn.setVisible(enable_point_exclude if mode=="point" else enable_span)
            btn.toggled.connect(lambda checked,key=mode:self._activate(key,checked))
            self._tools[mode] = btn
            tools.addWidget(btn)
        self.span_btn = self._tools["fit"]
        self.exclude_btn = self._tools["point"]
        tools.addStretch()
        root.addLayout(bar)

        if enable_span or enable_point_exclude:
            root.addLayout(tools)
        root.addWidget(self.canvas, 1)

        self.hover_lbl = QLabel("悬停曲线查看数据点坐标")
        self.hover_lbl.setStyleSheet("color:#475569;font-size:8.5pt;padding:2px 4px;")
        root.addWidget(self.hover_lbl)

        self.canvas.mpl_connect("motion_notify_event", self._on_mouse_move)
        self.canvas.mpl_connect("button_press_event", self._on_mouse_click)

    def set_hover_series(
        self,
        *,
        pick_axes=None,
        pick_x: Optional[np.ndarray] = None,
        pick_y: Optional[np.ndarray] = None,
        t_ms: Optional[np.ndarray] = None,
        e_mv_m: Optional[np.ndarray] = None,
        d_uC_cm2: Optional[np.ndarray] = None,
        u_nm: Optional[np.ndarray] = None,
    ) -> None:
        """Register data arrays for cross-subplot hover readout and point-click exclusion."""
        self._pick_axes = pick_axes
        self._pick_x = None if pick_x is None else np.asarray(pick_x, dtype=float)
        self._pick_y = None if pick_y is None else np.asarray(pick_y, dtype=float)
        self._hover_data = {}
        if t_ms is not None:
            self._hover_data["t_ms"] = np.asarray(t_ms, dtype=float)
        if e_mv_m is not None:
            self._hover_data["e_mv_m"] = np.asarray(e_mv_m, dtype=float)
        if d_uC_cm2 is not None:
            self._hover_data["d_uC_cm2"] = np.asarray(d_uC_cm2, dtype=float)
        if u_nm is not None:
            self._hover_data["u_nm"] = np.asarray(u_nm, dtype=float)

        if self._span_selector is not None:
            self._span_selector.set_active(False)
            self._span_selector.disconnect_events()
            self._span_selector = None
        if pick_axes is not None and self._rect_enabled:
            self._span_selector = RectangleSelector(
                pick_axes, self._on_rectangle, button=[1], useblit=True,
                minspanx=3, minspany=3, spancoords="pixels",
                props={"alpha":0.22, "facecolor":"#2563eb","edgecolor":"#174499"},
            )
            self._sync_selector()

    def _sync_selector(self):
        if self._span_selector is not None:
            self._span_selector.set_active(any(self._tools[k].isChecked() for k in ("fit","drop","restore")))

    def _activate(self, mode, checked):
        if checked:
            for name,btn in self._tools.items():
                if name != mode:
                    btn.setChecked(False)
            if self.toolbar.mode:
                if "pan" in str(self.toolbar.mode).lower():
                    self.toolbar.pan()
                else:
                    self.toolbar.zoom()
            self.hover_lbl.setText(self._tools[mode].toolTip())
        self._sync_selector()

    def _on_rectangle(self, start, end):
        mode = next((k for k in ("fit","drop","restore") if self._tools[k].isChecked()),None)
        if not mode or self._pick_x is None or self._pick_y is None:
            return
        x0,x1 = sorted((start.xdata,end.xdata))
        y0,y1 = sorted((start.ydata,end.ydata))
        mask = ((self._pick_x>=x0) & (self._pick_x<=x1) &
                (self._pick_y>=y0) & (self._pick_y<=y1))
        self.rectangle_selected.emit(mode,mask)

    def _nearest_index(self, event) -> Optional[int]:
        if self._pick_x is None or self._pick_y is None or len(self._pick_x) == 0:
            return None
        if event.xdata is None or event.ydata is None:
            return None
        dx = self._pick_x - float(event.xdata)
        dy = self._pick_y - float(event.ydata)
        xspan = max(float(np.ptp(self._pick_x)), 1e-12)
        yspan = max(float(np.ptp(self._pick_y)), 1e-12)
        dist2 = (dx / xspan) ** 2 + (dy / yspan) ** 2
        idx = int(np.argmin(dist2))
        if dist2[idx] > 0.04:  # within ~20% normalized radius
            return None
        return idx

    def _on_mouse_move(self, event) -> None:
        if event.inaxes is None or event.xdata is None or event.ydata is None:
            return
        if event.inaxes == self._pick_axes:
            idx = self._nearest_index(event)
            if idx is not None:
                parts = [f"#{idx}"]
                if "t_ms" in self._hover_data and idx < len(self._hover_data["t_ms"]):
                    parts.append(f"t={self._hover_data['t_ms'][idx]:.3f} ms")
                if "e_mv_m" in self._hover_data and idx < len(self._hover_data["e_mv_m"]):
                    parts.append(f"E={self._hover_data['e_mv_m'][idx]:.2f} MV/m")
                if "d_uC_cm2" in self._hover_data and idx < len(self._hover_data["d_uC_cm2"]):
                    parts.append(f"D={self._hover_data['d_uC_cm2'][idx]:.3f} μC/cm²")
                if "u_nm" in self._hover_data and idx < len(self._hover_data["u_nm"]):
                    parts.append(f"u={self._hover_data['u_nm'][idx]:.3f} nm")
                self.hover_lbl.setText(" | ".join(parts))
                return
        self.hover_lbl.setText(f"x={event.xdata:.4g} | y={event.ydata:.4g}")

    def _on_mouse_click(self, event) -> None:
        if self.toolbar.mode or not self.exclude_btn.isChecked():
            return
        if event.inaxes != self._pick_axes or event.button != 1:
            return
        idx = self._nearest_index(event)
        if idx is not None:
            self.point_toggled.emit(idx)
