"""Excel / CSV 通用与 Origin 友好导出器。"""
from __future__ import annotations

import csv
from pathlib import Path


def write_csv(path: Path | str, header, rows) -> None:
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def write_xlsx(path: Path | str, header, rows=None, title: str = "data") -> Path:
    import numpy as np
    from openpyxl import Workbook

    wb = Workbook()
    if isinstance(header, dict) and rows is None:
        first = True
        for sheet_name, sheet_rows in header.items():
            ws = wb.active if first else wb.create_sheet()
            first = False
            ws.title = str(sheet_name)[:31]
            for r in sheet_rows:
                ws.append([None if (isinstance(x, float) and not np.isfinite(x)) else x for x in r])
    else:
        ws = wb.active
        ws.title = title[:31]
        ws.append(list(header))
        for r in (rows or []):
            ws.append([None if (isinstance(x, float) and not np.isfinite(x)) else x for x in r])
    out = Path(path)
    wb.save(out)
    return out
