"""UI theme, palette, reusable widgets, and matplotlib styling."""

from __future__ import annotations

from typing import Optional, Sequence

import matplotlib
from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor, QFont
from PySide6.QtWidgets import (
    QFrame,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)


EDITABLE_BRUSH = QBrush(QColor("#f0f7ff"))

TRAFFIC_COLORS = {
    "green": ("#15803d", "#dcfce7", "🟢"),
    "amber": ("#b45309", "#fef3c7", "🟡"),
    "red": ("#b91c1c", "#fee2e2", "🔴"),
}


APP_QSS = """
QMainWindow, QWidget {
    background-color: #f8fafc;
    color: #0f172a;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 9.5pt;
}
QFrame#Card {
    background-color: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
}
QLabel#CardTitle {
    font-weight: 600;
    font-size: 10pt;
    color: #1e293b;
}
QPushButton {
    background-color: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 5px;
    padding: 4px 10px;
    color: #0f172a;
}
QPushButton:hover {
    background-color: #f1f5f9;
    border-color: #94a3b8;
}
QPushButton:checked {
    background-color: #dbeafe;
    border-color: #2563eb;
    color: #1d4ed8;
}
QPushButton#PrimaryBtn {
    background-color: #2563eb;
    border-color: #1d4ed8;
    color: #ffffff;
    font-weight: 600;
}
QPushButton#PrimaryBtn:hover {
    background-color: #1d4ed8;
}
QTabWidget::pane {
    border: 1px solid #e2e8f0;
    border-radius: 6px;
    background: #ffffff;
}
QTabBar::tab {
    background: #f1f5f9;
    border: 1px solid #e2e8f0;
    border-bottom: none;
    padding: 6px 14px;
    margin-right: 2px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    color: #475569;
}
QTabBar::tab:selected {
    background: #ffffff;
    color: #0f172a;
    font-weight: 600;
}
QTreeWidget, QTableWidget {
    background-color: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 6px;
    gridline-color: #f1f5f9;
}
QHeaderView::section {
    background-color: #f8fafc;
    color: #334155;
    font-weight: 600;
    border: none;
    border-bottom: 1px solid #e2e8f0;
    padding: 4px 6px;
}
QLineEdit, QDoubleSpinBox, QSpinBox, QComboBox {
    background-color: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 4px;
    padding: 3px 6px;
}
QLineEdit:focus, QDoubleSpinBox:focus, QSpinBox:focus, QComboBox:focus {
    border-color: #2563eb;
}
"""


def configure_matplotlib_fonts() -> None:
    """Configure CJK-friendly matplotlib font defaults."""
    matplotlib.rcParams["font.family"] = ["Microsoft YaHei","DejaVu Sans"]
    matplotlib.rcParams["font.sans-serif"] = [
        "Microsoft YaHei",
        "SimHei",
        "DejaVu Sans",
    ]
    matplotlib.rcParams["axes.unicode_minus"] = False
    matplotlib.rcParams["figure.facecolor"] = "#ffffff"
    matplotlib.rcParams["axes.facecolor"] = "#ffffff"


def make_card(title: str = "", parent: Optional[QWidget] = None) -> tuple[QFrame, QVBoxLayout]:
    """Create a white rounded card QFrame with an inner QVBoxLayout."""
    card = QFrame(parent)
    card.setObjectName("Card")
    layout = QVBoxLayout(card)
    layout.setContentsMargins(10, 8, 10, 8)
    layout.setSpacing(6)
    if title:
        lbl = QLabel(title, card)
        lbl.setObjectName("CardTitle")
        layout.addWidget(lbl)
    return card, layout


def new_table(
    headers: Sequence[str],
    *,
    parent: Optional[QWidget] = None,
    sortable: bool = False,
) -> QTableWidget:
    """Create a styled QTableWidget with given column headers."""
    tbl = QTableWidget(0, len(headers), parent)
    tbl.setHorizontalHeaderLabels(list(headers))
    tbl.verticalHeader().setVisible(False)
    tbl.setAlternatingRowColors(True)
    tbl.setSortingEnabled(sortable)
    hdr = tbl.horizontalHeader()
    hdr.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    hdr.setStretchLastSection(True)
    return tbl


def ro_item(
    text: str,
    *,
    align: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
    color: Optional[str] = None,
    bold: bool = False,
) -> QTableWidgetItem:
    """Create a read-only QTableWidgetItem."""
    item = QTableWidgetItem(str(text))
    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
    item.setTextAlignment(int(align))
    if color:
        item.setForeground(QBrush(QColor(color)))
    if bold:
        font = QFont()
        font.setBold(True)
        item.setFont(font)
    return item


def style_axes(ax, title: str = "", xlabel: str = "", ylabel: str = "") -> None:
    """Apply clean scientific styling to a matplotlib Axes."""
    if title:
        ax.set_title(title, fontsize=9.5, fontweight="bold", color="#1e293b", pad=6)
    if xlabel:
        ax.set_xlabel(xlabel, fontsize=8.5, color="#334155")
    if ylabel:
        ax.set_ylabel(ylabel, fontsize=8.5, color="#334155")
    ax.grid(True, linestyle="--", linewidth=0.5, alpha=0.45, color="#cbd5e1")
    ax.tick_params(labelsize=8, colors="#475569")
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    for spine in ("bottom", "left"):
        ax.spines[spine].set_color("#94a3b8")


def traffic_light_badge(level: str, text: str) -> str:
    """Return an HTML badge span for a traffic-light level ('green'|'amber'|'red')."""
    fg, bg, dot = TRAFFIC_COLORS.get(level, TRAFFIC_COLORS["amber"])
    return (
        f'<span style="background:{bg};color:{fg};padding:2px 6px;'
        f'border-radius:4px;font-weight:600;">{dot} {text}</span>'
    )
