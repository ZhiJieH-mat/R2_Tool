"""R2_Tool GUI entry point (supports normal GUI launch, .r2proj.json argument, and --smoke-test)."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

from PySide6.QtWidgets import QApplication

from ui.main_window import ImportPreviewDialog, MainWindow

__all__ = ["ImportPreviewDialog", "MainWindow", "main"]


def _run_smoke_test(demo_dir: Path, out_json: Path) -> int:
    from ui.publication import current, render, write

    app = QApplication.instance() or QApplication([])
    with tempfile.TemporaryDirectory() as tmp:
        tdir = Path(tmp)
        win = MainWindow(data_dir=tdir / "data", export_dir=tdir / "exports")
        for fname in (
            "Sample88-High.csv",
            "Sample88-3Loop.dat",
            "Sample88-YDPU.dat",
            "Sample88-LM.dat",
            "Sample88-CVM.dat",
            "Sample88-K.csv",
        ):
            fp = demo_dir / fname
            if fp.is_file():
                assert win.import_file_direct(fp) > 0, f"Failed importing {fname}"
        win.tabs.setCurrentIndex(win.TAB_VAL)
        win.val_ws.flush_inputs()
        rep = tdir / "report.xlsx"
        win.val_ws.export_excel_report(rep)
        assert rep.is_file() and rep.stat().st_size > 2000

        out_orig, note_orig = current(win)
        orig_xlsx = tdir / "origin.xlsx"
        write(orig_xlsx, out_orig, note_orig)
        assert orig_xlsx.is_file() and orig_xlsx.stat().st_size > 1000

        for ext in ("svg", "pdf", "png"):
            fig_out = tdir / f"fig.{ext}"
            render(win.pzm_ws.plot.figure, fig_out, -1, False, 85)
            assert fig_out.is_file() and fig_out.stat().st_size > 500

        proj = tdir / "check.r2proj.json"
        win.write_project(proj)
        reopened = MainWindow(project=proj)
        n_pzm = len(reopened.store.pzm)
        n_kin = reopened.kin.table.rowCount()
        reopened.close()
        win.close()

    out_json.write_text(
        json.dumps({"status": "PASS", "pzm_records": n_pzm, "kinetics_rows": n_kin}, ensure_ascii=False),
        encoding="utf-8",
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) >= 3 and args[0] == "--smoke-test":
        return _run_smoke_test(Path(args[1]), Path(args[2]))
    proj = Path(args[0]) if (len(args) == 1 and args[0].lower().endswith(".r2proj.json") and Path(args[0]).is_file()) else None
    app = QApplication.instance() or QApplication(sys.argv)
    win = MainWindow(project=proj)
    win.show()
    return int(app.exec())


if __name__ == "__main__":
    raise SystemExit(main())
