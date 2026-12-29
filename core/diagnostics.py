"""Layer 2 — 统一数据质量诊断（溢出 / 过冲 / 闭合度 / 过扣 / 拼接 / 规程下限 -> 红黄绿标记）。"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from io_layer import unit_converter as U

TRAFFIC_LABELS = {"green": "🟢 正常", "amber": "🟡 提示", "red": "🔴 异常"}


@dataclass(frozen=True)
class DiagnosticItem:
    level: str   # "green" | "amber" | "red"
    code: str
    message: str


@dataclass
class DiagnosticReport:
    level: str = "green"
    items: list[DiagnosticItem] = field(default_factory=list)

    @property
    def badges(self) -> list[str]:
        return [it.message for it in self.items]

    @property
    def dot(self) -> str:
        return {"green": "🟢", "amber": "🟡", "red": "🔴"}.get(self.level, "⚪")


def _elevate(cur: str, new: str) -> str:
    rank = {"green": 0, "amber": 1, "red": 2}
    return new if rank.get(new, 0) > rank.get(cur, 0) else cur


def diagnose_pzm_si(
    ds: U.PZMDatasetSI,
    closure: float = float("nan"),
    overcorrected: bool = False,
    self_intersections: int = 0,
    cross_notes: tuple[str, ...] = (),
    liu_pos_status: str | None = None,
    liu_neg_status: str | None = None,
) -> DiagnosticReport:
    rep = DiagnosticReport()

    def add(lvl: str, code: str, msg: str):
        rep.items.append(DiagnosticItem(lvl, code, msg))
        rep.level = _elevate(rep.level, lvl)

    if ds.status != 0:
        add("red", "status", f"仪器状态 {ds.status}")
    if ds.is_near_irange:
        add("red", "irange", "电流接近/超过量程 (≥98%)")
    if overcorrected:
        add("red", "overcorrect", "R₂ 过扣（面积<0 或 Pr 反号）")
    if ds.is_spliced_p1:
        add("amber", "spliced_p1", "三回线 P1 拼接通道（已停用 R₂/Pr/Ec/面积）")
    if np.isfinite(closure) and closure > 0.10:
        add("amber", "closure", f"首尾极化差 {closure * 100:.0f}%")
    if self_intersections > 0:
        add("amber", "self_x", f"回线自交 {self_intersections} 处")
    for note in cross_notes:
        if "P1拼接" not in note:
            add("amber", "cross", note)
    for nm, st in (("正", liu_pos_status), ("负", liu_neg_status)):
        if st and st != "通过":
            add("amber", "liu", f"{nm}侧高D²：{st}")
    return rep


def diagnose_kinetics_point_si(pt: U.KineticsPointSI) -> DiagnosticReport:
    rep = DiagnosticReport()
    if pt.flag:
        rep.items.append(DiagnosticItem("red", "flag", pt.flag))
        rep.level = "red"
    if np.isfinite(pt.risetime_s) and np.isfinite(pt.t_s) and pt.t_s > 0 and pt.risetime_s > 0.5 * pt.t_s:
        rep.items.append(DiagnosticItem("amber", "risetime", "前沿占比高"))
        rep.level = _elevate(rep.level, "amber")
    return rep
