"""Qt/Matplotlib 2D rectangle selection and point exclusion tests on synthetic Sample88-High."""
import os
import shutil
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np
from matplotlib.backend_bases import MouseEvent
from PySide6.QtWidgets import QApplication
from ui.main_window import MainWindow


def run(tmp: Path) -> None:
    f = ROOT / "examples" / "Sample88" / "Sample88-High.csv"
    src = tmp / "Sample88-Mock.csv"
    shutil.copyfile(f, src)
    w = MainWindow(data_dir=tmp, export_dir=tmp)
    w.show()
    app.processEvents()
    assert w.import_file_direct(src) == 1
    app.processEvents()
    p = w.pzm_ws.plot
    d = w.pzm_ws._current_ds

    def excluded():
        return set(w.store.get_recipe(d.uid).excluded_indices)

    def q():
        return w.es_ws._run_for_ds(d)[0]["q_k"]

    q0 = q()

    def mouse(event, x, y):
        a, b = p._pick_axes.transData.transform((x, y))
        MouseEvent(event, p.canvas, a, b, button=1)._process()
        app.processEvents()

    def tool(mode):
        if not p._tools[mode].isChecked():
            p._tools[mode].click()
        assert [k for k, v in p._tools.items() if v.isChecked()] == [mode]
        assert p._span_selector.active == (mode != "point")

    def box(mode, x, y, X, Y):
        tool(mode)
        mouse("button_press_event", x, y)
        mouse("motion_notify_event", X, Y)
        mouse("button_release_event", X, Y)

    x, y = p._pick_x, p._pick_y
    x0, x1 = -100.0, 100.0
    y0, y1 = float(np.percentile(y, 15)), float(np.percentile(y, 90))
    box("fit", x1, y1, x0, y0)
    expected = set(np.flatnonzero((x >= x0) & (x <= x1) & (y >= y0) & (y <= y1)))
    assert set(range(d.n)) - excluded() == expected
    assert len(expected) < d.n and q() != q0
    first = excluded()
    dx0, dx1 = -60.0, 60.0
    dy0, dy1 = float(np.percentile(y, 40)), float(np.percentile(y, 85))
    box("drop", dx0, dy0, dx1, dy1)
    assert first < excluded()
    box("restore", dx1, dy1, dx0, dy0)
    assert first == excluded()
    tool("point")
    mouse("button_press_event", x[50], y[50])
    assert len(first ^ excluded()) == 1
    w.write_project(tmp / "a.r2proj.json")
    child = MainWindow(project=tmp / "a.r2proj.json")
    assert set(child.store.get_recipe(d.uid).excluded_indices) == excluded()
    child.close()
    assert not hasattr(p, "clear_exc_btn")
    ax_x0, ax_x1 = p._pick_axes.get_xlim()
    ax_y0, ax_y1 = p._pick_axes.get_ylim()
    box("restore", ax_x0 + 1, ax_y0 + 0.1, ax_x1 - 1, ax_y1 - 0.1)
    assert not excluded() and q() == q0
    page = w.pages["Liu"]
    for center in (False, True):
        page.center.setChecked(center)
        page.compute()
        page.canvas.draw()
        assert len(page.fig.axes) == 2 and page.data
        for ax, title in zip(page.fig.axes, ("正侧（D > 0）", "负侧（D < 0）")):
            assert ax.get_title().startswith(title)
    print("PASS selection, exclusion, recovery, mutual exclusion, round trip, all points")
    w.close()


if __name__ == "__main__":
    app = QApplication([])
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp))
