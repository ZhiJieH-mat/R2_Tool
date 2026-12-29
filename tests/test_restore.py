"""Isolated GUI and numerical regression using built-in synthetic Sample88 fixtures."""
import io
import os
import struct
import sys
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication
from io_layer.parsers.aix_binary import _stream
from io_layer.parsers.aix_dat import safe_lines
from ui.main_window import MainWindow


def boundaries(tmp: Path) -> None:
    def num(n):
        return struct.pack("<I", n)

    def string(k, v):
        return k + num(len(v) + 1) + v + b"\0"

    magic = b"AIX-TFA\0"

    def table(n):
        return (
            b"D" + magic + struct.pack("<4I", 1, 3, 1, 2)
            + string(b"C", b"SampleName: " + n)
            + b"A" + n[:1] * 24 + (b"R" + num(0)) * 3
            + string(b"N", b"x") + string(b"U", b"s") + b"B" + bytes(16)
        )

    raw = magic + struct.pack("<3I", 1, 0, 3) + string(b"T", b"Piezo") + table(b"a") + table(b"Sample-B") + table(b"c")
    _, tabs = _stream(io.BytesIO(raw), len(raw), None)
    assert [t.index for t in tabs] == [1, 2, 3]
    dat = tmp / "mixed.dat"
    dat.write_bytes(b"Table 1\nSampleName: Sample-B\nTime [s]\tbad\n1\tBAD\nTable 2\nSampleName: Sample-C\n")
    assert "1\tBAD" in list(safe_lines(dat))
    print("PASS all table names")


def workflow(tmp: Path) -> None:
    demo = ROOT / "examples" / "Sample88"
    w = MainWindow(data_dir=tmp, export_dir=tmp)
    w.show()
    app.processEvents()
    for name in ("Sample88-High.csv", "Sample88-LowA.csv", "Sample88-YDPU.dat", "Sample88-LM.dat", "Sample88-CVM.dat"):
        f = demo / name
        assert w.import_file_direct(f) > 0
        tree = w.tree_panel.tree
        selected = tree.currentItem()
        assert selected is not None and selected.parent().isExpanded()
        assert Path(selected.parent().toolTip(0)).name == f.name
    print("PASS focus latest file, including same sample and type")
    a, b = list(w.store.pzm)[:2]
    w._on_record_selected("PZM", a)
    w.strain_combo.setCurrentText("raw")
    w.pref_combo.setCurrentText("low_abs")
    w.store.set_joint_selected(b, True)
    w.pages["联合"].p0.setValue(5.6)
    for k in ["Liu", "峰值", "敏感性", "扫描", "联合"]:
        p = w.pages[k]
        p.compute()
        assert p.data
    r = w.pages["Liu"].data
    assert abs(r[0][2] + 2.42681) < 0.001 and abs(r[1][2] + 2.42681) < 0.001
    assert len(w.pages["扫描"].data) == 164
    assert abs(w.pages["联合"].data[0][5] + 2.4) < 0.001
    from r2core import write_validation_xlsx
    write_validation_xlsx(tmp / "model.xlsx", w.pages["Liu"].bundle)
    for typ in ["PM", "LM", "CVM"]:
        w._on_record_selected(typ, next(iter(getattr(w.store, typ.lower()))))
    assert len(w.pages["CVM"].data) == 21
    w.tag.setCurrentText("FM1")
    prev = w.val_ws.eps_spin.value()
    w.tag.setCurrentText("FM2")
    assert w.val_ws.eps_spin.value() == prev
    assert w.import_file_direct(demo / "Sample88-K.csv") == 95
    assert w.kin.fitted and w.kin.table.rowCount() == 95
    w.write_project(tmp / "test.r2proj.json")
    z = MainWindow(project=tmp / "test.r2proj.json")
    for attr in ["pzm", "pm", "lm", "cvm", "tags"]:
        assert list(getattr(z.store, attr)) == list(getattr(w.store, attr))
    assert z.kin.table.rowCount() == 95 and z.kin.fitted
    z.val_ws.export_excel_report(tmp / "summary.xlsx")
    print("PASS project round trip and exports")
    z.close()
    w.close()


if __name__ == "__main__":
    app = QApplication([])
    with tempfile.TemporaryDirectory() as tmp:
        boundaries(Path(tmp))
        workflow(Path(tmp))
