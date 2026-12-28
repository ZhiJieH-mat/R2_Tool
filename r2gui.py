"""D100 R2 交流导电扣除分析工具（PySide6 桌面版）

外页：回线 + 假设 R2 扣除 + Pr/Ec/Q/∫EdP 对比表 + 诊断
内页：多记录管理、手动录入、处理后逐点数据、全部汇总
R2 敏感性：当前记录各指标随 R2 变化曲线
Q 拟合页：高P²四支路可逆拟合 / |E|区间离峰斜率，联合回归（P0、置信区间、条件数）
拖入 .dat / .tfz 文件即可导入。
"""
import os
import sys
import json
import shutil
import datetime
import dataclasses
import traceback
from pathlib import Path

os.environ.setdefault("QT_API", "pyside6")
import numpy as np
import matplotlib

matplotlib.use("QtAgg")
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as Canvas
from matplotlib.backends.backend_qtagg import NavigationToolbar2QT as Toolbar
from matplotlib.figure import Figure
from PySide6.QtCore import Qt, QSize, QTimer
from PySide6.QtGui import QColor, QBrush, QFont
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox,
    QCheckBox, QSlider, QTabWidget, QTableWidget, QTableWidgetItem, QPushButton,
    QHeaderView, QAbstractItemView, QFileDialog, QMessageBox, QDialog, QFormLayout,
    QLineEdit, QDoubleSpinBox, QSpinBox, QPlainTextEdit, QListWidget, QListWidgetItem,
    QFrame, QSplitter,
)

import r2core as C

matplotlib.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
matplotlib.rcParams["axes.unicode_minus"] = False
matplotlib.rcParams["figure.facecolor"] = "#ffffff"
matplotlib.rcParams["axes.facecolor"] = "#ffffff"
matplotlib.rcParams["axes.edgecolor"] = "#c8d3db"
matplotlib.rcParams["axes.linewidth"] = 0.9
matplotlib.rcParams["axes.titlecolor"] = "#1f2d3d"
matplotlib.rcParams["axes.labelcolor"] = "#334155"
matplotlib.rcParams["xtick.color"] = "#475569"
matplotlib.rcParams["ytick.color"] = "#475569"
matplotlib.rcParams["grid.color"] = "#d8e1e8"
matplotlib.rcParams["grid.alpha"] = 0.45
matplotlib.rcParams["legend.framealpha"] = 0.92
matplotlib.rcParams["legend.edgecolor"] = "#d0d7de"

APP_DIR = (Path(sys.executable).resolve().parent / "R2_Tool_files" if getattr(sys, "frozen", False) else Path(__file__).resolve().parent)
APP_DIR.mkdir(exist_ok=True)
DATA_DIR = APP_DIR / "data"
EXPORT_DIR = APP_DIR / "exports"
RAW_COL, COR_COL = "#37708b", "#d6531e"
FRACS = [0.6, 0.7, 0.8, 0.9]

APP_QSS = """
QMainWindow, QDialog {
    background-color: #f3f6f9;
    color: #1f2d3d;
}
QWidget {
    color: #1f2d3d;
}
QFrame[card="true"] {
    background-color: #ffffff;
    border: 1px solid #d8e1e8;
    border-radius: 6px;
}
QFrame[vline="true"] {
    background-color: #dce4eb;
    max-width: 1px;
    min-width: 1px;
    margin: 2px 4px;
}
QTabWidget::pane {
    border: 1px solid #d8e1e8;
    border-radius: 6px;
    background-color: #f8fafc;
    top: -1px;
}
QTabBar::tab {
    background-color: #e8eef3;
    color: #475569;
    border: 1px solid #d8e1e8;
    border-bottom: none;
    border-top-left-radius: 5px;
    border-top-right-radius: 5px;
    padding: 6px 14px;
    margin-right: 3px;
}
QTabBar::tab:hover {
    background-color: #f1f5f8;
    color: #1f2d3d;
}
QTabBar::tab:selected {
    background-color: #ffffff;
    color: #1d4658;
    font-weight: 600;
    border-top: 2px solid #2b5f75;
}
QPushButton {
    background-color: #ffffff;
    color: #1f2d3d;
    border: 1px solid #c5d1db;
    border-radius: 4px;
    padding: 4px 11px;
    min-height: 22px;
}
QPushButton:hover {
    background-color: #eef4f8;
    border-color: #2b5f75;
}
QPushButton:pressed {
    background-color: #dfe9f0;
}
QPushButton[accent="primary"] {
    background-color: #2b5f75;
    color: #ffffff;
    border: 1px solid #245063;
    font-weight: 600;
}
QPushButton[accent="primary"]:hover {
    background-color: #224d60;
}
QPushButton[accent="primary"]:pressed {
    background-color: #1b3d4d;
}
QPushButton[accent="danger"] {
    background-color: #fff6f6;
    color: #b91c1c;
    border: 1px solid #f2c6c6;
}
QPushButton[accent="danger"]:hover {
    background-color: #fde8e8;
    border-color: #dc2626;
}
QLineEdit, QComboBox, QDoubleSpinBox, QSpinBox {
    background-color: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 4px;
    padding: 2px 6px;
    min-height: 22px;
}
QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus, QSpinBox:focus {
    border-color: #2b5f75;
}
QLineEdit:disabled, QComboBox:disabled, QDoubleSpinBox:disabled, QSpinBox:disabled {
    background-color: #eef2f6;
    color: #94a3b8;
}
QTableWidget {
    background-color: #ffffff;
    alternate-background-color: #f8fafc;
    gridline-color: #e4ebf0;
    border: 1px solid #d8e1e8;
    border-radius: 5px;
    selection-background-color: #dcebf3;
    selection-color: #1f2d3d;
}
QHeaderView::section {
    background-color: #edf2f6;
    color: #334155;
    font-weight: 600;
    border: none;
    border-right: 1px solid #dce4eb;
    border-bottom: 1px solid #cfd9e2;
    padding: 4px 6px;
}
QToolBar {
    background-color: #ffffff;
    border: none;
    spacing: 2px;
    padding: 0px;
}
QToolButton {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 2px;
}
QToolButton:hover {
    background-color: #eef4f8;
    border-color: #c5d1db;
}
QToolButton:checked {
    background-color: #dcebf3;
    border-color: #2b5f75;
}
QPlainTextEdit, QListWidget {
    background-color: #fbfcfd;
    border: 1px solid #d8e1e8;
    border-radius: 5px;
}
QListWidget::item {
    padding: 2px 4px;
}
QSplitter::handle {
    background-color: #dce4eb;
    border-radius: 2px;
}
QSplitter::handle:hover {
    background-color: #2b5f75;
}
QStatusBar {
    background-color: #edf2f6;
    border-top: 1px solid #d8e1e8;
    color: #334155;
}
"""


def make_card(margins=(10, 7, 10, 7), spacing=6):
    f = QFrame()
    f.setProperty("card", True)
    lay = QVBoxLayout(f)
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    return f, lay


def make_vline():
    ln = QFrame()
    ln.setProperty("vline", True)
    return ln


def make_toolbar(canvas, parent):
    tb = Toolbar(canvas, parent)
    tb.setIconSize(QSize(18, 18))
    tb.setMaximumHeight(32)
    return tb


def style_axes(ax):
    ax.spines["top"].set_color("#e2e8f0")
    ax.spines["right"].set_color("#e2e8f0")
    ax.spines["left"].set_color("#b8c4ce")
    ax.spines["bottom"].set_color("#b8c4ce")
    ax.grid(True, color="#d8e1e8", alpha=0.45, linewidth=0.7)


@dataclasses.dataclass
class ValConfig:
    min_branch_pts: int = 8
    min_r2: float = 0.95
    max_dq: float = 0.15
    max_gap: float = 0.10
    view: str = "both"          # both / liu / kat
    liu_pol: str = "pos"        # pos / neg
    liu_centered: bool = False  # False=原始D, True=峰值居中D (Liu图示高亮)
    liu_cut: float = 0.70       # 相对下限，默认 70%
    liu_hi_cut: float = 1.00    # 相对上限，默认 100%
    liu_custom: bool = False    # False=相对比例区间; True=自定义绝对 D² 区间
    liu_plo: float = 35.0       # 自定义绝对 D² 下限 (μC/cm²)²
    liu_phi: float = 55.0       # 自定义绝对 D² 上限 (μC/cm²)²
    kat_centered: bool = False  # False=原始D(默认), True=峰值居中D
    use_ref: bool = True        # True=对照基准(R2=∞, 原始位移); False=跟随主界面R2与漂移
    p0: str = ""                # 手填 R组 P0 (μC/cm²)，不改变低场 opt.p0
    eps_r: str = ""             # 手填 CVM εr
    cvm_d33: str = ""           # 手填 CVM 实测 d33 (pm/V)
    pzm_d33: str = ""           # 手填 PZM 实测 d33 (pm/V)
    note: str = ""              # 跨轮次/状态备注


def fmt(x, digits=5):
    try:
        if x is None or not np.isfinite(x):
            return "—"
    except TypeError:
        return "—"
    return f"{x:.{digits}g}"


def new_table(headers):
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.setAlternatingRowColors(True)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    t.verticalHeader().setVisible(False)
    t.verticalHeader().setDefaultSectionSize(26)
    return t


def ro_item(text, right=True, bold=False, fg=None, bg=None):
    it = QTableWidgetItem(text)
    it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
    if right:
        it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    else:
        it.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    if bold:
        f = it.font()
        f.setBold(True)
        it.setFont(f)
    if fg is not None:
        it.setForeground(QBrush(QColor(fg)))
    if bg is not None:
        it.setBackground(QBrush(QColor(bg)))
    return it


def dspin(lo, hi, val, dec=1, step=5.0, suffix=""):
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setDecimals(dec)
    s.setSingleStep(step)
    s.setValue(val)
    s.setSuffix(suffix)
    return s


# ====================================================================== 手动录入
class ManualDialog(QDialog):
    def __init__(self, parent, n):
        super().__init__(parent)
        self.setWindowTitle("手动新增记录")
        self.resize(640, 560)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit(f"manual-{n}")
        self.h = dspin(0.001, 1e5, 8.0, 4, 1, " μm")
        self.area = dspin(1e-4, 1e6, 7.069, 4, 1, " mm²")
        self.f = dspin(1e-4, 1e6, 100.0, 4, 10, " Hz")
        self.layout_box = QComboBox()
        self.layout_box.addItems(["V,P,D", "V,P", "t,V,P,D", "t,V,P"])
        form.addRow("记录名", self.name)
        form.addRow("厚度", self.h)
        form.addRow("电极面积", self.area)
        form.addRow("频率", self.f)
        form.addRow("列布局", self.layout_box)
        lay.addLayout(form)
        lay.addWidget(QLabel("粘贴数据（空格/Tab/逗号分隔；V 单位 V，P 单位 μC/cm²，D 单位 nm，t 单位 s）。\n"
                             "无 t 列时按一个整周期等间隔生成：Δt = 1/(f·(N−1))。含表头行会被自动跳过。"))
        self.text = QPlainTextEdit()
        lay.addWidget(self.text, 1)
        btn = QHBoxLayout()
        ok, cancel = QPushButton("添加"), QPushButton("取消")
        ok.clicked.connect(self.accept)
        cancel.clicked.connect(self.reject)
        btn.addStretch(1)
        btn.addWidget(ok)
        btn.addWidget(cancel)
        lay.addLayout(btn)

    def record(self) -> C.Record:
        t, v, p, d = C.parse_pasted(self.text.toPlainText(), self.layout_box.currentText())
        f = self.f.value()
        if t is None:
            t = np.arange(len(v)) / (f * (len(v) - 1))
        return C.Record(name=self.name.text().strip() or "manual", thickness_um=self.h.value(),
                        area_mm2=self.area.value(), freq_hz=f, amp_v=float(np.max(np.abs(v))),
                        t=t, v=v, p=p, d=d, source="manual")


# ====================================================================== Q 拟合页
class QFitPage(QWidget):
    def __init__(self, main):
        super().__init__(main)
        self.main = main


        self._loading = False
        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.setSpacing(8)

        ctrl_card, ctrl_lay = make_card((10, 7, 10, 7), 6)
        r1 = QHBoxLayout()
        self.method = QComboBox()
        self.method.addItems(list(C.METHODS.values()))
        self.drift = QComboBox()
        self.drift.addItems(list(C.DRIFTS.values()))
        self.frac = QComboBox()
        self.frac.addItems([f"P² ≥ {int(f * 100)}% Pmax²" for f in FRACS] + ["自定义绝对 P² 区间"])
        self.plo = dspin(0, 1e5, 0.0, 2, 5, "")
        self.phi = dspin(0, 1e5, 0.0, 2, 5, "")
        self.scn = QComboBox()
        self.scn.addItems(["扣除后（当前 R₂）", "原始"])
        for w, lab in ((self.method, "高场 Q 方法"), (self.drift, "高场位移"), (self.frac, "选区"),
                       (self.plo, "P²自定义 (μC/cm²)² 从"), (self.phi, "到"), (self.scn, "显示")):
            r1.addWidget(QLabel(lab))
            r1.addWidget(w)
        r1.addStretch(1)
        ctrl_lay.addLayout(r1)

        r2 = QHBoxLayout()
        self.emin = dspin(0, 2000, 100.0, 1, 5, " MV/m")
        self.emax = dspin(0, 2000, 160.0, 1, 5, " MV/m")
        self.minpts = QSpinBox()
        self.minpts.setRange(1, 400)
        self.minpts.setValue(10)
        r2.addWidget(QLabel("【|E|区间方法】 |E| ≥"))
        r2.addWidget(self.emin)
        r2.addWidget(QLabel("≤"))
        r2.addWidget(self.emax)
        r2.addWidget(QLabel("点数 >"))
        r2.addWidget(self.minpts)
        r2.addWidget(make_vline())
        self.cb_pts = QSpinBox()
        self.cb_pts.setRange(2, 200)
        self.cb_r2 = dspin(0, 1, 0.95, 3, 0.01)
        self.cb_dq = dspin(0, 1000, 15.0, 1, 1, " %")
        self.cb_gap = dspin(0, 1000, 10.0, 1, 1, " %")
        r2.addWidget(QLabel("【可逆性判据】 每支路点数 ≥"))
        r2.addWidget(self.cb_pts)
        r2.addWidget(QLabel("R² >"))
        r2.addWidget(self.cb_r2)
        r2.addWidget(QLabel("斜率差 <"))
        r2.addWidget(self.cb_dq)
        r2.addWidget(QLabel("支路间距 <"))
        r2.addWidget(self.cb_gap)
        r2.addStretch(1)
        ctrl_lay.addLayout(r2)
        outer.addWidget(ctrl_card)

        self.scn.currentIndexChanged.connect(lambda _: self.refresh())
        for w in (self.method, self.drift, self.frac):
            w.currentIndexChanged.connect(self._params)
        for w in (self.plo, self.phi, self.emin, self.emax, self.cb_r2, self.cb_dq, self.cb_gap):
            w.valueChanged.connect(self._params)
        for w in (self.minpts, self.cb_pts):
            w.valueChanged.connect(self._params)

        hsplit = QSplitter(Qt.Orientation.Horizontal)
        hsplit.setChildrenCollapsible(False)

        left_card, left = make_card((10, 8, 10, 8), 6)
        left.addWidget(QLabel("<b>联合回归记录</b><br><span style='color:#64748b;font-size:11px;'>共享一次、二次系数；分圈截距与时间斜率</span>"))
        self.lbl_joint_stat = QLabel("当前未勾选联合记录")
        self.lbl_joint_stat.setWordWrap(True)
        left.addWidget(self.lbl_joint_stat)
        self.lst = QListWidget()
        self.lst.itemChanged.connect(self._joint_changed)
        left.addWidget(self.lst, 1)
        br1 = QHBoxLayout()
        b1, b2 = QPushButton("勾选全部可见"), QPushButton("清空可见")
        b1.clicked.connect(lambda: self._set_all(True))
        b2.clicked.connect(lambda: self._set_all(False))
        br1.addWidget(b1)
        br1.addWidget(b2)
        left.addLayout(br1)
        b3 = QPushButton("清空全部勾选（含隐藏）")
        b3.setProperty("accent", "danger")
        b3.clicked.connect(self._clear_all_joint)
        left.addWidget(b3)
        left.addWidget(QLabel("低场 P₀ (μC/cm²)：低场绝对模式用于约束拟合；\n其他模式用于与 P₀_fit 偏差对比"))
        self.pm = dspin(-1000, 1000, 0.0, 4, 0.1, " μC/cm²")
        self.pm.valueChanged.connect(self._p0_changed)
        left.addWidget(self.pm)
        self.lbl_pm_mc = QLabel("= 0 mC/m²")
        self.lbl_pm_mc.setStyleSheet("color:#2a7a4b; font-weight:600;")
        left.addWidget(self.lbl_pm_mc)
        hsplit.addWidget(left_card)

        vsplit = QSplitter(Qt.Orientation.Vertical)
        vsplit.setChildrenCollapsible(False)
        plot_card, plot_lay = make_card((6, 4, 6, 6), 2)
        self.fig = Figure(figsize=(8, 4))
        self.canvas = Canvas(self.fig)
        plot_lay.addWidget(make_toolbar(self.canvas, self))
        plot_lay.addWidget(self.canvas, 1)
        vsplit.addWidget(plot_card)

        self.txt = QPlainTextEdit()
        self.txt.setReadOnly(True)
        self.txt.setStyleSheet("font-family: Consolas, 'Microsoft YaHei';")
        vsplit.addWidget(self.txt)
        vsplit.setStretchFactor(0, 5)
        vsplit.setStretchFactor(1, 4)
        outer.addWidget(vsplit, 1)
        self.joint_page = hsplit
        report, layout = make_card()
        self.joint_scn = QComboBox()
        self.joint_scn.addItems(["扣除后（当前 R₂）", "原始"])
        self.joint_scn.currentIndexChanged.connect(lambda _: self.refresh())
        layout.addWidget(self.joint_scn)
        self.joint_text = QPlainTextEdit()
        self.joint_text.setReadOnly(True)
        self.joint_text.setStyleSheet(self.txt.styleSheet())
        layout.addWidget(self.joint_text, 1)
        hsplit.addWidget(report)
        hsplit.setSizes([350, 950])
        hsplit.setStretchFactor(1, 1)

    def sync_from_main(self):
        self._loading = True
        o = self.main.opt
        self.method.setCurrentIndex(list(C.METHODS).index(o.method))
        self.drift.setCurrentIndex(list(C.DRIFTS).index(o.drift) if o.drift in C.DRIFTS else 0)
        self.frac.setCurrentIndex(4 if o.custom else min(range(4), key=lambda k: abs(FRACS[k] - o.frac)))
        self.plo.setValue(o.plo)
        self.phi.setValue(o.phi)
        self.emin.setValue(o.emin)
        self.emax.setValue(o.emax)
        self.minpts.setValue(o.minpts)
        self.cb_pts.setValue(o.min_branch_pts)
        self.cb_r2.setValue(o.min_r2)
        self.cb_dq.setValue(o.max_dq * 100)
        self.cb_gap.setValue(o.max_gap * 100)
        self.pm.setValue(o.p0)
        self.lbl_pm_mc.setText(f"= {o.p0 * 10:g} mC/m²")
        self._loading = False

    def _p0_changed(self, val):
        self.lbl_pm_mc.setText(f"= {val * 10:g} mC/m²")
        if self._loading:
            return
        self.main.set_p0_from_dialog(val)

    def _params(self, *_):
        if self._loading:
            return
        k = self.frac.currentIndex()
        self.main.set_opt(
            method=list(C.METHODS)[self.method.currentIndex()],
            drift=list(C.DRIFTS)[self.drift.currentIndex()],
            custom=(k == 4), frac=FRACS[k] if k < 4 else self.main.opt.frac,
            plo=self.plo.value(), phi=self.phi.value(),
            emin=self.emin.value(), emax=self.emax.value(), minpts=self.minpts.value(),
            min_branch_pts=self.cb_pts.value(), min_r2=self.cb_r2.value(),
            max_dq=self.cb_dq.value() / 100, max_gap=self.cb_gap.value() / 100)

    def _joint_changed(self, it):
        if self._loading:
            return
        self.main.recs[it.data(Qt.ItemDataRole.UserRole)].joint = it.checkState() == Qt.CheckState.Checked
        self.main.save_records()
        self.main.refresh_all()

    def _set_all(self, on):
        for i in self.main.visible_idx():
            self.main.recs[i].joint = on
        self.main.save_records()
        self.main.refresh_all()

    def _clear_all_joint(self):
        for r in self.main.recs:
            r.joint = False
        self.main.save_records()
        self.main.refresh_all()

    def _p2_text(self, res, L):
        for tag, nm in (("pos", "正侧"), ("neg", "负侧")):
            r = (res.p2 or {}).get(tag, {})
            L.append(f"{nm}：{r.get('status', '—')}")
            if "q_in" in r:
                L.append(f"   P² 窗口 {r['lo'] * 1e4:.2f}–{r['hi'] * 1e4:.2f}，公共区间 {r['cl'] * 1e4:.2f}–{r['ch'] * 1e4:.2f} (μC/cm²)²")
                L.append(f"   入峰 n={r['n_in']:<3} Q={fmt(r['q_in'])} R²={fmt(r['r2_in'], 4)}"
                         f"    离峰 n={r['n_out']:<3} Q={fmt(r['q_out'])} R²={fmt(r['r2_out'], 4)}")
                L.append(f"   均线 Q={fmt(r['q_mean'])}  入/离差 {fmt(r['dq'] * 100, 3)}%  "
                         f"支路间距 {fmt(r['gap_nm'], 3)} nm ({fmt(r['rel_gap'] * 100, 3)}%)  P²单调 {'是' if r['mono'] else '否'}")

    def refresh(self):
        if self.main.tabs.currentIndex() != 3:
            return
        m = self.main
        o = m.opt
        self._loading = True
        scroll = self.lst.verticalScrollBar().value()
        self.lst.clear()
        for i in m.visible_idx():
            r = m.recs[i]
            it = QListWidgetItem(f"{i + 1:02d}  {r.name}  ({r.freq_hz:g} Hz, {r.e_amp:.0f} MV/m)")
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked if r.joint else Qt.CheckState.Unchecked)
            it.setData(Qt.ItemDataRole.UserRole, i)
            if r.status:
                it.setText(it.text() + f"  ⚠ 状态 {r.status}")
                it.setToolTip(r.note)
            self.lst.addItem(it)
        all_j, vis_j, hid_j = m.joint_info()
        if not all_j:
            self.lbl_joint_stat.setText("当前未勾选联合记录")
            self.lbl_joint_stat.setStyleSheet("background:#f1f5f9; color:#64748b; border-radius:4px; padding:4px 7px;")
            self.lbl_joint_stat.setToolTip("")
        elif hid_j:
            hid_names = [f"#{i + 1:02d} {m.recs[i].name}" for i in hid_j]
            self.lbl_joint_stat.setText(f"已参与 {len(all_j)} 条（含 {len(hid_j)} 条当前已隐藏！）")
            self.lbl_joint_stat.setStyleSheet(
                "background:#fef3c7; color:#92400e; border:1px solid #f59e0b; border-radius:4px; padding:4px 7px; font-weight:600;")
            self.lbl_joint_stat.setToolTip("当前被筛选隐藏但仍参与联合回归的记录：\n" + "\n".join(hid_names))
        else:
            self.lbl_joint_stat.setText(f"已参与 {len(all_j)} 条（全部可见，无隐藏项）")
            self.lbl_joint_stat.setStyleSheet(
                "background:#e6f4ea; color:#1e6f3d; border:1px solid #a7d7b8; border-radius:4px; padding:4px 7px; font-weight:600;")
            self.lbl_joint_stat.setToolTip("")
        self.lst.verticalScrollBar().setValue(scroll)
        if m.qtabs.currentIndex() == 2:
            self._loading = False
            self.refresh_joint(m, o, all_j, hid_j)
            return
        self.emin.setEnabled(o.method == "window")
        self.emax.setEnabled(o.method == "window")
        self.minpts.setEnabled(o.method == "window")
        for w in (self.frac, self.cb_pts, self.cb_r2, self.cb_dq, self.cb_gap):
            w.setEnabled(o.method == "p2")
        self.plo.setEnabled(o.method == "p2" and o.custom)
        self.phi.setEnabled(o.method == "p2" and o.custom)
        self._loading = False
        cur = m.current()
        self.fig.clear()
        if cur is None:
            self.txt.clear()
            self.canvas.draw_idle()
            return
        i, rec = cur
        sr2 = m.r2 if self.scn.currentIndex() == 0 else np.inf
        res = m.compute_cached(i, sr2)
        raw, cor = m.compute_cached(i, np.inf), m.compute_cached(i, m.r2)
        hn = rec.thickness_um * 1000.0
        S = rec.d / hn
        S_hf = res.s_hf if res.s_hf is not None else S
        P = res.p_corr * 0.01
        ax1, ax2 = self.fig.add_subplot(121), self.fig.add_subplot(122)
        if np.all(np.isfinite(S)):
            ax1.scatter(P ** 2, S_hf, s=3, c="#c8d0d4", label="整圈")
            if o.method == "p2" and res.p2:
                cols = {("pos", "in"): "#f2a65a", ("pos", "out"): COR_COL, ("neg", "in"): "#8ec1de", ("neg", "out"): RAW_COL}
                for tag in ("pos", "neg"):
                    r = res.p2.get(tag, {})
                    for br, nm in (("in", "入峰"), ("out", "离峰")):
                        idx = r.get("idx_" + br)
                        if idx is not None and len(idx):
                            ax1.scatter(P[idx] ** 2, S_hf[idx], s=9, c=cols[(tag, br)], label=f"{'正' if tag == 'pos' else '负'}侧{nm}")
                    if "fits" in r:
                        xs = np.linspace(r["cl"], r["ch"], 20)
                        for br in ("in", "out"):
                            sl, ic = r["fits"][br]
                            ax1.plot(xs, sl * xs + ic, c=cols[(tag, br)], lw=1.2)
            else:
                for idx, fit, col, lab in ((res.idx_pos, res.fit_pos, COR_COL, "正侧离峰"),
                                           (res.idx_neg, res.fit_neg, RAW_COL, "负侧离峰")):
                    if idx is not None:
                        ax1.scatter(P[idx] ** 2, S_hf[idx], s=9, c=col, label=lab)
                        xs = np.linspace((P[idx] ** 2).min(), (P[idx] ** 2).max(), 20)
                        ax1.plot(xs, fit[0] * xs + fit[1], c=col, lw=1.5)
            ax1.set_xlabel("P² (C²/m⁴)")
            ax1.set_ylabel("S = D1/h" if o.drift == "raw" else "S (已去漂移)")
            ax1.set_title(f"高场 S–P² 支路（{C.DRIFTS.get(o.drift, '原始位移')}）")
            ax1.legend(fontsize=7)
            if o.mode == "low_abs" and res.fit_con is not None:
                c0, k, qc = res.fit_con
                tt = rec.t - rec.t.mean()
                S_det = S - c0 - k * tt
                ax2.scatter(P, S_det, s=3, c="#8fa5ad", label="去截距和时间项")
                xs = np.linspace(P.min(), P.max(), 200)
                ax2.plot(xs, qc * xs * xs, c=COR_COL, lw=1.8, label=f"P0约束: Q·P² (Q={fmt(qc, 4)})")
                if res.fit_full is not None:
                    cf0, kf, a, b = res.fit_full
                    dp0 = a / (2 * b) * 100.0 if b else np.nan
                    p0_abs = o.p0 + dp0
                    ax2.plot(xs, (cf0 - c0) + a * xs + b * xs * xs, c=RAW_COL, lw=1.2, ls="--",
                             label=f"自由对照 (ΔP0_fit={fmt(dp0, 4)}, P0_fit={fmt(p0_abs, 4)} μC/cm²)")
                ax2.axvline(o.p0 * 0.01, c="#2a7a4b", ls=":", lw=1.1, label=f"P0={o.p0:g} μC/cm²")
                ax2.legend(fontsize=7)
                ax2.set_xlabel("P = P0 + ΔP (C/m²)")
                ax2.set_title("整圈 S–P（P0 约束拟合）")
            else:
                if res.fit_full is not None:
                    c0, k, a, b = res.fit_full
                    p0f = a / (2 * b) * 100.0 if b else np.nan
                    tt = rec.t - rec.t.mean()
                    ax2.scatter(P, S - c0 - k * tt, s=3, c="#8fa5ad", label="去截距和时间项")
                    xs = np.linspace(P.min(), P.max(), 200)
                    ax2.plot(xs, a * xs + b * xs * xs, c=COR_COL, lw=1.8,
                             label=f"aP + bP² (P0_fit={fmt(p0f, 4)} μC/cm²)")
                    ax2.legend(fontsize=8)
                ax2.set_xlabel("ΔP (C/m²)" if o.mode == "low_inc" else "P (C/m²)")
                ax2.set_title("整圈 S–P 回归")
            ax2.set_ylabel("S")
        for ax in (ax1, ax2):
            style_axes(ax)
        self.fig.tight_layout()
        self.canvas.draw_idle()

        p0_tag = f"   P0={o.p0:g} μC/cm² ({o.p0 * 10:g} mC/m²)" if o.mode == "low_abs" else ""
        iz_tag = "   [初始零场归零]" if (o.init_zero and o.mode != "bipolar") else ""
        dr_tag = f"   高场位移：{C.DRIFTS.get(o.drift, '原始位移')}"
        if o.drift != "raw" and np.isfinite(res.drift_nm):
            dr_tag += f" (整周期 {res.drift_nm:+.2f} nm)"
        L = [f"记录 {i + 1:02d} {rec.name}   {rec.freq_hz:g} Hz   {rec.e_amp:.1f} MV/m   h={rec.thickness_um:g} μm   A={rec.area_mm2:g} mm²",
             f"极化基准：{C.MODES[o.mode]}{p0_tag}{iz_tag}    高场方法：{C.METHODS[o.method]}{dr_tag}",
             f"{'':<16}{'原始':>14}{'扣除 R2=' + C.r2_label(m.r2):>20}"]

        def row(lab, a, b, d=5):
            L.append(f"{lab:<16}{fmt(a, d):>14}{fmt(b, d):>20}")
        if o.mode == "low_abs":
            row("Q整圈(P0约束)", raw.q_con, cor.q_con)
            row("  约束SE", raw.q_con_se, cor.q_con_se, 3)
            row("  约束RMS nm", raw.q_con_rms, cor.q_con_rms, 4)
            row("Q整圈(自由对照)", raw.q_full, cor.q_full)
            row("  自由RMS nm", raw.q_full_rms, cor.q_full_rms, 4)
            row("  自由P一次项", raw.lin_full, cor.lin_full)
        else:
            row("Q整圈", raw.q_full, cor.q_full)
            row("  残差RMS nm", raw.q_full_rms, cor.q_full_rms, 4)
            row("  P一次项", raw.lin_full, cor.lin_full)
        row("Q正侧", raw.q_pos, cor.q_pos)
        row("Q负侧", raw.q_neg, cor.q_neg)
        if o.method == "p2":
            def ok_cn(v):
                return "通过 ✓" if v is True else ("未通过 ✗" if v is False else "—")
            L.append(f"{'正侧可逆':<14}{ok_cn(raw.q_pos_ok):>14}{ok_cn(cor.q_pos_ok):>20}")
            L.append(f"{'负侧可逆':<14}{ok_cn(raw.q_neg_ok):>14}{ok_cn(cor.q_neg_ok):>20}")
        else:
            row("  正侧点数/R²", raw.q_pos_n or np.nan, cor.q_pos_n or np.nan, 4)
            row("  负侧点数/R²", raw.q_neg_n or np.nan, cor.q_neg_n or np.nan, 4)
        L.append("")
        L.append(f"—— 支路详情（{'扣除后' if self.scn.currentIndex() == 0 else '原始'}）——")
        if o.method == "p2":
            self._p2_text(res, L)
        else:
            L.append(f"|E| {o.emin:g}–{o.emax:g} MV/m 离峰支路，点数>{o.minpts}；未检验入/离峰重合。")
        self.txt.setPlainText("\n".join(L))

    def refresh_joint(self, m, o, all_j, hid_j):
        sr2 = m.r2 if self.joint_scn.currentIndex() == 0 else np.inf
        jr = m.joint_cached(sr2)
        L = [f"极化基准：{C.MODES[o.mode]}    R₂ = {C.r2_label(sr2)}"]

        hid_note = f"，含 {len(hid_j)} 条已隐藏" if hid_j else ""
        L.append(f"—— 联合回归（实际参与 {len(all_j)} 条{hid_note}，{'扣除后' if self.joint_scn.currentIndex() == 0 else '原始'}）——")
        if all_j:
            hid_set = set(hid_j)
            part_tags = [f"#{idx + 1:02d} {m.recs[idx].name}{'[已隐藏]' if idx in hid_set else ''}" for idx in all_j]
            L.append("  参与记录：" + "，".join(part_tags))
            jwarns = C.check_joint_warnings(m.joint_set())
            if jwarns:
                L.append("  混用提醒：" + "；".join(jwarns) + "（仅提醒，未拦截拟合）")
        if jr is None:
            L.append("  未勾选有效记录")
        else:
            if o.mode == "low_abs":
                L.append(f"  [P0约束拟合，固定 P0 = {o.p0:g} μC/cm²，S_i = c_i + k_i t + Q·(P0+ΔP_i)²]")
                L.append(f"  Q_con  = {fmt(jr.q_con)}  ±{fmt(jr.se_q_con, 3)}  95%CI [{fmt(jr.ci_q_con[0])}, {fmt(jr.ci_q_con[1])}]")
                L.append(f"  残差RMS {fmt(jr.rms_con_nm, 4)} nm，自由度 {jr.dof_con}，条件数 {fmt(jr.cond_con, 3)}")
                L.append(f"  [自由拟合对照] Q(b) = {fmt(jr.q)} ±{fmt(jr.se_q, 3)}，残差RMS {fmt(jr.rms_nm, 4)} nm，"
                         f"ΔP0_fit = {fmt(jr.p0_fit)}，反推 P0_fit = {fmt(o.p0 + jr.p0_fit)} μC/cm²")
                L.append("  （标准误未考虑残差自相关，仅作量级参考。）")
                L.append(f"  {'记录':<18}{'单圈Q(约束)':>14}{'联合残差RMS nm':>18}")
                for nm, q, rms in zip(jr.names, jr.loop_q_con, jr.loop_rms_con):
                    L.append(f"  {nm:<18}{fmt(q):>14}{fmt(rms, 4):>18}")
            else:
                L.append(f"  Q(b)   = {fmt(jr.q)}  ±{fmt(jr.se_q, 3)}  95%CI [{fmt(jr.ci_q[0])}, {fmt(jr.ci_q[1])}]")
                L.append(f"  a(一次) = {fmt(jr.lin)}  ±{fmt(jr.se_lin, 3)}  95%CI [{fmt(jr.ci_lin[0])}, {fmt(jr.ci_lin[1])}]")
                L.append(f"  P0_fit = a/(2b) = {fmt(jr.p0_fit)} μC/cm²")
                pm = self.pm.value()
                if pm != 0:
                    L.append(f"  参考 P0 = {pm:g}，偏差 {fmt(jr.p0_fit - pm)}（{fmt((jr.p0_fit - pm) / pm * 100, 3)}%）")
                L.append(f"  残差RMS {fmt(jr.rms_nm, 4)} nm，自由度 {jr.dof}，a–b 相关 {fmt(jr.corr, 3)}，条件数 {fmt(jr.cond, 3)}")
                L.append("  （标准误未考虑残差自相关，仅作量级参考；P0_fit 的物理含义取决于各圈采用一致的极化参考。）")
                L.append(f"  {'记录':<18}{'单圈Q':>14}{'联合残差RMS nm':>18}")
                for nm, q, rms in zip(jr.names, jr.loop_q, jr.loop_rms):
                    L.append(f"  {nm:<18}{fmt(q):>14}{fmt(rms, 4):>18}")
        L.append("\nQ 单位 m⁴/C²；各列为表观值，不同方法不直接比较。")
        self.joint_text.setPlainText("\n".join(L))


# ====================================================================== Liu 窗口扫描弹窗
class WindowScanDialog(QDialog):
    def __init__(self, parent, title: str, rows: list[dict], export_fn):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(1080, 520)
        self._rows = rows
        self._export_fn = export_fn
        lay = QVBoxLayout(self)
        cols = ["窗口下限(%)", "极性", "D²下限(μC²/cm⁴)", "D²上限(μC²/cm⁴)", "入/离点数",
                "Q入(m⁴/C²)", "Q离(m⁴/C²)", "R²入", "R²离", "均线Q(m⁴/C²)",
                "RMS间距(nm)", "相对间距(%)", "斜率差(%)", "状态"]
        self._cols = cols
        t = new_table(cols)
        t.setRowCount(len(rows))
        for r_i, d in enumerate(rows):
            vals = [
                f"{d['cut_pct']:.0f}%",
                "正侧(+D)" if d["polarity"] == "pos" else "负侧(-D)",
                fmt(d["lo_uC2"], 4), fmt(d["hi_uC2"], 4),
                f"{d['n_in']}/{d['n_out']}",
                fmt(d["q_in"]), fmt(d["q_out"]),
                fmt(d["r2_in"], 4), fmt(d["r2_out"], 4),
                fmt(d["q_mean"]),
                fmt(d["gap_nm"], 3), fmt(d["rel_gap_pct"], 3), fmt(d["dq_pct"], 3),
                d["status"],
            ]
            for c_i, s in enumerate(vals):
                t.setItem(r_i, c_i, ro_item(s, right=c_i not in (1, 13)))
        lay.addWidget(t, 1)
        hb = QHBoxLayout()
        be = QPushButton("导出扫描表 (xlsx/csv)…")
        be.clicked.connect(self._do_export)
        bc = QPushButton("关闭")
        bc.clicked.connect(self.accept)
        hb.addWidget(be)
        hb.addStretch(1)
        hb.addWidget(bc)
        lay.addLayout(hb)

    def _do_export(self):
        data = [[
            d["cut_pct"], d["polarity"], d["lo_uC2"], d["hi_uC2"], f"{d['n_in']}/{d['n_out']}",
            d["q_in"], d["q_out"], d["r2_in"], d["r2_out"], d["q_mean"],
            d["gap_nm"], d["rel_gap_pct"], d["dq_pct"], d["status"],
        ] for d in self._rows]
        self._export_fn(self._cols, data, "liu_window_scan.xlsx")


# ====================================================================== 主窗口
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("D100 R₂ 交流导电扣除分析工具")
        self.resize(1340, 920)
        self.setAcceptDrops(True)
        self.recs: list[C.Record] = []
        self.r2 = float("inf")
        self.opt = C.Options()
        self.val = ValConfig()
        self._busy = False
        self._cache = {}
        self._hide_zero, self._hide_bad = True, False
        self._records_load_failed = False
        self._records_load_error = ""
        self.load_settings()
        self.load_records()
        self.show_filtered = QPushButton("显示全部记录")
        self.show_filtered.setToolTip("取消零幅值、状态和通道筛选")
        self.show_filtered.clicked.connect(self._show_all_records)
        self.statusBar().addPermanentWidget(self.show_filtered)
        self._build()

        self.rebuild_all()
        if self._records_load_failed:
            self.statusBar().showMessage("警告：records.json 读取失败，已锁定自动保存以保护原文件。")
            self._recovery_prompted = False
        else:
            self._recovery_prompted = True
            self.statusBar().showMessage("把 .dat / .tfz 文件拖进窗口即可导入。")

    def showEvent(self, e):
        super().showEvent(e)
        if self._records_load_failed and not self._recovery_prompted:
            self._recovery_prompted = True
            QTimer.singleShot(0, self._check_records_recovery)

    # ---------------------------------------------------------- 持久化
    def load_settings(self):
        try:
            o = json.loads((DATA_DIR / "settings.json").read_text(encoding="utf-8"))
            self.r2 = float("inf") if o.get("r2") is None else float(o["r2"])
            names = {f.name for f in dataclasses.fields(C.Options)}
            raw_opt = {k: v for k, v in o.get("opt", {}).items() if k in names}
            if "mode" in raw_opt:
                raw_opt["mode"] = C.normalize_mode(raw_opt["mode"])
            self.opt = C.Options(**raw_opt)
            self._hide_zero = o.get("hide_zero", True)
            self._hide_bad = o.get("hide_bad", False)
            vnames = {f.name for f in dataclasses.fields(ValConfig)}
            raw_val = {k: v for k, v in o.get("val", {}).items() if k in vnames}
            for field in ("min_branch_pts", "min_r2", "max_dq", "max_gap"):
                raw_val.setdefault(field, getattr(self.opt, field))
            if raw_val:
                self.val = ValConfig(**raw_val)
        except Exception:
            pass

    def save_settings(self):
        DATA_DIR.mkdir(exist_ok=True)
        o = dict(r2=self.r2 if np.isfinite(self.r2) else None, opt=dataclasses.asdict(self.opt),
                 val=dataclasses.asdict(self.val),
                 hide_zero=self.chk_zero.isChecked(), hide_bad=self.chk_bad.isChecked())
        C.atomic_write_text(DATA_DIR / "settings.json", json.dumps(o, ensure_ascii=False), keep_backup=True)

    def set_opt(self, **kw):
        new = dataclasses.replace(self.opt, **kw)
        if new != self.opt:
            self.opt = new
            if hasattr(self, "spn_p0"):
                self.spn_p0.setEnabled(self.opt.mode == "low_abs")
                if abs(self.spn_p0.value() - self.opt.p0) > 1e-9:
                    self.spn_p0.blockSignals(True)
                    self.spn_p0.setValue(self.opt.p0)
                    self.spn_p0.blockSignals(False)
                self.lbl_p0_mc.setText(f"({self.opt.p0 * 10:g} mC/m²)")
                self.lbl_p0_mc.setEnabled(self.opt.mode == "low_abs")
            if hasattr(self, "chk_init0"):
                self.chk_init0.setEnabled(self.opt.mode != "bipolar")
                if self.chk_init0.isChecked() != self.opt.init_zero:
                    self.chk_init0.blockSignals(True)
                    self.chk_init0.setChecked(self.opt.init_zero)
                    self.chk_init0.blockSignals(False)
            self.save_settings()
            self.refresh_all()

    def set_p0_from_dialog(self, val: float):
        if hasattr(self, "spn_p0"):
            self.spn_p0.blockSignals(True)
            self.spn_p0.setValue(val)
            self.spn_p0.blockSignals(False)
        self.set_opt(p0=val)

    def load_records(self):
        p = DATA_DIR / "records.json"
        if not p.exists():
            self.recs = []
            self._records_load_failed = False
            self._records_load_error = ""
            return
        try:
            o = json.loads(p.read_text(encoding="utf-8"))
            if not isinstance(o, list):
                raise ValueError("records.json 根对象不是列表")
            self.recs = [C.Record.from_json(x) for x in o]
            self._records_load_failed = False
            self._records_load_error = ""
        except Exception as ex:
            self.recs = []
            self._records_load_failed = True
            self._records_load_error = str(ex)

    def restore_records_from_backup(self) -> bool:
        """备份损坏的 records.json，并从 records.json.bak 恢复。"""
        p = DATA_DIR / "records.json"
        bak = DATA_DIR / "records.json.bak"
        if not bak.exists():
            return False
        o = json.loads(bak.read_text(encoding="utf-8"))
        if not isinstance(o, list):
            raise ValueError("records.json.bak 根对象不是列表")
        bak_recs = [C.Record.from_json(x) for x in o]
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        if p.exists():
            try:
                shutil.copy2(p, DATA_DIR / f"records.json.corrupt.{ts}")
            except OSError:
                pass
        self.recs = bak_recs
        self._records_load_failed = False
        self._records_load_error = ""
        self.save_records()
        self.rebuild_all()
        return True

    def _check_records_recovery(self):
        if not self._records_load_failed or not self.isVisible():
            return
        p = DATA_DIR / "records.json"
        bak = DATA_DIR / "records.json.bak"
        bak_recs = None
        if bak.exists():
            try:
                o = json.loads(bak.read_text(encoding="utf-8"))
                if isinstance(o, list):
                    bak_recs = [C.Record.from_json(x) for x in o]
            except Exception:
                bak_recs = None
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("数据文件读取异常（已启用防覆盖保护）")
        msg = (
            f"读取 {p} 失败：\n{self._records_load_error}\n\n"
            "为防止损坏文件被空列表覆盖，程序已暂时禁止自动保存 records.json。"
        )
        if bak_recs is not None:
            msg += f"\n\n检测到最近一次有效备份（records.json.bak，共 {len(bak_recs)} 条记录）。是否立即恢复？"
            box.setText(msg)
            btn_restore = box.addButton("从备份恢复（推荐）", QMessageBox.ButtonRole.AcceptRole)
            box.addButton("保持空列表并锁定保存", QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(btn_restore)
            box.exec()
            if box.clickedButton() == btn_restore:
                if self.restore_records_from_backup():
                    self.statusBar().showMessage(f"已从备份恢复 {len(self.recs)} 条记录（损坏文件已另存副本）。")
        else:
            box.setText(msg)
            btn_keep = box.addButton("保留原文件并锁定保存", QMessageBox.ButtonRole.RejectRole)
            btn_reset = box.addButton("备份损坏文件后重新开始", QMessageBox.ButtonRole.DestructiveRole)
            box.setDefaultButton(btn_keep)
            box.exec()
            if box.clickedButton() == btn_reset:
                ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                try:
                    shutil.copy2(p, DATA_DIR / f"records.json.corrupt.{ts}")
                except OSError:
                    pass
                self._records_load_failed = False
                self._records_load_error = ""
                self.save_records()
                self.statusBar().showMessage("已另存损坏文件副本并恢复自动保存。")

    def save_records(self):
        self._cache.clear()
        if self._records_load_failed:
            if hasattr(self, "statusBar"):
                self.statusBar().showMessage("records.json 读取异常，已禁止自动覆盖保存（原文件已保护）。")
            return
        DATA_DIR.mkdir(exist_ok=True)
        C.atomic_write_text(
            DATA_DIR / "records.json",
            json.dumps([r.to_json() for r in self.recs]),
            keep_backup=True,
        )

    # ---------------------------------------------------------- 缓存计算
    def compute_cached(self, i, r2):
        k = (i, r2, self.opt)
        if k not in self._cache:
            self._cache[k] = C.compute(self.recs[i], r2, self.opt)
        return self._cache[k]

    def diag_cached(self, i):
        k = ("diag", i, self.r2, self.opt)
        if k not in self._cache:
            self._cache[k] = C.diagnose(self.recs[i], self.compute_cached(i, np.inf), self.compute_cached(i, self.r2), self.opt)
        return self._cache[k]

    def joint_set(self):
        return [r for r in self.recs if r.joint]

    def joint_info(self):
        vis = set(self.visible_idx())
        all_idx = [i for i, r in enumerate(self.recs) if r.joint]
        vis_idx = [i for i in all_idx if i in vis]
        hid_idx = [i for i in all_idx if i not in vis]
        return all_idx, vis_idx, hid_idx

    def joint_cached(self, r2):
        k = ("joint", r2, self.opt.mode, self.opt.p0, self.opt.init_zero, tuple(id(r) for r in self.joint_set()))
        if k not in self._cache:
            self._cache[k] = C.joint_q(self.joint_set(), r2, self.opt.mode, self.opt.p0, self.opt.init_zero)
        return self._cache[k]

    # ---------------------------------------------------------- 界面
    def _build(self):
        cw = QWidget()
        self.setCentralWidget(cw)
        v = QVBoxLayout(cw)
        v.setContentsMargins(10, 8, 10, 8)
        v.setSpacing(8)

        # ---- 顶部双行卡片（记录筛选 / 极化基准与 R2）
        top_card, top_lay = make_card((10, 7, 10, 7), 6)
        bar1 = QHBoxLayout()
        bar1.addWidget(QLabel("<b>记录</b>"))
        self.cmb_rec = QComboBox()
        self.cmb_rec.setMinimumWidth(260)
        self.cmb_rec.currentIndexChanged.connect(self._rec_changed)
        bar1.addWidget(self.cmb_rec)
        self.chk_zero = QCheckBox("隐藏零幅值")
        self.chk_zero.setChecked(self._hide_zero)
        self.chk_bad = QCheckBox("隐藏状态≠0")
        self.chk_bad.setChecked(self._hide_bad)
        for c in (self.chk_zero, self.chk_bad):
            c.toggled.connect(self._filter_changed)
            bar1.addWidget(c)
        bar1.addWidget(make_vline())
        bar1.addWidget(QLabel("通道"))
        self.cmb_ch = QComboBox()
        for code, lab in (("all", "全部通道"), ("P1", "仅P1拼接"), ("P2", "仅P2(Pulse1)"), ("P3", "仅P3(Pulse3)"), ("single", "仅单圈")):
            self.cmb_ch.addItem(lab, code)
        self.cmb_ch.setFixedWidth(108)
        self.cmb_ch.currentIndexChanged.connect(self._filter_changed)
        bar1.addWidget(self.cmb_ch)
        bar1.addStretch(1)
        self.lbl_top_hint = QLabel("")
        self.lbl_top_hint.setVisible(False)
        bar1.addWidget(self.lbl_top_hint)
        top_lay.addLayout(bar1)

        bar2 = QHBoxLayout()
        bar2.addWidget(QLabel("极化基准"))
        self.cmb_mode = QComboBox()
        for k, lab in C.MODES.items():
            self.cmb_mode.addItem(lab, k)
        self.cmb_mode.setCurrentIndex(list(C.MODES).index(self.opt.mode))
        self.cmb_mode.currentIndexChanged.connect(lambda _: self.set_opt(mode=self.cmb_mode.currentData()))
        bar2.addWidget(self.cmb_mode)
        bar2.addWidget(QLabel("低场 P₀"))
        self.spn_p0 = dspin(-1000, 1000, self.opt.p0, 4, 0.1, " μC/cm²")
        self.spn_p0.setFixedWidth(124)
        self.spn_p0.setEnabled(self.opt.mode == "low_abs")
        self.spn_p0.setToolTip("仅在「低场绝对极化模式」下生效：P = P₀ + ΔP，并进行 P₀ 约束拟合（1 μC/cm² = 10 mC/m²）")
        self.spn_p0.valueChanged.connect(self._p0_top_changed)
        bar2.addWidget(self.spn_p0)
        self.lbl_p0_mc = QLabel(f"({self.opt.p0 * 10:g} mC/m²)")
        self.lbl_p0_mc.setStyleSheet("color:#2a7a4b; font-weight:600;")
        self.lbl_p0_mc.setEnabled(self.opt.mode == "low_abs")
        bar2.addWidget(self.lbl_p0_mc)
        self.chk_init0 = QCheckBox("初始零场归零")
        self.chk_init0.setChecked(self.opt.init_zero)
        self.chk_init0.setEnabled(self.opt.mode != "bipolar")
        self.chk_init0.setToolTip("低场模式下，用初始支路 E=0 处插值归零：ΔP = Z(t) − Z(E=0, initial)")
        self.chk_init0.toggled.connect(lambda v: self.set_opt(init_zero=v))
        bar2.addWidget(self.chk_init0)
        bar2.addWidget(make_vline())
        bar2.addWidget(QLabel("假设 R₂ (GΩ)"))
        self.cmb_r2 = QComboBox()
        self.cmb_r2.setEditable(True)
        self.cmb_r2.addItems([C.r2_label(r) for r in C.PRESET_R2])
        self.cmb_r2.setEditText(C.r2_label(self.r2))
        self.cmb_r2.setFixedWidth(96)
        self.cmb_r2.activated.connect(lambda _: self._apply_r2(self.cmb_r2.currentText()))
        self.cmb_r2.lineEdit().editingFinished.connect(lambda: self._apply_r2(self.cmb_r2.currentText()))
        bar2.addWidget(self.cmb_r2)
        self.sld = QSlider(Qt.Orientation.Horizontal)
        self.sld.setRange(0, 500)
        self.sld.setMinimumWidth(200)
        self.sld.setMaximumWidth(280)
        self.sld.valueChanged.connect(self._slider)
        bar2.addWidget(self.sld)
        bar2.addStretch(1)
        top_lay.addLayout(bar2)
        v.addWidget(top_card)

        self.tabs = QTabWidget()
        v.addWidget(self.tabs, 1)
        # ---- 外页
        page = QWidget()
        pl = QVBoxLayout(page)
        pl.setContentsMargins(10, 8, 10, 8)
        pl.setSpacing(6)
        info_card, info_lay = make_card((10, 6, 10, 6), 3)
        self.info = QLabel()
        self.info.setTextFormat(Qt.TextFormat.RichText)
        info_lay.addWidget(self.info)
        self.diag = QLabel()
        self.diag.setTextFormat(Qt.TextFormat.RichText)
        self.diag.setWordWrap(True)
        info_lay.addWidget(self.diag)
        pl.addWidget(info_card)

        main_plot_card, main_plot_lay = make_card((6, 4, 6, 6), 2)
        self.fig = Figure(figsize=(10, 4))
        self.canvas = Canvas(self.fig)
        main_plot_lay.addWidget(make_toolbar(self.canvas, self))
        main_plot_lay.addWidget(self.canvas, 1)
        pl.addWidget(main_plot_card, 1)

        self.res_cols = ["情景", "Pr (μC/cm²)", "Ec (MV/m)", "P偏移 (μC/cm²)", "E偏置 (MV/m)", "Q低场（整圈）",
                         "Q正侧", "Q负侧", "Q联合", "∫E dP (kJ/m³)", "首尾极化差"]
        self.tbl_res = new_table(self.res_cols)
        self.tbl_res.setRowCount(2)
        self.tbl_res.setMaximumHeight(92)
        pl.addWidget(self.tbl_res)
        hb = QHBoxLayout()
        b = QPushButton("Q₃₃ 电致伸缩分析 →")
        b.setProperty("accent", "primary")
        b.clicked.connect(lambda: self.tabs.setCurrentIndex(3))
        hb.addWidget(b)

        hint_lbl = QLabel("灰蓝=原始；橙=扣除 ∫Vdt/(A·R₂) 后。Q 单位 m⁴/C²。R₂ 为情景值，不能用回线对称或 R² 最高反推真实阻值。")
        hint_lbl.setStyleSheet("color:#64748b;")
        hb.addWidget(hint_lbl)
        hb.addStretch(1)
        pl.addLayout(hb)
        self.tabs.addTab(page, "外页 · 回线与对比")
        # ---- 内页
        inner = QTabWidget()
        self.tabs.addTab(inner, "内页 · 数据")
        pg = QWidget()
        gl = QVBoxLayout(pg)
        hb = QHBoxLayout()
        for text, fn, acc in (("导入 DAT / TFZ…", self.import_dialog, "primary"), ("手动新增…", self.add_manual, ""),
                              ("删除选中", self.delete_selected, "danger"), ("清空全部", self.clear_all, "danger")):
            bt = QPushButton(text)
            if acc:
                bt.setProperty("accent", acc)
            bt.clicked.connect(fn)
            hb.addWidget(bt)
        tip_rec = QLabel("  双击名称/厚度/面积/频率可编辑；双击“#”列跳到该记录回线")
        tip_rec.setStyleSheet("color:#64748b;")
        hb.addWidget(tip_rec)
        hb.addStretch(1)
        gl.addLayout(hb)
        self.tbl_rec = new_table(["#", "名称", "厚度 (μm)", "面积 (mm²)", "频率 (Hz)", "幅值 (V)", "场强 (MV/m)",
                                  "点数", "状态", "时间", "来源"])
        self.tbl_rec.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl_rec.itemChanged.connect(self._rec_edited)
        self.tbl_rec.cellDoubleClicked.connect(self._rec_dbl)
        gl.addWidget(self.tbl_rec)
        inner.addTab(pg, "记录管理")
        pg = QWidget()
        gl = QVBoxLayout(pg)
        hb = QHBoxLayout()
        self.lbl_pts = QLabel()
        hb.addWidget(self.lbl_pts)
        hb.addStretch(1)
        bt = QPushButton("导出当前记录 (csv/xlsx)…")
        bt.setProperty("accent", "primary")
        bt.clicked.connect(self.export_points)
        hb.addWidget(bt)
        gl.addLayout(hb)
        self.tbl_pts = new_table(C.POINT_COLS)
        gl.addWidget(self.tbl_pts)
        inner.addTab(pg, "处理后逐点数据")
        pg = QWidget()
        gl = QVBoxLayout(pg)
        hb = QHBoxLayout()
        hb.addWidget(QLabel("当前 R₂ 与极化基准下全部可见记录"))
        hb.addStretch(1)
        for text, fn in (("导出汇总…", self.export_summary), ("导出全档位 R₂ 扫描…", self.export_sweep)):
            bt = QPushButton(text)
            bt.setProperty("accent", "primary")
            bt.clicked.connect(fn)
            hb.addWidget(bt)
        gl.addLayout(hb)
        self.sum_cols = ["#", "名称", "Hz", "场强 MV/m", "状态", "过扣",
                         "Pr 原始", "Pr 扣除", "Ec 原始", "Ec 扣除", "P偏移 扣除", "E偏置 扣除",
                         "Q低场 原始", "Q低场 扣除", "Q正侧 原始", "Q正侧 扣除", "Q负侧 原始", "Q负侧 扣除",
                         "∫EdP 原始", "∫EdP 扣除", "诊断"]
        self.tbl_sum = new_table(self.sum_cols)
        gl.addWidget(self.tbl_sum)
        inner.addTab(pg, "全部汇总")
        # ---- 敏感性
        page = QWidget()
        sl = QVBoxLayout(page)
        sl.setContentsMargins(10, 8, 10, 8)
        sens_card, sens_lay = make_card((6, 4, 6, 6), 2)
        self.sfig = Figure(figsize=(11, 6))
        self.scanvas = Canvas(self.sfig)
        sens_lay.addWidget(make_toolbar(self.scanvas, self))
        sens_lay.addWidget(self.scanvas, 1)
        sl.addWidget(sens_card, 1)
        sens_tip = QLabel("横轴 R₂ 为对数轴；虚线为不扣除（R₂=∞），竖虚线为当前 R₂，红色底纹为面积<0 或 Pr 反号的过扣情景。"
                          "敏感性曲线用于判断结论在合理导电贡献范围内是否稳定，不能据此挑选“最漂亮”的 R₂。")
        sens_tip.setStyleSheet("color:#64748b;")
        sl.addWidget(sens_tip)
        self.tabs.addTab(page, "R₂ 敏感性曲线")
        # ---- Q33 与模型验证
        self.qtabs = QTabWidget()
        self.tabs.addTab(self.qtabs, "Q₃₃ 电致伸缩分析")
        self.qfit = QFitPage(self)
        self.qfit.sync_from_main()
        self.qtabs.addTab(self.qfit, "单样品拟合")
        self._build_validation_tab()
        self.qtabs.addTab(self.qfit.joint_page, "多样品联合回归")
        self.qtabs.currentChanged.connect(self._tab_changed)
        self.tabs.currentChanged.connect(self._tab_changed)

    # ---------------------------------------------------------- 过滤与选择
    def visible_idx(self):
        ch = self.cmb_ch.currentData() if hasattr(self, "cmb_ch") else "all"
        out = []
        for i, r in enumerate(self.recs):
            if self.chk_zero.isChecked() and r.is_zero_amp:
                continue
            if self.chk_bad.isChecked() and r.status != 0:
                continue
            if ch and ch != "all" and r.channel != ch:
                continue
            out.append(i)
        return out

    def current(self):
        i = self.cmb_rec.currentData()
        return None if i is None else (i, self.recs[i])

    def rebuild_combo(self, keep=None):
        keep = keep if keep is not None else self.cmb_rec.currentData()
        self._busy = True
        self.cmb_rec.clear()
        for i in self.visible_idx():
            r = self.recs[i]
            label = f"{i + 1:02d}  {r.name} ({r.e_amp:.0f} MV/m)"
            if Path(r.source or "").suffix.lower() == ".tfz":
                label = f"{i + 1:02d}  {r.freq_hz:g} Hz · {r.e_amp:g} MV/m · {r.timestamp[-8:]}  {r.name}"
            self.cmb_rec.addItem(label, i)
            self.cmb_rec.setItemData(self.cmb_rec.count()-1, f"{label}  状态 {r.status}  {r.note}", Qt.ItemDataRole.ToolTipRole)
        self.show_filtered.setVisible(self.cmb_rec.count() < len(self.recs))
        pos = self.cmb_rec.findData(keep)
        self.cmb_rec.setCurrentIndex(pos if pos >= 0 else (0 if self.cmb_rec.count() else -1))
        self._busy = False

    def _rec_changed(self, _):
        if not self._busy:
            self.refresh_all()

    def _show_all_records(self):
        widgets = (self.chk_zero, self.chk_bad, self.cmb_ch)
        for widget in widgets:
            widget.blockSignals(True)
        self.chk_zero.setChecked(False)
        self.chk_bad.setChecked(False)
        self.cmb_ch.setCurrentIndex(0)
        for widget in widgets:
            widget.blockSignals(False)
        self._filter_changed()
        self.statusBar().showMessage(f"已显示全部 {len(self.recs)} 条记录（含零幅值及状态非零记录）。")

    def _filter_changed(self):
        self.save_settings()
        self.rebuild_all()

    def _p0_top_changed(self, val: float):
        self.lbl_p0_mc.setText(f"({val * 10:g} mC/m²)")
        if hasattr(self, "qfit"):
            self.qfit.pm.blockSignals(True)
            self.qfit.pm.setValue(val)
            self.qfit.pm.blockSignals(False)
            self.qfit.lbl_pm_mc.setText(f"= {val * 10:g} mC/m²")
        self.set_opt(p0=val)

    def _apply_r2(self, text):
        try:
            r = C.parse_r2(text)
        except Exception:
            self.statusBar().showMessage(f"无法识别的 R₂ 值：{text}")
            self.cmb_r2.setEditText(C.r2_label(self.r2))
            return
        if r == self.r2:
            return
        self.r2 = r
        self._sync_slider()
        self.save_settings()
        self.refresh_all()

    def _sync_slider(self):
        if np.isfinite(self.r2):
            s = int(round((np.log10(self.r2) + 2) * 100))
            self.sld.blockSignals(True)
            self.sld.setValue(min(max(s, 0), 500))
            self.sld.blockSignals(False)

    def _slider(self, s):
        r = 10 ** (s / 100 - 2)
        self.cmb_r2.setEditText(f"{r:.3g}")
        self.r2 = float(f"{r:.3g}")
        self.save_settings()
        self.refresh_all()

    # ---------------------------------------------------------- 刷新
    def rebuild_all(self):
        self.rebuild_combo()
        self.populate_records()
        self._sync_slider()
        self.refresh_all()

    def refresh_all(self):
        if self._busy:
            return
        self.refresh_main()
        self.refresh_points()
        self.refresh_summary()
        self.refresh_sens()
        self.refresh_validation()
        if self.tabs.currentIndex() == 3 and self.qtabs.currentIndex() != 1:
            self.qfit.refresh()


    def _tab_changed(self, _):
        self._update_top_hint()
        self.refresh_sens()
        self.refresh_validation()
        if self.tabs.currentIndex() == 3 and self.qtabs.currentIndex() != 1:
            self.qfit.sync_from_main()
            self.qfit.refresh()

    def _update_top_hint(self):
        if not hasattr(self, "lbl_top_hint"):
            return
        if self.tabs.currentIndex() == 3 and self.qtabs.currentIndex() == 1:
            if self.val.use_ref:
                self.lbl_top_hint.setText("验证页已启用对照基准 (R₂=∞ · 原始位移)，独立于顶栏 R₂ 与低场 P₀")
                self.lbl_top_hint.setStyleSheet(
                    "background:#e8f3f8; color:#1d4658; border:1px solid #b5d3e0; border-radius:4px; padding:3px 8px; font-weight:600;")
            else:
                self.lbl_top_hint.setText("验证页当前跟随顶栏 R₂ 与 单样品拟合页位移漂移（独立于低场 P₀）")
                self.lbl_top_hint.setStyleSheet(
                    "background:#fff7ed; color:#9a3412; border:1px solid #fdba74; border-radius:4px; padding:3px 8px; font-weight:600;")
            self.lbl_top_hint.setVisible(True)
        else:
            self.lbl_top_hint.setVisible(False)

    def refresh_main(self):
        cur = self.current()
        self.fig.clear()
        self.tbl_res.clearContents()
        self.diag.setText("")
        if cur is None:
            self.info.setText("无记录。请拖入 .dat / .tfz 文件或在“内页”导入/手动新增。")
            self.canvas.draw_idle()
            return
        i, rec = cur
        raw = self.compute_cached(i, np.inf)
        cor = self.compute_cached(i, self.r2)
        p0_info = f"　P₀ = {self.opt.p0:g} μC/cm² ({self.opt.p0 * 10:g} mC/m²)" if self.opt.mode == "low_abs" else ""
        iz_info = "　[初始零场归零]" if (self.opt.init_zero and self.opt.mode != "bipolar") else ""
        ch_info = f"　[{rec.note}]" if rec.note else ""
        self.info.setText(
            f"<b>{rec.name}</b>{ch_info}　{rec.thickness_um:g} μm　{rec.area_mm2:g} mm²　｜　{rec.freq_hz:g} Hz　"
            f"{rec.e_amp:.1f} MV/m　状态 {rec.status}　R₂ = {C.r2_label(self.r2)} GΩ　极化基准：{C.MODES[self.opt.mode]}{p0_info}{iz_info}")
        is_abs = self.opt.mode == "low_abs"
        self.tbl_res.setHorizontalHeaderLabels([
            "情景", "Pr (μC/cm²)", "Ec (MV/m)", "P偏移 (μC/cm²)", "E偏置 (MV/m)",
            "Q低场(P₀约束)" if is_abs else "Q低场（整圈）",
            "Q正侧", "Q负侧", "Q联合(P₀约束)" if is_abs else "Q联合", "∫E dP (kJ/m³)", "首尾极化差"
        ])
        dg = self.diag_cached(i)
        if dg:
            self.diag.setText("<span style='color:#bc4617'><b>诊断：</b>" + "；".join(dg) + "</span>")
        else:
            self.diag.setText("<span style='color:#2a7a4b'>诊断：未发现异常</span>")
        self._draw_loops(rec, raw, cor)
        jr = self.joint_cached(np.inf) if rec.joint else None
        jc = self.joint_cached(self.r2) if rec.joint else None

        def qtxt(res, side):
            q = getattr(res, "q_" + side)
            ok = getattr(res, "q_%s_ok" % side)
            s = fmt(q)
            if ok is False:
                s += " ✗"
            elif ok is True:
                s += " ✓"
            return s
        for row, (lab, res, jq) in enumerate((("原始", raw, jr), (f"假设扣除 R₂={C.r2_label(self.r2)}", cor, jc))):
            q_low = res.q_con if is_abs else res.q_full
            q_jnt = (jq.q_con if is_abs else jq.q) if jq else None
            vals = [lab, fmt(res.pr), fmt(res.ec), fmt(res.p_offset), fmt(res.e_bias), fmt(q_low),
                    qtxt(res, "pos"), qtxt(res, "neg"), fmt(q_jnt) if q_jnt is not None else "—", fmt(res.area),
                    fmt(res.closure * 100, 3) + "%" if np.isfinite(res.closure) else "—"]
            for c, s in enumerate(vals):
                self.tbl_res.setItem(row, c, ro_item(s, right=c > 0))

    def _draw_loops(self, rec, raw, cor):
        ea = rec.e_amp if np.isfinite(rec.e_amp) and rec.e_amp > 0 else float(np.max(np.abs(raw.e)))
        e = raw.e
        is_abs = self.opt.mode == "low_abs"
        ylab = "P = P0 + ΔP (μC/cm²)" if is_abs else ("ΔP (μC/cm²)" if self.opt.mode == "low_inc" else "P (μC/cm²)")
        for k, m in enumerate((1.05 * ea, 0.12 * ea)):
            ax = self.fig.add_subplot(1, 2, k + 1)
            mask = np.abs(e) <= m
            x = np.where(mask, e, np.nan)
            vals = []
            for y, col, lw, lab in ((raw.p_raw, RAW_COL, 3, "原始"),
                                    (cor.p_corr, COR_COL, 2, f"扣除 R2={C.r2_label(self.r2)} GΩ")):
                yy = np.where(mask, y, np.nan)
                vals.append(yy[np.isfinite(yy)])
                ax.plot(x, yy, c=col, lw=lw, label=lab)
            if is_abs:
                ax.axhline(self.opt.p0, c="#2a7a4b", ls="--", lw=1.0, label=f"P0={self.opt.p0:g}")
                vals.append(np.array([self.opt.p0]))
            allv = np.concatenate(vals) if mask.any() else np.array([0.0])
            lo, hi = float(allv.min()), float(allv.max())
            pad = 0.1 * (hi - lo or 1.0)
            ax.set_xlim(-m, m)
            ax.set_ylim(lo - pad, hi + pad)
            if not is_abs:
                ax.axhline(0, c="#8fa5ad", lw=0.8)
            ax.axvline(0, c="#8fa5ad", lw=0.8)
            style_axes(ax)
            ax.set_xlabel("E (MV/m)")
            ax.set_ylabel(ylab)
            ax.set_title("整圈" if k == 0 else "近零电场放大")
            if k == 0:
                ax.legend(fontsize=8, loc="upper left")
        self.fig.tight_layout()
        self.canvas.draw_idle()

    def refresh_points(self):
        cur = self.current()
        t = self.tbl_pts
        t.setUpdatesEnabled(False)
        t.setRowCount(0)
        if cur is None:
            self.lbl_pts.setText("")
            t.setUpdatesEnabled(True)
            return
        i, rec = cur
        res = self.compute_cached(i, self.r2)
        arr = C.point_table(rec, res)
        p0_s = f"　P₀ = {self.opt.p0:g} μC/cm²" if self.opt.mode == "low_abs" else ""
        self.lbl_pts.setText(f"{i + 1:02d} {rec.name}　R₂ = {C.r2_label(self.r2)} GΩ　极化基准：{C.MODES[self.opt.mode]}{p0_s}　共 {len(arr)} 点")
        t.setRowCount(len(arr))
        for r, row in enumerate(arr):
            for c, x in enumerate(row):
                t.setItem(r, c, ro_item(fmt(x, 7)))
        t.setUpdatesEnabled(True)

    def summary_rows(self):
        rows = []
        is_abs = self.opt.mode == "low_abs"
        for i in self.visible_idx():
            rec = self.recs[i]
            raw, cor = self.compute_cached(i, np.inf), self.compute_cached(i, self.r2)
            qr = raw.q_con if is_abs else raw.q_full
            qc = cor.q_con if is_abs else cor.q_full
            rows.append([i + 1, rec.name, rec.freq_hz, rec.e_amp, rec.status, "是" if C.overcorrect(cor, raw) else "",
                         raw.pr, cor.pr, raw.ec, cor.ec, cor.p_offset, cor.e_bias,
                         qr, qc, raw.q_pos, cor.q_pos, raw.q_neg, cor.q_neg, raw.area, cor.area,
                         "；".join(self.diag_cached(i))])
        return rows

    def refresh_summary(self):
        rows = self.summary_rows()
        t = self.tbl_sum
        t.setUpdatesEnabled(False)
        t.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, x in enumerate(row):
                t.setItem(r, c, ro_item(x if isinstance(x, str) else (str(x) if c in (0, 4) else fmt(x)),
                                        right=c not in (1, 5, 20)))
        t.setUpdatesEnabled(True)

    def refresh_sens(self):
        if self.tabs.currentIndex() != 2:
            return
        self.sfig.clear()
        cur = self.current()
        if cur is None:
            self.scanvas.draw_idle()
            return
        i, rec = cur
        grid = np.logspace(-2, 3, 26)
        raw = self.compute_cached(i, np.inf)
        rs = [self.compute_cached(i, float(g)) for g in grid]
        flags = [C.overcorrect(r, raw) for r in rs]
        edges = np.sqrt(grid[:-1] * grid[1:])
        edges = np.r_[grid[0] / (grid[1] / grid[0]) ** 0.5, edges, grid[-1] * (grid[1] / grid[0]) ** 0.5]
        is_abs = self.opt.mode == "low_abs"
        qkey = "q_con" if is_abs else "q_full"
        qlab = "整圈(P0约束)" if is_abs else "整圈"
        panels = [
            ("Pr (μC/cm²)", [("Pr", [r.pr for r in rs], raw.pr, COR_COL)]),
            ("Ec (MV/m)", [("Ec", [r.ec for r in rs], raw.ec, COR_COL)]),
            ("∫E dP (kJ/m³)", [("∫EdP", [r.area for r in rs], raw.area, COR_COL)]),
            ("Q (m⁴/C²)", [(qlab, [getattr(r, qkey) for r in rs], getattr(raw, qkey), COR_COL),
                           ("正侧", [r.q_pos for r in rs], raw.q_pos, RAW_COL),
                           ("负侧", [r.q_neg for r in rs], raw.q_neg, "#2a9d5b")]),
            ("Q 相对不扣除的变化 (%)", None),
            ("P 偏移 (μC/cm²) / E 偏置 (MV/m)", [("P偏移", [r.p_offset for r in rs], raw.p_offset, COR_COL),
                                                   ("E偏置", [r.e_bias for r in rs], raw.e_bias, RAW_COL)]),
        ]
        for k, (title, series) in enumerate(panels):
            ax = self.sfig.add_subplot(2, 3, k + 1)
            for j, f in enumerate(flags):
                if f:
                    ax.axvspan(edges[j], edges[j + 1], color="#f4b6a0", alpha=0.5, lw=0)
            if series is None:
                for nm, key, col in ((qlab, qkey, COR_COL), ("正侧", "q_pos", RAW_COL), ("负侧", "q_neg", "#2a9d5b")):
                    q0 = getattr(raw, key)
                    y = [(getattr(r, key) / q0 - 1) * 100 if np.isfinite(q0) and q0 else np.nan for r in rs]
                    ax.plot(grid, y, "-o", ms=3, c=col, label=nm)
                ax.axhline(0, c="#8fa5ad", lw=0.8)
            else:
                for nm, y, base, col in series:
                    ax.plot(grid, y, "-o", ms=3, c=col, label=nm)
                    if np.isfinite(base):
                        ax.axhline(base, c=col, ls="--", lw=0.9)
            if np.isfinite(self.r2):
                ax.axvline(self.r2, c="#555", ls=":", lw=1)
            ax.set_xscale("log")
            ax.set_xlabel("R2 (GΩ)")
            ax.set_title(title, fontsize=10)
            style_axes(ax)
            if series is None or len(series) > 1:
                ax.legend(fontsize=7)
        p0_t = f" (P0={self.opt.p0:g})" if is_abs else ""
        self.sfig.suptitle(f"{rec.name}  ·  极化基准：{C.MODES[self.opt.mode]}{p0_t}  ·  Q 方法：{C.METHODS[self.opt.method]}", fontsize=10)
        self.sfig.tight_layout()
        self.scanvas.draw_idle()

    # ---------------------------------------------------------- Q33 来源与模型验证页
    def _build_validation_tab(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(6)

        ctrl_card, ctrl_lay = make_card((10, 7, 10, 7), 5)
        # Row 1: 视图、极性、零点、对照基准
        r1 = QHBoxLayout()
        r1.addWidget(QLabel("图示视图"))
        self.cmb_val_view = QComboBox()
        for code, lab in (("both", "并排对比（Liu + Katsouras）"),
                          ("liu", "Liu 高场可逆区（原始 vs 居中）"),
                          ("kat", "Katsouras 全圈与残差")):
            self.cmb_val_view.addItem(lab, code)
        self.cmb_val_view.setCurrentIndex(max(0, self.cmb_val_view.findData(self.val.view)))
        r1.addWidget(self.cmb_val_view)

        r1.addWidget(QLabel("Liu极性"))
        self.cmb_val_pol = QComboBox()
        self.cmb_val_pol.addItem("正侧 (+D)", "pos")
        self.cmb_val_pol.addItem("负侧 (-D)", "neg")
        self.cmb_val_pol.setCurrentIndex(0 if self.val.liu_pol == "pos" else 1)
        r1.addWidget(self.cmb_val_pol)

        r1.addWidget(QLabel("Liu图示零点"))
        self.cmb_val_liud = QComboBox()
        self.cmb_val_liud.addItem("原始 D", False)
        self.cmb_val_liud.addItem("峰值居中 D", True)
        self.cmb_val_liud.setCurrentIndex(1 if self.val.liu_centered else 0)
        r1.addWidget(self.cmb_val_liud)

        r1.addWidget(QLabel("Katsouras零点(全圈)"))
        self.cmb_val_katd = QComboBox()
        self.cmb_val_katd.addItem("原始 D（默认）", False)
        self.cmb_val_katd.addItem("峰值居中 D", True)
        self.cmb_val_katd.setCurrentIndex(1 if self.val.kat_centered else 0)
        r1.addWidget(self.cmb_val_katd)

        self.chk_val_ref = QCheckBox("对照基准(R₂=∞, 原始位移)")
        self.chk_val_ref.setChecked(self.val.use_ref)
        self.chk_val_ref.setToolTip("勾选：以 R₂=∞、原始位移作验证基准（不改主界面保存设置）；取消勾选：跟随主界面 R₂ 与 单样品拟合页漂移设置")
        r1.addWidget(self.chk_val_ref)

        btn_scan = QPushButton("窗口扫描(50–90%)…")
        btn_scan.clicked.connect(self.open_window_scan)
        r1.addWidget(btn_scan)
        r1.addStretch(1)
        ctrl_lay.addLayout(r1)

        # Row 2: Liu 自选拟合区间（相对比例下限–上限% 或 自定义绝对 D² 区间）
        r1b = QHBoxLayout()
        r1b.addWidget(QLabel("Liu 拟合区间"))
        self.cmb_val_winmode = QComboBox()
        self.cmb_val_winmode.addItem("相对比例 (%)", False)
        self.cmb_val_winmode.addItem("自定义绝对 D²", True)
        self.cmb_val_winmode.setCurrentIndex(1 if self.val.liu_custom else 0)
        r1b.addWidget(self.cmb_val_winmode)

        r1b.addWidget(QLabel("比例"))
        self.spn_val_cut = dspin(10.0, 99.0, self.val.liu_cut * 100.0, 1, 5.0, " %")
        self.spn_val_cut.setFixedWidth(82)
        self.spn_val_hicut = dspin(11.0, 100.0, self.val.liu_hi_cut * 100.0, 1, 5.0, " %")
        self.spn_val_hicut.setFixedWidth(82)
        r1b.addWidget(self.spn_val_cut)
        r1b.addWidget(QLabel("～"))
        r1b.addWidget(self.spn_val_hicut)

        r1b.addWidget(make_vline())
        r1b.addWidget(QLabel("绝对 D² (μC/cm²)² 从"))
        self.spn_val_plo = dspin(0.0, 1e5, self.val.liu_plo, 2, 1.0, "")
        self.spn_val_plo.setFixedWidth(84)
        self.spn_val_phi = dspin(0.0, 1e5, self.val.liu_phi, 2, 1.0, "")
        self.spn_val_phi.setFixedWidth(84)
        r1b.addWidget(self.spn_val_plo)
        r1b.addWidget(QLabel("到"))
        r1b.addWidget(self.spn_val_phi)
        tip_kat = QLabel("　Katsouras 保持全圈全部有效点拟合")
        tip_kat.setStyleSheet("color:#64748b;")
        r1b.addWidget(tip_kat)
        r1b.addStretch(1)
        toggle = QCheckBox("显示验证判据")
        r1b.addWidget(toggle)
        ctrl_lay.addLayout(r1b)
        criteria = QWidget()
        line = QHBoxLayout(criteria)
        line.setContentsMargins(0,0,0,0)
        self.val_pts = QSpinBox()
        self.val_pts.setRange(2,200)
        self.val_pts.setValue(self.val.min_branch_pts)
        self.val_rmin = dspin(0,1,self.val.min_r2,3,0.01)
        self.val_delta = dspin(0,1000,100*self.val.max_dq,1,1," %")
        self.val_gap = dspin(0,1000,100*self.val.max_gap,1,1," %")
        for text, box in (("每支路点数 ≥",self.val_pts),("R² >",self.val_rmin),
                          ("斜率差 <",self.val_delta),("支路间距 <",self.val_gap)):
            line.addWidget(QLabel(text))
            line.addWidget(box)
            box.valueChanged.connect(self._val_changed)
        line.addStretch()
        ctrl_lay.addWidget(criteria)
        criteria.hide()
        toggle.toggled.connect(criteria.setVisible)
        self._sync_val_win_enabled()

        # Row 3: 手填验证输入（独立于低场 P0，不自动回填）
        r2 = QHBoxLayout()
        self.ed_val_p0 = QLineEdit(self.val.p0)
        self.ed_val_p0.setPlaceholderText("如 5.38125")
        self.ed_val_p0.setFixedWidth(88)
        self.lbl_val_p0_mc = QLabel()
        self.lbl_val_p0_mc.setStyleSheet("color:#2a7a4b; font-weight:600;")
        self.ed_val_eps = QLineEdit(self.val.eps_r)
        self.ed_val_eps.setPlaceholderText("如 11.677")
        self.ed_val_eps.setFixedWidth(76)
        self.ed_val_cvm = QLineEdit(self.val.cvm_d33)
        self.ed_val_cvm.setPlaceholderText("可选 pm/V")
        self.ed_val_cvm.setFixedWidth(86)
        self.ed_val_pzm = QLineEdit(self.val.pzm_d33)
        self.ed_val_pzm.setPlaceholderText("可选 pm/V")
        self.ed_val_pzm.setFixedWidth(86)
        self.ed_val_note = QLineEdit(self.val.note)
        self.ed_val_note.setPlaceholderText("跨轮次/状态备注（随报告导出）")

        lbl_p0_tag = QLabel("<b>D域 · R组 P₀</b> (μC/cm²)")
        lbl_p0_tag.setToolTip("电位移 D 域预测用 R 组初始极化（D₀ ≈ P₀），与顶栏低场模式 P₀ 相互独立")
        r2.addWidget(lbl_p0_tag)
        r2.addWidget(self.ed_val_p0)
        r2.addWidget(self.lbl_val_p0_mc)
        r2.addWidget(QLabel("CVM εr"))
        r2.addWidget(self.ed_val_eps)
        r2.addWidget(QLabel("CVM实测 d₃₃ (pm/V)"))
        r2.addWidget(self.ed_val_cvm)
        r2.addWidget(QLabel("PZM实测 d₃₃ (pm/V)"))
        r2.addWidget(self.ed_val_pzm)
        r2.addWidget(QLabel("备注"))
        r2.addWidget(self.ed_val_note, 1)
        btn_exp = QPushButton("导出验证报告(5表)…")
        btn_exp.setProperty("accent", "primary")
        btn_exp.clicked.connect(self.export_validation)
        r2.addWidget(btn_exp)
        ctrl_lay.addLayout(r2)
        lay.addWidget(ctrl_card)

        for w in (self.cmb_val_view, self.cmb_val_pol, self.cmb_val_liud, self.cmb_val_katd, self.cmb_val_winmode):
            w.currentIndexChanged.connect(self._val_changed)
        for sp in (self.spn_val_cut, self.spn_val_hicut, self.spn_val_plo, self.spn_val_phi):
            sp.valueChanged.connect(self._val_changed)
        self.chk_val_ref.toggled.connect(self._val_changed)
        for ed in (self.ed_val_p0, self.ed_val_eps, self.ed_val_cvm, self.ed_val_pzm, self.ed_val_note):
            ed.textChanged.connect(self._val_changed)

        meta_card, meta_lay = make_card((10, 5, 10, 5), 2)
        self.lbl_val_meta = QLabel()
        self.lbl_val_meta.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_val_meta.setWordWrap(True)
        meta_lay.addWidget(self.lbl_val_meta)
        lay.addWidget(meta_card)

        vsplit = QSplitter(Qt.Orientation.Vertical)
        vsplit.setChildrenCollapsible(False)

        vplot_card, vplot_lay = make_card((6, 4, 6, 6), 2)
        self.vfig = Figure(figsize=(11, 3.6))
        self.vcanvas = Canvas(self.vfig)
        vplot_lay.addWidget(make_toolbar(self.vcanvas, self))
        vplot_lay.addWidget(self.vcanvas, 1)
        vsplit.addWidget(vplot_card)

        self.val_cols = [
            "模型", "状态", "极性 / 基准", "Q₃₃ (m⁴/C²)", "拟合指标",
            "电致伸缩贡献", "额外耦合贡献", "总d₃₃",
            "CVM偏差", "CVM误差", "PZM偏差", "PZM误差",
        ]
        self.tbl_val = new_table(self.val_cols)
        self.tbl_val.setToolTip("电致伸缩贡献 d_ES、额外耦合贡献 d_c、总d₃₃、偏差单位均为 pm/V；误差单位为 %")
        self.tbl_val.setRowCount(4)
        self.tbl_val.setMinimumHeight(165)
        vsplit.addWidget(self.tbl_val)

        self.txt_val = QPlainTextEdit()
        self.txt_val.setReadOnly(True)
        self.txt_val.setStyleSheet("font-family: Consolas, 'Microsoft YaHei';")
        self.txt_val.setMinimumHeight(110)
        vsplit.addWidget(self.txt_val)
        vsplit.setStretchFactor(0, 5)
        vsplit.setStretchFactor(1, 3)
        vsplit.setStretchFactor(2, 3)
        vsplit.setSizes([275, 180, 165])
        lay.addWidget(vsplit, 1)

        self.qtabs.addTab(page, "模型对比与验证")

    def _val_parse(self, ed: QLineEdit):
        try:
            v = C.parse_opt_float(ed.text())
            ed.setStyleSheet("")
            return v, True
        except ValueError:
            ed.setStyleSheet("background:#fdecea; border-color:#dc2626;")
            return None, False

    def _sync_val_win_enabled(self):
        is_custom = bool(self.cmb_val_winmode.currentData())
        self.spn_val_cut.setEnabled(not is_custom)
        self.spn_val_hicut.setEnabled(not is_custom)
        self.spn_val_plo.setEnabled(is_custom)
        self.spn_val_phi.setEnabled(is_custom)

    def _val_changed(self, *_):
        if self._busy:
            return
        self._sync_val_win_enabled()
        self.val = ValConfig(
            min_branch_pts=self.val_pts.value(), min_r2=self.val_rmin.value(),
            max_dq=self.val_delta.value()/100, max_gap=self.val_gap.value()/100,
            view=self.cmb_val_view.currentData(),
            liu_pol=self.cmb_val_pol.currentData(),
            liu_centered=bool(self.cmb_val_liud.currentData()),
            liu_cut=self.spn_val_cut.value() / 100.0,
            liu_hi_cut=self.spn_val_hicut.value() / 100.0,
            liu_custom=bool(self.cmb_val_winmode.currentData()),
            liu_plo=self.spn_val_plo.value(),
            liu_phi=self.spn_val_phi.value(),
            kat_centered=bool(self.cmb_val_katd.currentData()),
            use_ref=self.chk_val_ref.isChecked(),
            p0=self.ed_val_p0.text().strip(),
            eps_r=self.ed_val_eps.text().strip(),
            cvm_d33=self.ed_val_cvm.text().strip(),
            pzm_d33=self.ed_val_pzm.text().strip(),
            note=self.ed_val_note.text().strip(),
        )
        self._update_top_hint()
        self.save_settings()
        self.refresh_validation()

    def _val_r2_drift(self):
        if self.val.use_ref:
            return float("inf"), "raw"
        return self.r2, self.opt.drift

    def validation_bundle(self):
        cur = self.current()
        if cur is None:
            return None
        i, rec = cur
        r2_u, dr_u = self._val_r2_drift()
        p0_v, p0_ok = self._val_parse(self.ed_val_p0)
        eps_v, _ = self._val_parse(self.ed_val_eps)
        cvm_v, _ = self._val_parse(self.ed_val_cvm)
        pzm_v, _ = self._val_parse(self.ed_val_pzm)
        if not p0_ok:
            self.lbl_val_p0_mc.setText("(格式有误)")
        elif p0_v is None:
            self.lbl_val_p0_mc.setText("(留空)")
        else:
            self.lbl_val_p0_mc.setText(f"({p0_v * 10:g} mC/m²)")
        return C.evaluate_validation(
            rec, r2=r2_u, drift=dr_u,
            liu_cut=self.val.liu_cut, liu_hi_cut=self.val.liu_hi_cut,
            liu_custom=self.val.liu_custom, liu_plo=self.val.liu_plo, liu_phi=self.val.liu_phi,
            liu_polarity=self.val.liu_pol,
            kat_centered=self.val.kat_centered,
            p0_uC=p0_v, eps_r=eps_v, cvm_d33=cvm_v, pzm_d33=pzm_v,
            note=self.val.note,
            min_branch_pts=self.val.min_branch_pts, min_r2=self.val.min_r2,
            max_dq=self.val.max_dq, max_gap=self.val.max_gap,
        )

    def refresh_validation(self):
        if not hasattr(self, "tbl_val"):
            return
        if self.tabs.currentIndex() != 3 or self.qtabs.currentIndex() != 1:
            return
        self.vfig.clear()
        self.tbl_val.clearContents()
        b = self.validation_bundle()
        if b is None:
            self.lbl_val_meta.setText("无记录。请拖入 .dat / .tfz 文件或在“内页”导入/手动新增。")
            self.txt_val.setPlainText("")
            self.vcanvas.draw_idle()
            return

        pol_cn = "正侧(+D)" if b.liu_polarity == "pos" else "负侧(-D)"
        p0_s = f"{b.p0_uC:g} μC/cm²" if b.p0_uC is not None else "未填"
        eps_s = f"{b.eps_r:g}" if b.eps_r is not None else "未填"
        cvm_s = f"{b.cvm_d33:g}" if b.cvm_d33 is not None else "未填"
        pzm_s = f"{b.pzm_d33:g}" if b.pzm_d33 is not None else "未填"
        ref_tag = "对照基准" if self.val.use_ref else "跟随主界面"
        # 正式误差排名仅统计 grade == "pass" 的模型，探索性(未通)与无效项不参与正式排名
        pass_pzm = [r for r in b.rows if r.grade == "pass" and np.isfinite(r.pzm_pct)]
        pass_cvm = [r for r in b.rows if r.grade == "pass" and np.isfinite(r.cvm_pct)]
        rank_s = ""
        if pass_pzm:
            best = min(pass_pzm, key=lambda r: r.pzm_pct)
            rank_s = f"　｜　<span style='color:#1e6f3d;'><b>正式通过项 PZM 最小误差：{best.model} ({best.pzm_pct:.2f}%)</b></span>"
        elif pass_cvm:
            best = min(pass_cvm, key=lambda r: r.cvm_pct)
            rank_s = f"　｜　<span style='color:#1e6f3d;'><b>正式通过项 CVM 最小误差：{best.model} ({best.cvm_pct:.2f}%)</b></span>"
        n_exp = sum(1 for r in b.rows if r.grade == "exploratory")
        exp_s = f"　<span style='color:#b45309;'>（含 {n_exp} 项探索性未通判据，不计入正式排名）</span>" if n_exp else ""
        self.lbl_val_meta.setText(
            f"<b>{b.rec_name}</b>　{b.thickness_um:g} μm · {b.area_mm2:g} mm² · {b.freq_hz:g} Hz · {b.e_amp:.1f} MV/m　｜　"
            f"<span style='color:#1d4658;'><b>{C.DOMAIN_NAME}</b> ({C.DOMAIN_FORMULA})</span>　｜　"
            f"[{ref_tag}] R₂={C.r2_label(b.r2)} GΩ · {C.DRIFTS.get(b.drift, b.drift)}　｜　"
            f"Liu：{pol_cn} {b.liu_window_label()} (峰值居中 c={b.liu_cen.peak_center_c:+.6f} μC/cm²)　｜　"
            f"手填：P₀={p0_s}, εr={eps_s}, CVM={cvm_s}, PZM={pzm_s} pm/V{rank_s}{exp_s}"
        )

        # 填充 4 行并排对照表（三色状态分级：pass=绿、exploratory=琥珀黄、invalid=红）
        grade_style = {
            "pass": ("#1e6f3d", "#e6f4ea", None),
            "exploratory": ("#92400e", "#fef3c7", "#fffbeb"),
            "invalid": ("#b91c1c", "#fdecea", "#fff5f5"),
        }
        bold_cols = {3, 7, 9, 11}
        self.tbl_val.setRowCount(len(b.rows))
        for r_i, row in enumerate(b.rows):
            g_fg, g_bg, row_bg = grade_style.get(row.grade, ("#334155", "#f1f5f9", None))
            vals = [
                row.model, row.grade_label, row.basis, fmt(row.q33, 6), row.fit_info,
                fmt(row.d_es, 5), fmt(row.d_c, 5), fmt(row.d_pred, 5),
                f"{row.cvm_diff:+.2f}" if np.isfinite(row.cvm_diff) else "—",
                f"{row.cvm_pct:.2f}%" if np.isfinite(row.cvm_pct) else "—",
                f"{row.pzm_diff:+.2f}" if np.isfinite(row.pzm_diff) else "—",
                f"{row.pzm_pct:.2f}%" if np.isfinite(row.pzm_pct) else "—",
            ]
            for c_i, s in enumerate(vals):
                if c_i == 1:
                    it = ro_item(s, right=False, bold=True, fg=g_fg, bg=g_bg)
                    it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                else:
                    fg = g_fg if (row.grade != "pass" and c_i in bold_cols) else None
                    it = ro_item(s, right=c_i not in (0, 1, 2, 4), bold=(c_i in bold_cols), fg=fg, bg=row_bg)
                self.tbl_val.setItem(r_i, c_i, it)

        self._draw_validation(b)

        # 详细信息：保留正负双极性明细 + Katsouras 详情 + 耦合贡献评估
        L = [f"[模型域定义] {C.DOMAIN_NAME}：{C.DOMAIN_FORMULA}（默认按电位移 D 域计算，未通过判据的 Liu 支路标记为「探索性(未通)」，数值保留供查看、不参与正式误差排名）"]
        for tag, lr in (("原始 D (c=0)", b.liu_raw), (f"峰值居中 D (c={b.liu_cen.offset_c:+.6f} μC/cm²)", b.liu_cen)):
            L.append(f"[Liu {tag}，区间 {lr.window_label()}]")
            for pol, nm in (("pos", "正侧(+D)"), ("neg", "负侧(-D)")):
                s = lr.side(pol)
                mark = "★采用" if pol == b.liu_polarity else "  对照"
                if "q_mean" in s:
                    L.append(
                        f"  {mark} {nm}: {s['status']} | D²={s['lo'] * 1e4:.2f}–{s['hi'] * 1e4:.2f} (μC/cm²)² | "
                        f"入峰 n={s['n_in']} Q={s['q_in']:.4f} R²={s['r2_in']:.4f} | "
                        f"离峰 n={s['n_out']} Q={s['q_out']:.4f} R²={s['r2_out']:.4f} | "
                        f"均线 Q={s['q_mean']:.4f} (R²={s['r2_mean']:.4f}), 间距={s['gap_nm']:.2f}nm ({s['rel_gap'] * 100:.2f}%), 斜率差={s['dq'] * 100:.2f}%"
                    )
                else:
                    L.append(f"  {mark} {nm}: {s.get('status', '无效')}")
        k = b.kat
        kb = f"峰值居中 D (c={k.offset_c:+.6f} μC/cm²)" if k.centered else "原始 D (c=0)"
        L.append(f"[Katsouras 全圈实测 D 输入 · {kb} · n={k.n_valid}，不宣称复现论文 D–E 经验模型]")
        if k.ok_a:
            L.append(f"  全圈纯电致伸缩基准: S0={k.s0_a:+.6f}, Q_A={k.q_a:.5f} m⁴/C², R²={k.r2_a:.5f}, RMSE={k.rmse_a_nm:.2f} nm")
        else:
            L.append(f"  全圈纯电致伸缩基准: 无效 ({k.note})")
        if k.ok_k:
            L.append(f"  Katsouras 联合模型: S0={k.s0_k:+.6f}, Q_K={k.q_k:.5f} m⁴/C², d_c={k.d_c:.5f} pm/V, R²={k.r2_k:.5f}, RMSE={k.rmse_k_nm:.2f} nm, cond={k.cond_k:.2f}")
            if k.ok_a:
                L.append(f"  耦合项贡献: Δd = d_c = {k.d_c:+.2f} pm/V; 全圈位移 RMSE {k.rmse_a_nm:.2f} → {k.rmse_k_nm:.2f} nm (Δ={k.rmse_k_nm - k.rmse_a_nm:+.2f} nm)")
        else:
            L.append(f"  Katsouras 联合模型: {k.note or '未拟合/秩亏'}")
        L.append("注：峰值居中 c 仅作数值中心化对比，不代表已消除真实内偏场；Liu 局部 Q 与全圈 d_c 不混加；R 组 P₀ 代替 Pr 为项目假设。")
        if b.note:
            L.append(f"状态备注：{b.note}")
        self.txt_val.setPlainText("\n".join(L))

    def _plot_liu_ax(self, ax, lr: C.LiuResult, title: str, sel_pol: str):
        D2 = lr.d_uC ** 2
        S_pct = lr.s_hf * 100.0
        ax.scatter(D2, S_pct, s=4, c="#cfd8dc", label="整圈数据")
        styles = {
            "pos": ("#f2a65a", COR_COL, "#a62b00", "正"),
            "neg": ("#8ec1de", RAW_COL, "#123b52", "负"),
        }
        for pol in ("pos", "neg"):
            s = lr.side(pol)
            c_in, c_out, c_m, nm = styles[pol]
            alpha = 1.0 if pol == sel_pol else 0.55
            lw = 2.0 if pol == sel_pol else 1.1
            if "idx_in" in s and len(s["idx_in"]):
                ax.scatter(D2[s["idx_in"]], S_pct[s["idx_in"]], s=10, c=c_in, alpha=alpha, label=f"{nm}入峰")
            if "idx_out" in s and len(s["idx_out"]):
                ax.scatter(D2[s["idx_out"]], S_pct[s["idx_out"]], s=10, c=c_out, alpha=alpha, label=f"{nm}离峰")
            if "g" in s and "fit_mean" in s:
                g_uC2 = s["g"] * 1e4
                qm, icm = s["fit_mean"]
                mark = "(通过)" if s.get("ok") else "(未通)"
                ax.plot(g_uC2, (qm * s["g"] + icm) * 100.0, c=c_m, lw=lw, alpha=alpha,
                        label=f"{nm}均线 Q={qm:.2f}{mark}")
        ax.set_xlabel("D² (μC²/cm⁴)")
        ax.set_ylabel("S (%)")
        ax.set_title(title, fontsize=9.5)
        style_axes(ax)
        ax.legend(fontsize=6.5, ncol=2)

    def _plot_kat_sd2_ax(self, ax, k: C.KatsourasResult):
        D2 = k.d_uC ** 2
        S_pct = k.s_hf * 100.0
        ax.scatter(D2, S_pct, s=5, c="#8fa5ad", label="实测 S–D²")
        if k.ok_a and k.s_pred_a is not None:
            o = np.argsort(D2)
            ax.plot(D2[o], k.s_pred_a[o] * 100.0, c=RAW_COL, lw=1.5, ls="--",
                    label=f"纯模型 Q_A={k.q_a:.2f}")
        if k.ok_k and k.s_pred_k is not None:
            ax.plot(D2, k.s_pred_k * 100.0, c=COR_COL, lw=1.4,
                    label=f"联合 Q_K={k.q_k:.2f}, dc={k.d_c:.2f}")
        ax.set_xlabel("D² (μC²/cm⁴)")
        ax.set_ylabel("S (%)")
        ax.set_title(f"Katsouras 全圈 ({'居中D' if k.centered else '原始D'})", fontsize=9.5)
        style_axes(ax)
        ax.legend(fontsize=7)

    def _plot_kat_resid_ax(self, ax, k: C.KatsourasResult):
        idx = np.arange(len(k.d_uC))
        if k.ok_a and k.resid_a_nm is not None:
            ax.plot(idx, k.resid_a_nm, c=RAW_COL, lw=1.1, ls="--", alpha=0.85,
                    label=f"纯模型 Q_A (RMSE={k.rmse_a_nm:.2f} nm)")
        if k.ok_k and k.resid_k_nm is not None:
            ax.plot(idx, k.resid_k_nm, c=COR_COL, lw=1.3,
                    label=f"联合 Q_K+dc (RMSE={k.rmse_k_nm:.2f} nm)")
        ax.axhline(0, c="#8fa5ad", lw=0.8)
        ax.set_xlabel("采样点序")
        ax.set_ylabel("位移残差 (nm)")
        ax.set_title("全圈位移残差对照", fontsize=9.5)
        style_axes(ax)
        ax.legend(fontsize=7)

    def _draw_validation(self, b: C.ValidationBundle):
        vw = self.val.view
        wl = b.liu_raw.window_label()
        if vw == "liu":
            ax1, ax2 = self.vfig.add_subplot(121), self.vfig.add_subplot(122)
            self._plot_liu_ax(ax1, b.liu_raw, f"Liu 原始 D ({wl})", b.liu_polarity)
            self._plot_liu_ax(ax2, b.liu_cen, f"Liu 峰值居中 D ({wl}, c={b.liu_cen.offset_c:+.4f})", b.liu_polarity)
        elif vw == "kat":
            ax1, ax2 = self.vfig.add_subplot(121), self.vfig.add_subplot(122)
            self._plot_kat_sd2_ax(ax1, b.kat)
            self._plot_kat_resid_ax(ax2, b.kat)
        else:
            ax1 = self.vfig.add_subplot(131)
            ax2 = self.vfig.add_subplot(132)
            ax3 = self.vfig.add_subplot(133)
            lr = b.liu_cen if self.val.liu_centered else b.liu_raw
            lt = f"Liu {'居中D' if self.val.liu_centered else '原始D'} ({wl})"
            self._plot_liu_ax(ax1, lr, lt, b.liu_polarity)
            self._plot_kat_sd2_ax(ax2, b.kat)
            self._plot_kat_resid_ax(ax3, b.kat)
        self.vfig.tight_layout()
        self.vcanvas.draw_idle()

    def open_window_scan(self):
        cur = self.current()
        if cur is None:
            return
        _, rec = cur
        r2_u, dr_u = self._val_r2_drift()
        rows = C.scan_liu_windows(
            rec, r2=r2_u, centered=self.val.liu_centered, drift=dr_u,
            min_branch_pts=self.val.min_branch_pts, min_r2=self.val.min_r2,
            max_dq=self.val.max_dq, max_gap=self.val.max_gap,
        )
        tag = "峰值居中D" if self.val.liu_centered else "原始D"
        dlg = WindowScanDialog(self, f"Liu 窗口扫描 (50–90%) · {rec.name} · {tag}", rows, self._export)
        dlg.exec()

    def export_validation(self):
        b = self.validation_bundle()
        if b is None:
            return
        EXPORT_DIR.mkdir(exist_ok=True)
        default = f"{b.rec_name}_Q33_validation.xlsx"
        path, sel = QFileDialog.getSaveFileName(self, "导出模型验证报告", str(EXPORT_DIR / default),
                                                "Excel (*.xlsx);;CSV (*.csv)")
        if not path:
            return
        p = Path(path)
        if p.suffix.lower() not in (".csv", ".xlsx"):
            p = p.with_suffix(".xlsx" if "xlsx" in sel else ".csv")
        try:
            if p.suffix.lower() == ".xlsx":
                C.write_validation_xlsx(p, b)
            else:
                h, rows = C.validation_export_rows(b)
                C.write_csv(p, h, rows)
            self.statusBar().showMessage(f"已导出模型验证报告：{p}")
        except Exception as ex:
            QMessageBox.warning(self, "导出失败", str(ex))

    def populate_records(self):
        t = self.tbl_rec
        self._busy = True
        t.setRowCount(len(self.recs))
        for i, r in enumerate(self.recs):
            cells = [ro_item(str(i + 1)), QTableWidgetItem(r.name), QTableWidgetItem(f"{r.thickness_um:g}"),
                     QTableWidgetItem(f"{r.area_mm2:g}"), QTableWidgetItem(f"{r.freq_hz:g}"),
                     ro_item(f"{r.amp_v:g}"), ro_item(f"{r.e_amp:.1f}"), ro_item(str(r.n)),
                     ro_item(str(r.status)), ro_item(r.timestamp), ro_item(Path(r.source).name)]
            for c, it in enumerate(cells):
                if c in (2, 3, 4):
                    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                t.setItem(i, c, it)
        vis = set(self.visible_idx())
        for i in range(len(self.recs)):
            t.setRowHidden(i, i not in vis)
        self._busy = False

    # ---------------------------------------------------------- 记录编辑与导入
    def _rec_edited(self, it):
        if self._busy:
            return
        i, c = it.row(), it.column()
        r = self.recs[i]
        txt = it.text().strip()
        try:
            if c == 1:
                r.name = txt or r.name
            elif c in (2, 3, 4):
                val = float(txt)
                if val <= 0:
                    raise ValueError
                if c == 2:
                    r.thickness_um = val
                elif c == 3:
                    r.area_mm2 = val
                else:
                    r.freq_hz = val
        except ValueError:
            self.statusBar().showMessage("输入无效，已还原。")
        self.save_records()
        self.populate_records()
        self.rebuild_combo()
        self.refresh_all()

    def _rec_dbl(self, row, col):
        if col == 0 and row in self.visible_idx():
            self.cmb_rec.setCurrentIndex(self.cmb_rec.findData(row))
            self.tabs.setCurrentIndex(0)

    def import_dialog(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "选择 .dat / .tfz 文件", str(APP_DIR.parent), "aixPlorer 数据 (*.dat *.tfz *.txt);;所有文件 (*)")
        if paths:
            self.import_files(paths)

    def import_files(self, paths):
        have = {r.key() for r in self.recs}
        added = skipped = flagged = 0
        first = None
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            for p in paths:
                try:
                    new = C.parse_tfz(p) if Path(p).suffix.lower() == ".tfz" else C.parse_dat(p)
                except Exception as ex:
                    QMessageBox.warning(self, "解析失败", f"{p}\n{ex}")
                    continue
                if not new:
                    QMessageBox.information(self, "未找到数据", f"{Path(p).name} 中没有含 Time/V+/P1 列的表。\n可用“手动新增”粘贴数据。")
                for r in new:
                    if r.key() in have:
                        skipped += 1
                        continue
                    have.add(r.key())
                    self.recs.append(r)
                    first = len(self.recs) - 1 if first is None else first
                    flagged += int(r.status != 0)
                    added += 1
        finally:
            QApplication.restoreOverrideCursor()
        if added:
            self.save_records()
        fresh = [i for i in self.visible_idx() if first is not None and i >= first]
        hidden = added - len(fresh)
        self.rebuild_combo(fresh[0] if fresh else None)
        self.populate_records()
        self.refresh_all()
        notice = f" 其中 {flagged} 条仪器状态非零，可勾选「隐藏状态≠0」筛选。" if flagged else ""
        if hidden:
            notice += f" 新记录中 {hidden} 条被筛选隐藏，可点击「显示全部记录」。"
        self.statusBar().showMessage(f"导入 {added} 条，可见 {len(fresh)} 条，跳过重复 {skipped} 条。" + notice)

    def add_manual(self):
        dlg = ManualDialog(self, len(self.recs) + 1)
        while dlg.exec():
            try:
                rec = dlg.record()
            except Exception as ex:
                QMessageBox.warning(self, "数据有误", str(ex))
                continue
            self.recs.append(rec)
            self.save_records()
            self.rebuild_combo(len(self.recs) - 1)
            self.populate_records()
            self.refresh_all()
            break

    def delete_selected(self):
        rows = sorted({ix.row() for ix in self.tbl_rec.selectionModel().selectedRows()}, reverse=True)
        if not rows:
            return
        if QMessageBox.question(self, "删除", f"删除选中的 {len(rows)} 条记录？") != QMessageBox.StandardButton.Yes:
            return
        for r in rows:
            del self.recs[r]
        self.save_records()
        self.rebuild_all()

    def clear_all(self):
        if self.recs and QMessageBox.question(self, "清空", "清空全部记录？") == QMessageBox.StandardButton.Yes:
            self.recs.clear()
            self.save_records()
            self.rebuild_all()

    # ---------------------------------------------------------- 导出
    def _export(self, header, rows, default):
        EXPORT_DIR.mkdir(exist_ok=True)
        path, sel = QFileDialog.getSaveFileName(self, "导出", str(EXPORT_DIR / default), "Excel (*.xlsx);;CSV (*.csv)")
        if not path:
            return
        p = Path(path)
        if p.suffix.lower() not in (".csv", ".xlsx"):
            p = p.with_suffix(".xlsx" if "xlsx" in sel else ".csv")
        try:
            (C.write_xlsx if p.suffix.lower() == ".xlsx" else C.write_csv)(p, header, rows)
            self.statusBar().showMessage(f"已导出 {p}")
        except Exception as ex:
            QMessageBox.warning(self, "导出失败", str(ex))

    def export_points(self):
        cur = self.current()
        if cur is None:
            return
        i, rec = cur
        arr = C.point_table(rec, self.compute_cached(i, self.r2))
        self._export(C.POINT_COLS, arr.tolist(), f"{rec.name}_R2-{C.r2_label(self.r2)}.xlsx")

    def export_summary(self):
        self._export(self.sum_cols, self.summary_rows(), f"summary_R2-{C.r2_label(self.r2)}.xlsx")

    def export_sweep(self):
        scen = list(C.PRESET_R2)
        if self.r2 not in scen:
            scen.append(self.r2)
        is_abs = self.opt.mode == "low_abs"
        header = ["#", "名称", "Hz", "场强MV/m", "极化基准", "P0_uCcm2", "R2_GOhm", "过扣", "Pr_uCcm2", "Ec_MVm", "P偏移", "E偏置",
                  "Q整圈(P0约束)" if is_abs else "Q整圈", "Q正侧", "Q负侧",
                  "Q联合(P0约束)" if is_abs else "Q联合(仅勾选记录)", "intEdP_kJm3"]
        rows = []
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            for i in self.visible_idx():
                rec = self.recs[i]
                raw = self.compute_cached(i, np.inf)
                for r2 in scen:
                    res = self.compute_cached(i, r2)
                    jq = self.joint_cached(r2) if rec.joint else None
                    ql = res.q_con if is_abs else res.q_full
                    qj = (jq.q_con if is_abs else jq.q) if jq else float("nan")
                    rows.append([i + 1, rec.name, rec.freq_hz, rec.e_amp, C.MODES[self.opt.mode],
                                 self.opt.p0 if is_abs else float("nan"), C.r2_label(r2),
                                 "是" if C.overcorrect(res, raw) else "", res.pr, res.ec, res.p_offset, res.e_bias,
                                 ql, res.q_pos, res.q_neg, qj, res.area])
        finally:
            QApplication.restoreOverrideCursor()
        self._export(header, rows, "R2_sweep.xlsx")

    # ---------------------------------------------------------- 拖放
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.import_files(paths)
            self.tabs.setCurrentIndex(0)


def main():
    DATA_DIR.mkdir(exist_ok=True)

    def hook(et, ev, tb):
        msg = "".join(traceback.format_exception(et, ev, tb))
        (DATA_DIR / "error.log").write_text(msg, encoding="utf-8")
        QMessageBox.critical(None, "程序错误", msg[-1500:])

    sys.excepthook = hook
    app = QApplication(sys.argv)
    app.setFont(QFont("Microsoft YaHei", 9))
    app.setStyleSheet(APP_QSS)
    w = MainWindow()
    w.show()
    for a in sys.argv[1:]:
        if Path(a).suffix.lower() in (".dat", ".txt", ".tfz"):
            w.import_files([a])
    sys.exit(app.exec())


if __name__ == "__main__":
    main()

