"""Main application window assembling ProjectTreePanel, context-aware top bar, and 5 workspaces."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict, Optional


def _app_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        p = Path(sys.executable).resolve().parent / "R2_Tool_files"
        p.mkdir(parents=True, exist_ok=True)
        return p
    return Path(__file__).resolve().parent.parent

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from io_layer import unit_converter as U
from state.project_store import ProjectStore
from ui.project_tree import ProjectTreePanel
from ui.theme import APP_QSS, configure_matplotlib_fonts, make_card
from ui.workspaces import (
    ElectrostrictionWorkspace,
    LMDataWorkspace,
    PMKineticsWorkspace,
    PZMWorkspace,
    ValidationWorkspace,
)


class ImportPreviewDialog(QDialog):
    """Import dialog with CSV geometry spinners."""

    def __init__(self, path: Path, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("导入数据设置")
        self.path = path

        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"<b>文件:</b> {path.name}"))

        form = QFormLayout()
        self.thick_spin = QDoubleSpinBox()
        self.thick_spin.setRange(0.01, 10000.0)
        self.thick_spin.setDecimals(3)
        self.thick_spin.setValue(8.0)
        self.thick_spin.setSuffix(" μm")
        form.addRow("样品厚度 (CSV 默认):", self.thick_spin)

        self.area_spin = QDoubleSpinBox()
        self.area_spin.setRange(0.001, 10000.0)
        self.area_spin.setDecimals(4)
        self.area_spin.setValue(7.069)
        self.area_spin.setSuffix(" mm²")
        form.addRow("电极面积 (CSV 默认):", self.area_spin)

        self.freq_spin = QDoubleSpinBox()
        self.freq_spin.setRange(0.01, 1e6)
        self.freq_spin.setDecimals(2)
        self.freq_spin.setValue(100.0)
        self.freq_spin.setSuffix(" Hz")
        form.addRow("测试频率 (CSV 默认):", self.freq_spin)
        lay.addLayout(form)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)


from ui.projects import Projects
from state import session

class ModeBox(QComboBox):
    """Display localized labels while retaining existing project keys."""
    def __init__(self, labels):
        super().__init__()
        for code,label in labels.items():
            self.addItem(label,code)

    def setCurrentText(self, value):
        idx = self.findData(value)
        if idx >= 0:
            self.setCurrentIndex(idx)
        else:
            super().setCurrentText(value)


class MainWindow(Projects,QMainWindow):
    """R2_Tool v2 4-layer modular MainWindow."""

    TAB_PZM = 0
    TAB_ES = 1
    TAB_VAL = 4
    TAB_PM = 2
    TAB_LM = 3

    def __init__(
        self,
        data_dir: Optional[str | Path] = None,
        export_dir: Optional[str | Path] = None,
        parent: Optional[QWidget] = None,
        project=None,
    ) -> None:
        super().__init__(parent)
        configure_matplotlib_fonts()
        self.setStyleSheet(APP_QSS)
        self.setWindowTitle("铁电压电解耦分析工作台")
        self.setAcceptDrops(True)
        area = self.screen().availableGeometry()
        self.resize(min(1320, area.width()-24), min(840, area.height()-64))

        base_dir = _app_base_dir()
        self.data_dir = Path(data_dir) if data_dir is not None else (base_dir / "data")
        self.export_dir = Path(export_dir) if export_dir is not None else (base_dir / "exports")

        self.store = ProjectStore(data_dir=self.data_dir)
        if project:
            self.store,ui=session.load(project)
        else:
            self.store.load_all()

        self._active_pzm_uid: Optional[str] = None
        self._active_pm_uid: Optional[str] = None
        self._active_lm_uid: Optional[str] = None
        self._dirty_tabs: Dict[int, bool] = {i: True for i in range(5)}

        self._build_ui()
        self.tree_panel.refresh()
        self._update_top_card_visibility(self.tabs.currentIndex())
        if project:
            self.project_path=str(project)
            self.setWindowTitle("铁电压电解耦分析工作台 · "+Path(project).name)
            self.restore(ui)

    def _build_ui(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(8, 8, 8, 8)
        outer.setSpacing(6)

        # Toolbar row
        bar = QHBoxLayout()
        self.import_btn = QPushButton("导入数据（PZM / PM / LM / CVM / CSV）")
        self.import_btn.setToolTip("PZM .tfz、PM .tfp、LM .tfl、CVM .tfc，以及 .dat、.txt、.csv")
        self.import_btn.setObjectName("PrimaryBtn")
        self.import_btn.clicked.connect(self._on_import_clicked)
        bar.addWidget(self.import_btn)


        self.status_lbl = QLabel("就绪 | 内部单位: 严格 SI")
        self.status_lbl.setStyleSheet("color:#475569;")
        bar.addWidget(self.status_lbl, 1)
        outer.addLayout(bar)

        # Main splitter: left ProjectTreePanel + right workspaces
        splitter = QSplitter(Qt.Orientation.Horizontal)

        self.tree_panel = ProjectTreePanel(self.store)
        self.tree_panel.setMinimumWidth(240)
        self.tree_panel.setMaximumWidth(340)
        self.tree_panel.record_selected.connect(self._on_record_selected)
        self.tree_panel.joint_changed.connect(self._on_joint_changed)
        self.tree_panel.remove_requested.connect(self._remove_records)
        splitter.addWidget(self.tree_panel)

        right = QWidget()
        r_lay = QVBoxLayout(right)
        r_lay.setContentsMargins(0, 0, 0, 0)
        r_lay.setSpacing(6)

        # Context-aware top card (hidden on PM and LM tabs)
        self.top_card, top_lay = make_card()
        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        top_row.addWidget(QLabel("极化基准:"))
        self.pref_combo = ModeBox({"low_abs":"低场绝对极化","low_inc":"低场增量","bipolar":"高场双极"})
        self.pref_combo.setCurrentText(str(self.store.settings.get("p_ref_mode", "low_abs")))
        self.pref_combo.currentTextChanged.connect(self._on_global_param_changed)
        top_row.addWidget(self.pref_combo)

        self.init_zero_chk = QCheckBox("起点归零")
        self.init_zero_chk.setChecked(bool(self.store.settings.get("init_zero", True)))
        self.init_zero_chk.toggled.connect(self._on_global_param_changed)
        top_row.addWidget(self.init_zero_chk)

        top_row.addWidget(QLabel("应变去漂移:"))
        self.strain_combo = ModeBox({"raw":"原始位移（不去漂移）","endpoint":"首尾线性去漂移","unified":"整圈统一漂移项"})
        self.strain_combo.setCurrentText(str(self.store.settings.get("strain_mode", "unified")))
        self.strain_combo.currentTextChanged.connect(self._on_global_param_changed)
        top_row.addWidget(self.strain_combo)
        top_row.addStretch(1)
        top_lay.addLayout(top_row)
        r_lay.addWidget(self.top_card)

        # Workspace tabs (lazy refresh via dirty flags)
        self.tabs = QTabWidget()
        self.pzm_ws = PZMWorkspace(self.store)
        self.es_ws = ElectrostrictionWorkspace(self.store)
        self.val_ws = ValidationWorkspace(self.store, export_dir=self.export_dir)
        self.pm_ws = PMKineticsWorkspace(self.store)
        self.lm_ws = LMDataWorkspace(self.store)

        self.setup_projects(bar)
        self.lm_tabs.currentChanged.connect(lambda i:self.select_scope(self._active_cvm_uid if i else self._active_lm_uid))
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.pzm_ws.r2_committed.connect(lambda _: self._mark_dirty(self.TAB_ES))
        self.pzm_ws.recipe_updated.connect(lambda: self._mark_dirty(self.TAB_ES))

        r_lay.addWidget(self.tabs, 1)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        outer.addWidget(splitter, 1)

    def _update_top_card_visibility(self, tab_index: int) -> None:
        # Context-aware: hide PZM preprocessing top_card on PM and LM workspaces
        self.top_card.setVisible(tab_index not in (self.TAB_PM, self.TAB_LM))

    def _mark_dirty(self, *tab_indices: int) -> None:
        for idx in tab_indices:
            self._dirty_tabs[idx] = True

    def _on_tab_changed(self, idx: int) -> None:
        uid={self.TAB_PZM:self._active_pzm_uid,self.TAB_ES:self._active_pzm_uid,
             self.TAB_PM:self._active_pm_uid,self.TAB_LM:self._active_cvm_uid if self.lm_tabs.currentIndex() else self._active_lm_uid}.get(idx)
        if uid: self.select_scope(uid)
        if idx==self.TAB_VAL:self._mark_dirty(idx)
        self._update_top_card_visibility(idx)
        self._refresh_tab_if_dirty(idx)

    def _refresh_tab_if_dirty(self, idx: int) -> None:
        if not self._dirty_tabs.get(idx, False):
            return
        self._dirty_tabs[idx] = False
        for page in self.pages.values(): page.refresh()
        if idx==self.TAB_VAL:self.val_ws._apply_inputs_and_redraw()
        if idx == self.TAB_PZM:
            ds = self.store.pzm.get(self._active_pzm_uid) if self._active_pzm_uid else None
            self.pzm_ws.sync_r2_from_settings()
            self.pzm_ws.render_dataset(ds)
        elif idx == self.TAB_ES:
            ds = self.store.pzm.get(self._active_pzm_uid) if self._active_pzm_uid else None
            self.es_ws.render_dataset(ds)
        elif idx == self.TAB_PM:
            ds = self.store.pm.get(self._active_pm_uid) if self._active_pm_uid else None
            self.pm_ws.render_pm(ds)
        elif idx == self.TAB_LM:
            ds = self.store.lm.get(self._active_lm_uid) if self._active_lm_uid else None
            self.lm_ws.render_lm(ds)

    def _on_global_param_changed(self) -> None:
        self.store.settings["p_ref_mode"] = self.pref_combo.currentData()
        self.store.settings["init_zero"] = self.init_zero_chk.isChecked()
        self.store.settings["strain_mode"] = self.strain_combo.currentData()
        session.log(self.store,"预处理",settings=dict(self.store.settings))
        self.store.save_settings()
        self._mark_dirty(self.TAB_PZM, self.TAB_ES, self.TAB_VAL)
        self._refresh_tab_if_dirty(self.tabs.currentIndex())

    def _on_record_selected(self, kind: str, uid: str) -> None:
        self.select_scope(uid)
        if kind == "PZM" and uid in self.store.pzm:
            self._active_pzm_uid = uid
            self.store.settings["active_uid"] = uid
            self._mark_dirty(self.TAB_PZM, self.TAB_ES, self.TAB_VAL)
            if self.tabs.currentIndex() not in (self.TAB_PZM, self.TAB_ES, self.TAB_VAL):
                self.tabs.setCurrentIndex(self.TAB_PZM)
            self._refresh_tab_if_dirty(self.tabs.currentIndex())
        elif kind == "PM" and uid in self.store.pm:
            self._active_pm_uid = uid
            self._mark_dirty(self.TAB_PM)
            self.tabs.setCurrentIndex(self.TAB_PM)
            self._refresh_tab_if_dirty(self.TAB_PM)
        elif kind == "LM" and uid in self.store.lm:
            self._active_lm_uid = uid
            self.lm_tabs.setCurrentIndex(0)
            self._mark_dirty(self.TAB_LM)
            self.tabs.setCurrentIndex(self.TAB_LM)
            self._refresh_tab_if_dirty(self.TAB_LM)
        elif kind == "CVM" and uid in self.store.cvm:
            self._active_cvm_uid=uid
            self.tabs.setCurrentIndex(self.TAB_LM)
            self.lm_tabs.setCurrentIndex(1)
            self.pages["CVM"].compute()
            ds = self.store.cvm[uid]
            self.select_scope(uid)
            self.status_lbl.setText(
                f"CVM {ds.name}: εr={ds.eps_r:.4f}, d₃₃={U.mV_to_pmV(ds.d33_av_mv):.2f} pm/V"
            )

    def _remove_records(self, label, ids):
        message = (f"从当前项目删除「{label}」共 {len(ids)} 条记录及其处理设置？\n"
                   "整组删除包括被筛选隐藏的记录。原始文件和独立动力学表保留。")
        if QMessageBox.question(self,"确认删除",message,
            QMessageBox.Yes | QMessageBox.No,QMessageBox.No) != QMessageBox.Yes:
            return
        removed = set(ids)
        for uid in ids:
            self.store.remove_record(uid)
            self.store.tags.pop(uid,None)
        for key in session.DATA:
            attr = "_active_"+key+"_uid"
            if getattr(self,attr,None) in removed:
                setattr(self,attr,None)
        if self.store.settings.get("active_uid") in removed:
            self.store.settings["active_uid"] = ""
        if self.selected_uid in removed:
            self.select_scope(None)
        session.log(self.store,"删除项目记录",label=label,uids=ids)
        self.tree_panel.refresh(select_uid=self.selected_uid)
        self._mark_dirty(*range(5))
        if self.tabs.currentIndex()==self.TAB_VAL:self._refresh_tab_if_dirty(self.TAB_VAL)
        for idx in (self.TAB_PZM,self.TAB_PM,self.TAB_LM,self.TAB_ES):
            self._refresh_tab_if_dirty(idx)
        try:
            self.store.save_all()
        except OSError as exc:
            QMessageBox.warning(self,"本地库保存失败",str(exc))
            return
        self.status_lbl.setText(f"已移除 {len(ids)} 条记录，原始文件未变。项目文件请按 Ctrl+S 保存。")

    def _on_joint_changed(self) -> None:
        self._mark_dirty(self.TAB_ES)
        if self.tabs.currentIndex() == self.TAB_ES:
            self._refresh_tab_if_dirty(self.TAB_ES)

    def import_file_direct(
        self,
        path: str | Path,
        *,
        thickness_m: float = 8e-6,
        area_m2: float = 7.069e-6,
        freq_hz: float = 100.0,
    ) -> int:
        batch = self.store.import_file(
            path, thickness_m=thickness_m, area_m2=area_m2, freq_hz=freq_hz, save=True
        )
        session.log(self.store,"导入",path=str(path))
        imported=batch.pzm or batch.pm or batch.lm or batch.cvm
        self.tree_panel.refresh(select_uid=imported[0].uid if imported else self.selected_uid)
        if imported:
            for key in session.DATA:
                if imported[0].uid in getattr(self.store,key):
                    self._on_record_selected(key.upper(),imported[0].uid)
                    break
        if batch.kinetics:
            self.kin.pm_data=[]
            self.kin.extra=[]
            self.kin.path=str(path)
            self.kin.reload()
            self.tabs.setCurrentIndex(self.TAB_PM)
            self.pm_tabs.setCurrentIndex(1)
        total = len(batch.pzm) + len(batch.pm) + len(batch.lm) + len(batch.cvm)+len(batch.kinetics)
        self.status_lbl.setText(f"已导入 {Path(path).name}: {total} 条记录")
        return total

    def _on_import_clicked(self) -> None:
        start_dir = str(self.store.settings.get("last_import_dir") or Path.home())
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "选择实验数据文件",
            start_dir,
            "所有支持的格式 (*.dat *.tfz *.tfp *.tfl *.tfc *.csv *.txt);;CVM 介电数据 (*.tfc *.dat *.txt);;所有文件 (*)",
        )
        if not path_str:
            return
        self._preview_import(Path(path_str))

    @staticmethod
    def _drop_paths(event):
        urls = event.mimeData().urls()
        paths = [Path(u.toLocalFile()) for u in urls if u.isLocalFile()]
        if len(paths) != len(urls) or any(
            p.suffix.lower() not in {".dat", ".tfz", ".tfp", ".tfl", ".tfc", ".csv", ".txt"}
            or not p.is_file() for p in paths
        ):
            return []
        return paths

    def dragEnterEvent(self, event):
        if self._drop_paths(event):
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
        else:
            event.ignore()

    def dropEvent(self, event):
        paths = self._drop_paths(event)
        if not paths:
            event.ignore()
            return
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()
        for path in paths:
            if not self._preview_import(path):
                break

    def _preview_import(self, p):

        dlg = ImportPreviewDialog(p, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        self.store.settings["last_import_dir"] = str(p.parent)
        self.store.save_settings()
        try:
            self.import_file_direct(
                p,
                thickness_m=float(U.um_to_m(dlg.thick_spin.value())),
                area_m2=float(U.mm2_to_m2(dlg.area_spin.value())),
                freq_hz=float(dlg.freq_spin.value()),
            )
        except Exception as exc:
            QMessageBox.warning(self, "导入失败", str(exc))
            return False
        return True

    def _on_export_templates_clicked(self) -> None:
        from io_layer.exporters.dat_templates import write_dat_templates
        default_dir = _app_base_dir() / "templates"
        folder = QFileDialog.getExistingDirectory(self, "选择导出标准 DAT 模板的文件夹", str(default_dir))
        if not folder:
            return
        files = write_dat_templates(folder)
        self.status_lbl.setText(f"已导出 {len(files)} 份标准 DAT 模板到 {folder}")
        QMessageBox.information(
            self,
            "模板导出成功",
            f"已生成 4 份标准 .dat 模板与使用说明：\n{folder}\n\n从 Excel/Origin 复制数据替换数字行后即可直接拖入导入。",
        )
