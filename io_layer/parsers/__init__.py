"""统一解析分发器：按扩展名与文件头自动路由到对应 SI 解析器。"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from io_layer import unit_converter as U
from io_layer.parsers.aix_binary import parse_tfc_si, parse_tfl_si, parse_tfp_si, parse_tfz_si, read_aix_tables
from io_layer.parsers.aix_dat import (
    detect_dat_module,
    parse_cvm_dat_summary_si,
    parse_lm_dat_si,
    parse_pm_dat_si,
    parse_pzm_dat_si,
)
from io_layer.parsers.csv_text import detect_csv_kind, parse_kinetics_csv_si, parse_pasted_si, parse_pzm_csv_si


@dataclass
class ParsedBatch:
    kind: str  # "PZM" | "PM" | "LM" | "CVM" | "KINETICS"
    pzm: list[U.PZMDatasetSI] = field(default_factory=list)
    pm: list[U.PMDatasetSI] = field(default_factory=list)
    lm: list[U.LMDatasetSI] = field(default_factory=list)
    cvm: list[U.CVMSummarySI] = field(default_factory=list)
    kinetics: list[U.KineticsPointSI] = field(default_factory=list)


def load_any_file(
    path: Path | str,
    *,
    thickness_m: float | None = None,
    area_m2: float | None = None,
    freq_hz: float | None = None,
) -> ParsedBatch:
    p = Path(path)
    ext = p.suffix.lower()
    if ext == ".tfc":
        return ParsedBatch("CVM", cvm=parse_tfc_si(p))
    if ext == ".tfz":
        return ParsedBatch("PZM", pzm=parse_tfz_si(p))
    if ext == ".tfp":
        return ParsedBatch("PM", pm=parse_tfp_si(p))
    if ext == ".tfl":
        return ParsedBatch("LM", lm=parse_tfl_si(p))
    if ext == ".csv":
        if detect_csv_kind(p) == "kinetics":
            return ParsedBatch("KINETICS", kinetics=parse_kinetics_csv_si(p))
        kw = {}
        if thickness_m is not None:
            kw["thickness_um"] = float(U.m_to_um(thickness_m))
        if area_m2 is not None:
            kw["area_mm2"] = float(U.m2_to_mm2(area_m2))
        if freq_hz is not None:
            kw["freq_hz"] = float(freq_hz)
        return ParsedBatch("PZM", pzm=parse_pzm_csv_si(p, **kw))
    # .dat / .txt
    mod = detect_dat_module(p)
    if mod == "PM":
        return ParsedBatch("PM", pm=parse_pm_dat_si(p))
    if mod == "LM":
        return ParsedBatch("LM", lm=parse_lm_dat_si(p))
    if mod == "CVM":
        return ParsedBatch("CVM", cvm=parse_cvm_dat_summary_si(p))
    return ParsedBatch("PZM", pzm=parse_pzm_dat_si(p))


__all__ = [
    "ParsedBatch", "load_any_file", "read_aix_tables",
    "parse_tfc_si", "parse_tfz_si", "parse_tfp_si", "parse_tfl_si",
    "detect_dat_module", "parse_pzm_dat_si", "parse_pm_dat_si", "parse_lm_dat_si", "parse_cvm_dat_summary_si",
    "detect_csv_kind", "parse_pzm_csv_si", "parse_kinetics_csv_si", "parse_pasted_si",
]
