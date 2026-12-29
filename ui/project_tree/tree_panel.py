"""Left-side project tree panel grouped by Sample -> PZM / PM / LM / CVM."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional, Tuple

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.diagnostics import diagnose_pzm_si
from state.project_store import ProjectStore
from ui.theme import TRAFFIC_COLORS


ROLE_KIND = Qt.ItemDataRole.UserRole + 1
ROLE_UID = Qt.ItemDataRole.UserRole + 2

_THREE_LOOP_CHANNELS = (
    ("P1", "P1 拼接闭合", "三回线仪器拼接闭合回线，仅作对照，禁止 R₂ 漏电扣除"),
    ("P2", "P2-Pulse1 (V+)", "三回线正向起始独立单圈 (V+)"),
    ("P3", "P3-Pulse3 (V-)", "三回线负向起始独立单圈 (V-)"),
)


def _ancestors(item: QTreeWidgetItem) -> list[QTreeWidgetItem]:
    out = []
    p = item.parent()
    while p is not None:
        out.append(p)
        p = p.parent()
    return out


def _sample_ancestor(item: QTreeWidgetItem) -> Optional[QTreeWidgetItem]:
    cur = item
    while cur is not None:
        if cur.data(0, ROLE_KIND) == "sample":
            return cur
        cur = cur.parent()
    return None


def _hide_empty_branches(node: QTreeWidgetItem) -> bool:
    """Recursively hide branch nodes whose leaf descendants are all hidden. Returns True if hidden."""
    if node.childCount() == 0:
        return node.isHidden()
    all_hidden = True
    for i in range(node.childCount()):
        if not _hide_empty_branches(node.child(i)):
            all_hidden = False
    node.setHidden(all_hidden)
    return all_hidden


class ProjectTreePanel(QWidget):
    """Sample-grouped project tree with traffic-light status, filters, and joint checkboxes."""

    record_selected = Signal(str, str)  # (kind, uid)
    joint_changed = Signal()
    export_requested = Signal(list,str)
    remove_requested = Signal(str, list)

    def __init__(self, store: ProjectStore, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.store = store
        self._building = False
        self._item_map: Dict[Tuple[str, str], QTreeWidgetItem] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(6)

        header = QLabel("项目数据树 (按样品分组)")
        header.setObjectName("CardTitle")
        root.addWidget(header)

        # Search + type filter
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("搜索样品 / 文件 / 记录...")
        self.search_edit.textChanged.connect(self._apply_filters)
        root.addWidget(self.search_edit)

        flt_row = QHBoxLayout()
        flt_row.setSpacing(4)
        self.kind_combo = QComboBox()
        self.kind_combo.addItems(["全部类型", "PZM", "PM", "LM", "CVM"])
        self.kind_combo.currentIndexChanged.connect(self._apply_filters)
        flt_row.addWidget(self.kind_combo, 1)

        self.hide_zero_chk = QCheckBox("隐藏 0 V")
        self.hide_zero_chk.setToolTip("仅隐藏电压幅值为零的 PZM 记录，不改变联合勾选")
        self.hide_zero_chk.toggled.connect(self._apply_filters)
        flt_row.addWidget(self.hide_zero_chk)
        root.addLayout(flt_row)

        # Action row
        act_row = QHBoxLayout()
        act_row.setSpacing(4)
        self.uncheck_hidden_btn = QPushButton("取消隐藏项的联合勾选")
        self.uncheck_hidden_btn.setToolTip("取消当前被筛选隐藏的 PZM 记录的联合勾选")
        self.uncheck_hidden_btn.clicked.connect(self.uncheck_hidden_joint)
        act_row.addWidget(self.uncheck_hidden_btn)
        root.addLayout(act_row)

        # Tree widget
        self.tree = QTreeWidget()
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        self.tree.setHeaderLabels(["记录 / 样品", "联合"])
        self.tree.setColumnWidth(0, 185)
        self.tree.setColumnWidth(1, 44)
        self.tree.setIndentation(14)
        self.tree.setSelectionMode(self.tree.SelectionMode.ExtendedSelection)
        self.tree.itemSelectionChanged.connect(self._on_selection_changed)
        self.tree.itemChanged.connect(self._on_item_changed)
        root.addWidget(self.tree, 1)

        self.delete_btn = QPushButton("删除所选记录或样品")
        self.delete_btn.setEnabled(False)
        self.delete_btn.clicked.connect(self._remove_selected)
        root.addWidget(self.delete_btn)
        self.summary_lbl = QLabel("共 0 条记录")
        self.summary_lbl.setStyleSheet("color:#64748b;font-size:8.5pt;")
        root.addWidget(self.summary_lbl)

    def refresh(self, select_uid: Optional[str] = None) -> None:
        """Rebuild the tree from ProjectStore."""
        self._building = True
        try:
            self.tree.clear()
            self._item_map.clear()
            groups = self.store.grouped_by_sample()
            total = 0
            for sid in sorted(groups.keys()):
                sample_node = QTreeWidgetItem([f"样品 {sid}", ""])
                sample_node.setData(0, ROLE_KIND, "sample")
                sample_node.setData(0, ROLE_UID, sid)
                self.tree.addTopLevelItem(sample_node)
                for kind in ("PZM", "PM", "LM", "CVM"):
                    items = groups[sid][kind]
                    if not items:
                        continue
                    files: Dict[str, list] = {}
                    for ds in items:
                        source = str(ds.source or "")
                        files.setdefault(source, []).append(ds)
                    for source, file_items in files.items():
                        filename = Path(source).name if source else "未命名来源"
                        cat_node = QTreeWidgetItem([f"{kind} ({len(file_items)})  {filename}", ""])
                        cat_node.setData(0,ROLE_KIND,"file")
                        cat_node.setToolTip(0, source or "未记录文件路径")
                        sample_node.addChild(cat_node)

                        use_3loop_subs = kind == "PZM" and any(
                            ds.channel in ("P1", "P2", "P3") for ds in file_items
                        )
                        sub_nodes: Dict[str, QTreeWidgetItem] = {}
                        if use_3loop_subs:
                            for ch_key, ch_title, ch_tip in _THREE_LOOP_CHANNELS:
                                ch_items = [ds for ds in file_items if ds.channel == ch_key]
                                if not ch_items:
                                    continue
                                sub = QTreeWidgetItem([f"{ch_title} ({len(ch_items)})", ""])
                                sub.setData(0,ROLE_KIND,"channel")
                                sub.setToolTip(0, ch_tip)
                                cat_node.addChild(sub)
                                sub_nodes[ch_key] = sub

                        for ds in file_items:
                            total += 1
                            dot = self._status_dot(kind, ds)
                            label = ds.name
                            if kind == "PM":
                                label += f"  #{ds.table_index}  {ds.amp_v:g} V"
                            elif use_3loop_subs:
                                label += f"  {ds.amp_v:g} V · {ds.freq_hz:g} Hz"
                            child = QTreeWidgetItem([f"{dot} {label}", ""])
                            child.setToolTip(0, f"{ds.source}  {ds.timestamp}")
                            child.setData(0, ROLE_KIND, kind)
                            child.setData(0, ROLE_UID, ds.uid)
                            if kind == "PZM":
                                child.setFlags(child.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                                rec = self.store.get_recipe(ds.uid)
                                child.setCheckState(
                                    1,
                                    Qt.CheckState.Checked if rec.joint_selected else Qt.CheckState.Unchecked,
                                )
                            parent_node = sub_nodes.get(ds.channel, cat_node) if use_3loop_subs else cat_node
                            parent_node.addChild(child)
                            self._item_map[(kind, ds.uid)] = child

            self.summary_lbl.setText(f"共 {total} 条记录 | 样品 {len(groups)} 组")
            self._apply_filters()

            if select_uid:
                for (kind, uid), item in self._item_map.items():
                    if uid == select_uid and not item.isHidden():
                        for anc in _ancestors(item):
                            anc.setExpanded(True)
                        self.tree.setCurrentItem(item)
                        self.tree.scrollToItem(item)
                        break
        finally:
            self._building = False
            self._update_actions()

    def _status_dot(self, kind: str, ds) -> str:
        if kind == "PZM":
            diag = diagnose_pzm_si(ds)
            return TRAFFIC_COLORS.get(diag.level, TRAFFIC_COLORS["amber"])[2]
        return TRAFFIC_COLORS["green"][2]

    def _apply_filters(self) -> None:
        query = self.search_edit.text().strip().lower()
        want_kind = self.kind_combo.currentText()
        hide_zero = self.hide_zero_chk.isChecked()

        for (kind, uid), item in self._item_map.items():
            visible = True
            if want_kind != "全部类型" and kind != want_kind:
                visible = False
            if visible and query:
                text = " ".join([item.text(0)] + [a.text(0) for a in _ancestors(item)]).lower()
                if query not in text:
                    visible = False
            if visible and hide_zero and kind == "PZM":
                ds = self.store.pzm.get(uid)
                if ds is not None and ds.is_zero_amp:
                    visible = False
            item.setHidden(not visible)
        for i in range(self.tree.topLevelItemCount()):
            _hide_empty_branches(self.tree.topLevelItem(i))
        self._update_actions()

    def _update_actions(self):
        items = list(self._item_map.values())
        hidden = sum(item.isHidden() for item in items)
        count = sum(item.isHidden() and item.checkState(1)==Qt.CheckState.Checked for item in items)
        self.uncheck_hidden_btn.setText(f"取消隐藏项的联合勾选（{count}）")
        self.uncheck_hidden_btn.setEnabled(count>0)
        self.summary_lbl.setText(f"显示 {len(items)-hidden}/{len(items)} 条 · 隐藏 {hidden} 条")
        selected = self.tree.selectedItems()
        self.delete_btn.setEnabled(bool(selected))
        kind=selected[0].data(0,ROLE_KIND) if selected else None
        self.delete_btn.setText({"sample":"删除整组样品","file":"移除整个文件","channel":"移除整个通道"}.get(kind,"删除所选记录"))

    def descendants(self,node):
        return [(kind,uid) for (kind,uid),item in self._item_map.items()
                if item is node or node in _ancestors(item)]

    def _menu(self,pos):
        from PySide6.QtWidgets import QMenu
        node=self.tree.itemAt(pos)
        if node is None:return
        if not node.isSelected():self.tree.setCurrentItem(node)
        records=list(dict.fromkeys(pair for item in self.tree.selectedItems() for pair in self.descendants(item)))
        if not records:return
        menu=QMenu(self)
        menu.addSection(f"共 {len(records)} 条（含隐藏项）")
        actions={menu.addAction(label):ext for label,ext in (
            ("导出 Origin Excel","xlsx"),("导出 Origin CSV","csv"),("导出标准 DAT","dat"))}
        menu.addSeparator()
        delete=menu.addAction("从项目移除…")
        act=menu.exec(self.tree.viewport().mapToGlobal(pos))
        if act==delete:self._remove_selected()
        elif act in actions:self.export_requested.emit(records,actions[act])

    def _remove_selected(self):
        selected=self.tree.selectedItems()
        if not selected:return
        node=selected[0]
        ids=list(dict.fromkeys(uid for item in selected for kind,uid in self.descendants(item)))
        if ids:self.remove_requested.emit(node.text(0) if len(selected)==1 else f"所选 {len(selected)} 项",ids)

    def uncheck_hidden_joint(self) -> int:
        """Uncheck joint flag for any PZM items currently hidden by filters."""
        changed = 0
        self._building = True
        try:
            for (kind, uid), item in self._item_map.items():
                if kind == "PZM" and item.isHidden():
                    if item.checkState(1) == Qt.CheckState.Checked:
                        item.setCheckState(1, Qt.CheckState.Unchecked)
                        self.store.set_joint_selected(uid, False, save=False)
                        changed += 1
        finally:
            self._building = False
        if changed:
            self.store.save_recipes()
            self.joint_changed.emit()
        self._update_actions()
        return changed

    def _on_selection_changed(self) -> None:
        if self._building:
            return
        self._update_actions()
        items = self.tree.selectedItems()
        if not items:
            return
        item = self.tree.currentItem() if self.tree.currentItem() in items else items[0]
        kind = item.data(0, ROLE_KIND)
        uid = item.data(0, ROLE_UID)
        if kind != "sample" and kind and uid:
            self.record_selected.emit(str(kind), str(uid))

    def _on_item_changed(self, item: QTreeWidgetItem, column: int) -> None:
        if self._building or column != 1:
            return
        kind = item.data(0, ROLE_KIND)
        uid = item.data(0, ROLE_UID)
        if kind == "PZM" and uid:
            checked = item.checkState(1) == Qt.CheckState.Checked
            self.store.set_joint_selected(str(uid), checked, save=True)
            self._update_actions()
            self.joint_changed.emit()
