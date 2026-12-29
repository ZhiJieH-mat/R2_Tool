"""CSV 与手动粘贴文本解析器（自动识别单位并强制转为严格 SI）。"""
from __future__ import annotations

import csv
import re
from pathlib import Path

import numpy as np

from io_layer import unit_converter as U


def detect_csv_kind(path: Path | str) -> str:
    """区分动力学 CSV（含 t_ms + Psw/P2+P4）与 PZM 单圈波形 CSV。"""
    p = Path(path)
    for ln in p.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        cols = {c.strip().lower() for c in s.split(",")}
        if "e_mvm" in cols and "t_ms" in cols and ("psw" in cols or ("p2" in cols and "p4" in cols)):
            return "kinetics"
        return "pzm"
    return "pzm"


def parse_pzm_csv_si(
    path: Path | str,
    thickness_um: float | None = None,
    area_mm2: float | None = None,
    freq_hz: float | None = None,
    name: str | None = None,
) -> list[U.PZMDatasetSI]:
    p = Path(path)
    rec_name = name or p.stem
    raw_lines = p.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    meta: dict[str, float] = {}
    data_lines: list[str] = []
    for ln in raw_lines:
        s = ln.strip()
        if not s:
            continue
        if s.startswith("#"):
            for k_m, v_m in re.findall(r"([A-Za-z0-9_]+)\s*=\s*([-+]?\d+\.?\d*(?:[eE][-+]?\d+)?)", s):
                meta[k_m.lower()] = float(v_m)
            continue
        data_lines.append(ln)
    if len(data_lines) < 5:
        raise ValueError("CSV 有效数据行不足")
    reader = csv.DictReader(data_lines)
    if not reader.fieldnames:
        raise ValueError("CSV 缺少表头")
    cols_map = {c.strip().lower(): c for c in reader.fieldnames if c}

    def pick(cands):
        for cand in cands:
            if cand in cols_map:
                return cols_map[cand], cand
        return None, None

    t_col, t_key = pick(("t_s", "time_s", "time [s]", "t_ms", "time_ms", "t_us", "time_us", "time"))
    v_col, _ = pick(("v", "v_v", "v+ [v]", "voltage", "v_pos"))
    e_col, _ = pick(("e_mvm", "e [mv/m]", "e"))
    p_col, _ = pick(("p1_uccm2", "p1_uc_cm2", "p_uc_cm2", "d_uccm2", "d_uc_cm2", "p1_raw_uccm2", "p1 [uc/cm2]", "p", "d"))
    u_col, u_key = pick(("u_nm", "d_nm", "d1_raw_nm", "d1 [nm]", "u_meas_nm", "s_percent", "s_raw"))
    i_col, i_key = pick(("i_a", "i1 [a]", "i_ma", "i_ua", "i"))

    if not p_col or (not v_col and not e_col):
        raise ValueError("CSV 缺少必需列（需包含 V/E_MVm 及 P1/P/D 列）")
    rows = list(reader)
    if len(rows) < 8:
        raise ValueError("CSV 有效采样点不足 (<8)")

    def col_arr(cname):
        return np.array([float(r[cname]) for r in rows], dtype=float)

    h_um = float(thickness_um) if thickness_um is not None else meta.get("thickness_um", 8.0)
    a_mm2 = float(area_mm2) if area_mm2 is not None else meta.get("area_mm2", 7.069)
    h_m = U.um_to_m(h_um)
    area_m2 = U.mm2_to_m2(a_mm2)

    p_uc = col_arr(p_col)
    v_v = col_arr(v_col) if v_col else col_arr(e_col) * h_um
    if u_col:
        u_raw = col_arr(u_col)
        if u_key == "s_percent":
            u_m = U.pct_to_strain(u_raw) * h_m
        elif u_key == "s_raw":
            u_m = u_raw * h_m
        else:
            u_m = U.nm_to_m(u_raw)
    else:
        u_m = np.full(len(v_v), np.nan)

    if i_col:
        i_raw = col_arr(i_col)
        i_a = U.mA_to_A(i_raw) if i_key == "i_ma" else (U.uA_to_A(i_raw) if i_key == "i_ua" else i_raw)
    else:
        i_a = None

    if t_col:
        t_raw = col_arr(t_col)
        t_s = U.ms_to_s(t_raw) if t_key in ("t_ms", "time_ms") else (U.us_to_s(t_raw) if t_key in ("t_us", "time_us") else t_raw)
    else:
        f_tmp = float(freq_hz) if freq_hz is not None else meta.get("freq_hz", 100.0)
        t_s = np.arange(len(v_v), dtype=float) / (f_tmp * (len(v_v) - 1))

    if freq_hz is not None:
        f_hz = float(freq_hz)
    elif "freq_hz" in meta:
        f_hz = float(meta["freq_hz"])
    elif t_s[-1] > t_s[0]:
        f_hz = round(1.0 / float(t_s[-1] - t_s[0]), 6)
    else:
        f_hz = 100.0

    return [U.PZMDatasetSI(
        uid=U.make_uid("PZM", rec_name, "", str(p), "csv"),
        sample_id=U.infer_sample_id(rec_name, str(p)),
        name=rec_name,
        thickness_m=h_m,
        area_m2=area_m2,
        freq_hz=f_hz,
        amp_v=float(np.max(np.abs(v_v))),
        t_s=t_s,
        v_v=v_v,
        d_cm2=U.uC_cm2_to_C_m2(p_uc),
        u_m=u_m,
        i_a=i_a,
        status=0,
        channel="single",
        source=str(p),
        note=f"CSV 导入 ({'含电流' if i_a is not None else '无电流'})",
    )]


def parse_kinetics_csv_si(path: Path | str) -> list[U.KineticsPointSI]:
    p = Path(path)
    out: list[U.KineticsPointSI] = []
    with open(p, encoding="utf-8-sig", newline="") as f:
        for j, r in enumerate(csv.DictReader(f), 1):
            e_mvm = float(r["E_MVm"])
            g_mvm = float(r.get("group") or e_mvm)
            t_ms = float(r["t_ms"])
            y_uc = float(r["Psw"]) if r.get("Psw") else abs(float(r["P2"]) - float(r["P4"]))
            out.append(U.KineticsPointSI(
                index=j,
                group_vm=U.mvm_to_vm(g_mvm),
                e_vm=U.mvm_to_vm(e_mvm),
                t_s=U.ms_to_s(t_ms),
                psw_cm2=U.uC_cm2_to_C_m2(y_uc),
                flag=r.get("flag", "") or "",
                source=str(p),
            ))
    return out


def parse_pasted_si(text: str, layout: str, thickness_um: float, area_mm2: float, freq_hz: float, name: str,
                    t_unit: str = "s", i_unit: str = "uA") -> U.PZMDatasetSI:
    rows = []
    for ln in text.strip().splitlines():
        ln = ln.strip()
        if not ln:
            continue
        parts = [x for x in re.split(r"[\s,;]+", ln) if x]
        try:
            rows.append([float(x) for x in parts])
        except ValueError:
            continue
    if len(rows) < 8:
        raise ValueError("有效数据行太少")
    a = np.asarray(rows, dtype=float).T
    names = layout.split(",")
    if a.shape[0] < len(names):
        raise ValueError(f"数据只有 {a.shape[0]} 列，布局 {layout} 需要 {len(names)} 列")
    c = {n: a[i] for i, n in enumerate(names)}
    v_v = c["V"]
    t_s = c.get("t")
    if t_s is None:
        t_s = np.arange(len(v_v), dtype=float) / (freq_hz * (len(v_v) - 1))
    elif t_unit == "ms":
        t_s = U.ms_to_s(t_s)
    elif t_unit == "us":
        t_s = U.us_to_s(t_s)
    i_a = c.get("I")
    if i_a is not None:
        i_a = U.uA_to_A(i_a) if i_unit == "uA" else (U.mA_to_A(i_a) if i_unit == "mA" else i_a)
    u_m = U.nm_to_m(c["D"]) if "D" in c else np.full(len(v_v), np.nan)
    return U.PZMDatasetSI(
        uid=U.make_uid("PZM", name, "", "manual", str(len(v_v))),
        sample_id=U.infer_sample_id(name, ""),
        name=name,
        thickness_m=U.um_to_m(thickness_um),
        area_m2=U.mm2_to_m2(area_mm2),
        freq_hz=freq_hz,
        amp_v=float(np.max(np.abs(v_v))),
        t_s=t_s,
        v_v=v_v,
        d_cm2=U.uC_cm2_to_C_m2(c["P"]),
        u_m=u_m,
        i_a=i_a,
        source="manual",
        channel="single",
        note="手动粘贴",
    )
