"""原子写入与 JSON 处理配方导入/导出。"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path


def atomic_write_text(path: Path | str, text: str, keep_backup: bool = False, encoding: str = "utf-8") -> None:
    """临时文件写入 + fsync + 原子替换，可选保留上一版有效 .bak 副本。"""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.{os.getpid()}.tmp")
    with open(tmp, "w", encoding=encoding, newline="\n") as f:
        f.write(text)
        f.flush()
        try:
            os.fsync(f.fileno())
        except OSError:
            pass
    if keep_backup and p.exists() and p.stat().st_size > 0:
        bak = p.with_name(p.name + ".bak")
        try:
            shutil.copy2(p, bak)
        except OSError:
            pass
    os.replace(tmp, p)


def export_recipe_json(path: Path | str, recipe_dict: dict) -> None:
    atomic_write_text(path, json.dumps(recipe_dict, ensure_ascii=False, indent=2), keep_backup=False)


def import_recipe_json(path: Path | str) -> dict:
    obj = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(obj, dict):
        raise ValueError("JSON 配方根对象必须为字典")
    return obj
