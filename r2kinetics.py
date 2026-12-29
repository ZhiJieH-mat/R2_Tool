"""Switching kinetics workspace: KAI (Hu 2014 / Wang 2025), NLS (Jo 2007), and Merz (1954)."""
from __future__ import annotations

import csv
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6 import QtWidgets as W
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure

import r2units as U
from core.models import kinetics as K
from io_layer.parsers import load_any_file

YES, NO = Qt.CheckState.Checked, Qt.CheckState.Unchecked
EDIT_BG = QBrush(QColor("#f0f7ff"))
WARN_BG = QBrush(QColor("#fffbeb"))


def fit_group(t,y,linear,sat,nls):
    ts,ys=t*.001,y*.01
    r=K.fit_nls_si(ts,ys) if nls else K.fit_kai_si(ts,ys,linear,sat*.01)
    return dict(A=r['A_cm2']*100, t0_ms=r['t0_s']*1000, n=r['n'], w=r["w"],
                t50_ms=r['t50_s']*1000,t90_ms=r['t90_s']*1000,t95_ms=r['t95_s']*1000,
                R2=r['R2'], RMSE=r['RMSE_cm2']*100,linear_R2=r['linear_R2'],
                quality=r['quality'],used=r['used'])

def _edge_note(t_ms: float, risetime_ms: float) -> str:
    notes = []
    if np.isfinite(risetime_ms) and np.isfinite(t_ms) and t_ms > 0 and risetime_ms > 0.5 * t_ms:
        notes.append(f"前沿占比 {risetime_ms/t_ms:.1%} (tr={risetime_ms*1000:.4g} μs / tw={t_ms*1000:.4g} μs)")
    return "、".join(notes)


def cell(value, edit=False, check=None, warn=False):
    item = W.QTableWidgetItem(f"{value:.10g}" if isinstance(value, float) else str(value))
    if not edit:
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
    else:
        item.setBackground(EDIT_BG)
    if warn and not edit:
        item.setBackground(WARN_BG)
    if check is not None:
        item.setCheckState(YES if check else NO)
    return item


class Kinetics(W.QWidget):
    def __init__(self):
        super().__init__()
        self.path = None
        box = W.QVBoxLayout(self)
        box.setContentsMargins(10, 8, 10, 8)
        box.setSpacing(6)

        ctrl_card = W.QFrame()
        ctrl_card.setProperty("card", True)
        ctrl_lay = W.QVBoxLayout(ctrl_card)
        ctrl_lay.setContentsMargins(10, 7, 10, 7)
        ctrl_lay.setSpacing(5)

        bar = W.QHBoxLayout()
        ctrl_lay.addLayout(bar)

        def button(name, fn, accent=""):
            b = W.QPushButton(name)
            if accent:
                b.setProperty("accent", accent)
            bar.addWidget(b)
            b.clicked.connect(fn)
            return b

        button("打开 TFP / CSV", self.pick, "primary")
        self.pm_paths = {}
        self.pm_button = button("用当前 PM 文件", self.from_pm)
        self.pm_button.setEnabled(False)
        self.pol = W.QComboBox()
        self.pol.addItems(["P−U", "−(N−D)", "双侧平均"])
        bar.addWidget(self.pol)
        self.pol.currentIndexChanged.connect(self.reload)
        self.method = W.QComboBox()
        self.method.addItems(["Hu / v9 · 非线性 KAI", "Wang · 线性化 KAI","NLS · 洛伦兹"])
        bar.addWidget(self.method)
        self.method.currentIndexChanged.connect(self.dirty)
        button("自动选择并拟合", self.auto)
        button("按勾选拟合", self.run, "primary")
        self.fitted=False
        bar.addStretch(1)

        bar = W.QHBoxLayout()
        ctrl_lay.addLayout(bar)
        bar.addWidget(W.QLabel("场强分档"))
        self.band = W.QComboBox()
        bar.addWidget(self.band)
        button("勾选该档全部", lambda: self.batch("add"))
        button("取消该档", lambda: self.batch("remove"))
        button("全选所有场强", lambda: self.batch("all"))
        bar.addStretch(1)
        box.addWidget(ctrl_card)

        self.note = W.QLabel("TFP 读取平台由实测沿估算。浅蓝列（✎）支持双击编辑；浅黄提示表示前沿占比超过脉宽的一半，不单独影响勾选。")
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color:#475569;")
        box.addWidget(self.note)

        vsplit = W.QSplitter(Qt.Orientation.Vertical)
        vsplit.setChildrenCollapsible(False)
        box.addWidget(vsplit, 1)

        split = W.QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        vsplit.addWidget(split)

        self.table = W.QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(["选 / #", "✎ 分档", "✎ 实测 E", "✎ t (ms)", "✎ ΔP", "筛选提示", "波形提示", "来源文件"])
        self.table.verticalHeader().hide()
        self.table.setAlternatingRowColors(True)
        self.table.itemChanged.connect(self.dirty)
        self.table.itemChanged.connect(self.bands)
        split.addWidget(self.table)

        panel = W.QFrame()
        panel.setProperty("card", True)
        layout = W.QVBoxLayout(panel)
        layout.setContentsMargins(6, 4, 6, 6)
        layout.setSpacing(2)
        split.addWidget(panel)
        self.fig = Figure(figsize=(6, 3), layout="constrained")
        self.canvas = FigureCanvasQTAgg(self.fig)
        tb_row = W.QHBoxLayout()
        tb_row.addWidget(NavigationToolbar2QT(self.canvas, self))
        layout.addLayout(tb_row)
        layout.addWidget(self.canvas, 1)
        split.setSizes([430, 680])

        self.fields = W.QTableWidget(0, 13)
        self.fields.setHorizontalHeaderLabels(["Merz / 档", "✎ 指定 A", "E 中位", "点数", "拟合 A", "t₀ ms", "n", "t50 ms", "t90 ms", "t95 ms", "R²", "RMSE", "质量"])
        self.fields.verticalHeader().hide()
        self.fields.setAlternatingRowColors(True)
        self.fields.setToolTip("自动 Merz 要求 t0 在采样区内、覆盖 t95 且最大响应达到 95% A、0.08<n<8、R²≥0.90、组内场强跨度≤10%。手动勾选可复核。")
        self.table.setToolTip("TFP 按标称场分档，实测 E 取平台中位。用 20%–80% 两沿线性外推估计平台宽度。自动排除过冲>10%、平台场偏差>10%、背景宽度差>15% 或幅值差>10% 及状态异常点。")
        self.fields.itemChanged.connect(self.dirty)
        vsplit.addWidget(self.fields)
        vsplit.setSizes([430, 190])

        self.result = W.QLabel("先打开数据。可编辑浅蓝列（分档、E、脉宽、ΔP、指定 A）。Wang 模式可逐档指定饱和值 A，留空由非线性拟合估计。")
        self.result.setWordWrap(True)
        self.result.setStyleSheet("background:#edf5f7;color:#19394b;border:1px solid #d0e2e8;border-radius:5px;padding:7px 10px;")
        box.addWidget(self.result)

    def dirty(self, *_):
        self.fitted=False
        self.m = {}
        self.result.setText("选择或数据已变化，请按勾选拟合。")
        self.fig.clear()
        self.canvas.draw_idle()

    def from_pm(self):
        self.use_pm(self.current_pm())

    def use_pm(self,records):
        if not records: return
        self.pm_data=records
        self.path=records[0].source
        self.extra=[]
        self.reload()

    def pick(self):
        p, _ = W.QFileDialog.getOpenFileNames(self, "选择同一样品、相同条件的文件（可多选）", "", "动力学 (*.tfp *.csv)")
        if p:
            self.pm_data=[]
            self.path, *self.extra = p
            self.reload()

    def reload(self, *_):
        if not self.path:
            return
        self.dirty()
        self.fields.setRowCount(0)
        self.table.setRowCount(0)
        try:
            self.band.clear()
            paths = [self.path, *getattr(self, "extra", [])]
            if len({Path(x).suffix.lower() for x in paths}) != 1:
                raise ValueError("请分开导入 TFP 和 CSV")
            if getattr(self,"pm_data",[]):
                data=K.extract_kinetics_points_si(self.pm_data,self.pol.currentIndex())
            else:
                batches=[load_any_file(x) for x in paths]
                self.pm_data=[d for b in batches for d in b.pm]
                data=K.extract_kinetics_points_si(self.pm_data,self.pol.currentIndex()) if self.pm_data else [d for b in batches for d in b.kinetics]
            if not data: raise ValueError("请选择 XUNDP 或动力学 CSV")
            if self.pm_data and hasattr(self,"register"):
                self.register(self.pm_data)
            self.sources=[pt.source for pt in data]
            self.pol.setEnabled(bool(self.pm_data))
            self.note.setText(f"{len(paths)} 个文件  ·  " + Path(self.path).name + "  ·  E (MV/m)，ΔP (μC/cm²)。自动筛选要求分档、场强、脉宽和 ΔP 均为有限正值且无筛选提示。浅黄仅提示前沿占比高。")
            self.table.blockSignals(True)
            self.table.setRowCount(len(data))
            for i, pt in enumerate(data):
                vals = [pt.index, pt.group_vm/1e6, pt.e_vm/1e6, pt.t_s*1000, pt.psw_cm2*100, pt.flag, _edge_note(pt.t_s*1000,pt.risetime_s*1000)]
                has_edge_warn = bool(vals[-1])
                for j, x in enumerate(vals):
                    self.table.setItem(i, j, cell(x, j in range(1, 5), False if j == 0 else None, warn=(has_edge_warn and j in (0, 6))))
                src_item = cell(Path(self.sources[i]).name)
                src_item.setToolTip(self.sources[i])
                self.table.setItem(i, 7, src_item)
            self.bands()
            self.table.resizeColumnsToContents()
            self.auto()
        except Exception as err:
            self.result.setText(str(err))
        finally:
            self.table.blockSignals(False)

    def bands(self, item=None):
        if item is not None and item.column() != 1:
            return
        previous = self.band.currentData()
        counts = {}
        for i in range(self.table.rowCount()):
            try:
                g = float(self.table.item(i, 1).text())
            except ValueError:
                continue
            if np.isfinite(g) and g > 0:
                counts[g] = counts.get(g, 0) + 1
        self.band.clear()
        for g in sorted(counts):
            self.band.addItem(f"{g:g} MV/m · {counts[g]} 条", g)
        if previous in counts:
            self.band.setCurrentIndex(sorted(counts).index(previous))

    def batch(self, mode):
        group = self.band.currentData()
        if mode != "all" and group is None:
            return
        self.table.blockSignals(True)
        total = 0
        try:
            for i in range(self.table.rowCount()):
                box = self.table.item(i, 0)
                if mode != "all":
                    try:
                        g = float(self.table.item(i, 1).text())
                    except ValueError:
                        g = None
                if mode == "all" or g == group:
                    box.setCheckState(NO if mode == "remove" else YES)
                total += int(box.checkState() == YES)
        finally:
            self.table.blockSignals(False)
        self.dirty()
        self.result.setText(f"已勾选 {total} / {self.table.rowCount()} 条。批量勾选包含无效记录，点击「按勾选拟合」计算。")

    def auto(self):
        self.table.blockSignals(True)
        for i in range(self.table.rowCount()):
            try:
                g, e, t, y = [float(self.table.item(i, j).text()) for j in range(1, 5)]
                ok = np.isfinite([g, e, t, y]).all() and min(g, e, t, y) > 0 and not self.table.item(i, 5).text()
            except ValueError:
                ok = False
            self.table.item(i, 0).setCheckState(YES if ok else NO)
        self.table.blockSignals(False)
        self.calculate(True)

    def run(self):
        self.calculate(False)

    def calculate(self, auto):
        self.dirty()
        self.fields.blockSignals(True)
        try:
            self.fit(auto)
        except Exception as err:
            self.result.setText("拟合未完成  " + str(err))
        finally:
            self.fields.blockSignals(False)

    def fit(self, auto):
        groups = {}
        self.rows = []
        bad = []
        for i in range(self.table.rowCount()):
            a = [self.table.item(i, j).text() for j in range(7)]
            chosen = self.table.item(i, 0).checkState() == YES
            row = dict(zip(["index", "group", "E_MVm", "t_ms", "Psw", "flag", "sop_note"], a), selected=int(chosen), fit_used=0, source=Path(self.sources[i]).name)
            self.rows.append(row)
            if chosen:
                try:
                    g, e, t, y = map(float, a[1:5])
                except ValueError:
                    g = e = t = y = np.nan
                if not np.isfinite([g, e, t, y]).all() or min(g, e, t) <= 0:
                    row["quality"] = "无法计算，请检查分档、场强、时间和极化"
                    bad.append(str(i + 1))
                    continue
                groups.setdefault(g, []).append((e, t, y, row))
        warning = (f"保留勾选但无法计算 {len(bad)} 条（表格行 " + ", ".join(bad[:10]) + ("…" if len(bad) > 10 else "") + "）  ") if bad else ""
        if not groups:
            self.fields.setRowCount(0)
            raise ValueError(warning or "无选中点")
        old = {
            float(self.fields.item(i, 0).text()): (self.fields.item(i, 0).checkState() == YES, self.fields.item(i, 1).text())
            for i in range(self.fields.rowCount())
            if self.fields.item(i, 0) and self.fields.item(i, 1)
        }
        self.fields.setRowCount(0)
        self.fields.setRowCount(len(groups))
        axes = self.fig.subplots(1, 3 if self.method.currentIndex()==1 else 2)
        ax, bx = axes[0], axes[-1]
        linear = self.method.currentIndex() == 1
        nls=self.method.currentIndex()==2
        self.fields.horizontalHeaderItem(6).setText("w (ln τ)" if nls else "n")
        response=K.nls_response if nls else K.kai_response
        selected = []
        self.export_curves={}
        for i, (g, data) in enumerate(sorted(groups.items())):
            es, t, y, rows = zip(*data)
            E = float(np.median(es))
            t, y = np.array(t), np.array(y)
            on, aval = old.get(g, (None, ""))
            self.fields.setItem(i, 0, cell(g, check=False))
            self.fields.setItem(i, 1, cell(aval, True))
            try:
                sat = float(aval or 0) if linear else 0
                if sat < 0 or not np.isfinite(sat):
                    raise ValueError("A 应为正数")
                r = fit_group(t,y,linear,sat,nls)
            except ValueError as err:
                self.fields.setItem(i, 12, cell(str(err)))
                for row in rows:
                    row.update(quality=str(err))
                continue
            used = r.pop("used")
            if np.ptp(es) / E > 0.1:
                r["quality"] = "组内场强跨度>10%"
            include = r["quality"] == "通过" if auto or on is None else on
            self.fields.item(i, 0).setCheckState(YES if include else NO)
            if include:
                selected.append((E, r["t0_ms"]))
            for j, x in enumerate([E, int(used.sum()), *[r[k] for k in ("A", "t0_ms", "w" if nls else "n", "t50_ms", "t90_ms", "t95_ms", "R2", "RMSE", "quality")]], 2):
                self.fields.setItem(i, j, cell(x))
            A, t0, n = r["A"], r["t0_ms"], r["w" if nls else "n"]
            pred = response(t, A, t0, n)
            for k, row in enumerate(rows):
                row.update(r, fit_used=int(used[k]), pred=pred[k], residual=y[k] - pred[k], Merz_used=int(include), E_group=E, X1000_E=1000 / E, ln_t0=np.log(t0), A_input=aval if linear else "")
            grid = np.geomspace(min(t), max(t), 160)
            prefix=f"{['KAI','Wang','NLS'][self.method.currentIndex()]}_{E:g}MVm"
            if prefix+"_t" in self.export_curves:prefix+=f"_group{i+1}"
            self.export_curves[prefix+"_t"]=("ms",grid)
            self.export_curves[prefix+"_Psw"]=("μC/cm²",response(grid,A,t0,n))
            if linear:
                self.export_curves[prefix+"_ln_t"]=("1",np.log(grid))
                self.export_curves[prefix+"_linear"]=("1",n*np.log(grid/t0))
            line = ax.plot(grid, response(grid, A, t0, n), label=f"{E:.2f}")[0]
            ax.scatter(t[used], y[used], s=13, color=line.get_color())
            ax.scatter(t[~used], y[~used], marker="x", color="gray")
            if linear:
                lx = axes[1]
                lx.set(xlabel="ln(t / ms)", ylabel="ln[−ln(1−ΔP/A)]", title="Wang")
                lx.plot(np.log(grid), n * np.log(grid / t0), color=line.get_color())
                lx.scatter(np.log(t[used]), np.log(-np.log1p(-y[used] / A)), s=12, color=line.get_color())
            bx.scatter(1000 / E, np.log(t0), color=line.get_color() if include else "gray", marker="o" if include else "x")
        self.fields.resizeColumnsToContents()
        ax.set(xscale="log", xlabel="t (ms)", ylabel="ΔP (μC/cm²)")
        if ax.lines:
            ax.legend(fontsize=8, title="MV/m")
        bx.set(xlabel="1000/E (m/MV)", ylabel="ln(t0 / ms)", title="Merz")
        for a in (ax, bx):
            a.spines["top"].set_color("#e2e8f0")
            a.spines["right"].set_color("#e2e8f0")
            a.grid(alpha=0.25)
        self.m = {}
        try:
            if not selected:
                raise ValueError("无可用场强组，请检查各档质量")
            E, t = map(np.array, zip(*selected))
            m = self.m = K.fit_merz_si(E*1e6,t*.001)
            x = 1000 / E
            self.export_curves["Merz_1000_E"]=("m/GV",x)
            self.export_curves["Merz_ln_t0_fit"]=("1",m["slope"]*x+m["intercept"])
            bx.plot(x, m["slope"] * x + m["intercept"], color="#34495e")
            msg = f"Merz  ·  {len(E)} 档   Ea = {m['Ea_MVm']:.5g} MV/m   τ∞ = {m['t_inf_ms']:.5g} ms   R² = {m['R2']:.5f}"
            if m["Ea_MVm"] <= 0:
                msg += "   激活场非正，检查数据"
        except ValueError as err:
            msg = str(err)
        self.result.setText(warning + msg + "\n有效参数。Wang 排除非正值及饱和点，A 留空用非线性估值。自动 Merz 排除质量提示组。")
        self.canvas.draw_idle()
        self.fitted=True
        if hasattr(self,"audit"): self.audit()

    def export(self):
        p, _ = W.QFileDialog.getSaveFileName(self, "导出拟合明细", "KAI_Merz.csv", "CSV (*.csv)")
        if not p:
            return
        try:
            if Path(p).resolve() in {Path(x).resolve() for x in set(self.sources)}:
                raise ValueError("请选择不同于输入文件的路径")
            data = [dict(r, model=self.method.currentText(), signal=self.pol.currentText() if self.pol.isEnabled() else "CSV", **{"Merz_" + k: v for k, v in self.m.items()}) for r in self.rows]
            with open(p, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.DictWriter(f, list(dict.fromkeys(k for r in data for k in r)))
                w.writeheader()
                w.writerows(data)
        except Exception as err:
            W.QMessageBox.warning(self, "导出失败", str(err))
