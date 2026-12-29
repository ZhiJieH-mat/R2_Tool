import os
import sys
import tempfile
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox
from state.project_store import ProjectStore
from ui.main_window import MainWindow

app = QApplication([])
f = ROOT / "examples" / "Sample88" / "Sample88-High.csv"
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    w = MainWindow(data_dir=root, export_dir=root)
    w.show()
    w.import_file_direct(f)
    app.processEvents()
    legacy = ProjectStore(root, cache_records=True)
    legacy.add_pzm(next(iter(w.store.pzm.values())))
    legacy.save_records()
    cache = root / "open_records.json"
    original = cache.read_bytes()
    w.store.save_all()
    fresh = MainWindow(data_dir=root, export_dir=root)
    assert not fresh.store.pzm and not fresh._active_pzm_uid
    assert fresh.tree_panel.tree.topLevelItemCount() == 0
    assert fresh.pzm_ws._current_ds is None
    fresh.close()
    print("PASS empty startup with existing PZM cache")
    t = w.tree_panel
    a = next(iter(w.store.pzm.values()))
    w.store.add_pzm(replace(a, uid="zero", name="零幅", amp_v=0))
    w.store.add_pzm(replace(a, uid="other", sample_id="B", name="负幅", amp_v=-10))
    t.refresh()
    for item in t._item_map.values():
        item.setCheckState(1, Qt.Checked)
    t.hide_zero_chk.click()
    assert t._item_map["PZM", "zero"].isHidden()
    assert not t._item_map["PZM", "other"].isHidden()
    assert len(w.store.joint_pzm_datasets()) == 3
    t.uncheck_hidden_btn.click()
    assert {d.uid for d in w.store.joint_pzm_datasets()} == {a.uid, "other"}
    assert not t.uncheck_hidden_btn.isEnabled()
    t.search_edit.setText("样品 B")
    assert t._item_map["PZM", a.uid].isHidden()
    t.uncheck_hidden_btn.click()
    assert [d.uid for d in w.store.joint_pzm_datasets()] == ["other"]
    t.search_edit.clear()
    print("PASS filters", t.summary_lbl.text())
    p = w.pzm_ws
    for value in (1.234567, 32.1234):
        p.r2_input.setFocus()
        p.r2_input.selectAll()
        QTest.keyClicks(p.r2_input, str(value))
        QTest.keyClick(p.r2_input, Qt.Key_Return)
        assert w.store.settings["r2_gohm"] == value, (p.r2_input.text(), w.store.settings)
        w.strain_combo.setCurrentText("首尾线性去漂移")
        assert w.store.settings["strain_mode"] == "endpoint"
        assert p.r2_input.value() == value
    p.r2_slider.setValue(50)
    assert p.r2_input.value() == 5
    p.r2_reset.click()
    assert w.store.settings["r2_gohm"] == 0
    p.set_r2_locked(True, "P1")
    assert not p.r2_input.isEnabled() and not p.r2_reset.isEnabled()
    p.set_r2_locked(False)
    p.r2_input.setValue(2.34567)
    print("PASS manual slider and lock")
    t.tree.setCurrentItem(t._item_map["PZM", a.uid].parent().parent())
    assert t.delete_btn.isEnabled()
    with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
        t.delete_btn.click()
    assert len(w.store.pzm) == 3
    with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
        t.delete_btn.click()
    assert list(w.store.pzm) == ["other"] and p._current_ds is None
    t.tree.setCurrentItem(t._item_map["PZM", "other"])
    with patch("PySide6.QtWidgets.QInputDialog.getMultiLineText", return_value=("FM3\n高场后第4次\nFM3\nFM5", True)):
        w.add_rounds.click()
    assert w.store.tags["other"] == "FM3" and w.tag.count() == 7
    w.tag.lineEdit().setFocus()
    w.tag.lineEdit().selectAll()
    QTest.keyClicks(w.tag.lineEdit(), "FM123")
    assert w.tag.count() == 7
    QTest.keyClick(w.tag.lineEdit(), Qt.Key_Return)
    assert w.tag.count() == 8 and w.store.tags["other"] == "FM123"
    w.tag.setCurrentIndex(w.tag.findText("高场后第4次"))
    assert w.store.tags[w.selected_uid] == "高场后第4次"
    w.write_project(root / "sample.r2proj.json")
    child = MainWindow(project=root / "sample.r2proj.json")
    assert child.tag.currentText() == "高场后第4次" and child.tag.findText("FM5") >= 0
    assert child.tag.count() == 8
    print("PASS multiple custom rounds, duplicate removal, typed input, reload")
    assert child.pzm_ws.r2_input.value() == 2.34567
    assert list(child.store.pzm) == ["other"]
    with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
        t.delete_btn.click()
    assert not w.store.pzm and not w.store.recipes and f.is_file()
    assert not MainWindow(data_dir=root, export_dir=root).store.pzm
    assert original == cache.read_bytes()
    print("PASS delete, cancel, persistence, reopen, original cache unchanged")
    child.close()
    w.close()
