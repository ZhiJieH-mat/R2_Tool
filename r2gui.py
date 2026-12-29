"""R2_Tool GUI entry point (backward-compatible launcher for 启动R2分析工具.bat).

Delegates to the 4-layer modular architecture (`io_layer`, `core`, `state`, `ui`).
"""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from ui.main_window import ImportPreviewDialog, MainWindow

__all__ = ["ImportPreviewDialog", "MainWindow", "main"]


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    win = MainWindow()
    win.show()
    return int(app.exec())


if __name__ == "__main__":
    raise SystemExit(main())
