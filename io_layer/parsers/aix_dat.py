"""aixPlorer ASCII .dat 解析器（PZM / PM / LM / CVM），强制输出严格 SI 数据集。"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np

from io_layer import unit_converter as U
from io_layer.parsers.aix_binary import _parse_irange_a, build_pm_si


def _num(s, default=float("nan")) -> float:
    m = re.search(r"[-+]?\d+\.?\d*(?:[eE][-+]?\d+)?", str(s))
    return float(m.group()) if m else default


def _split_cols(ln: str) -> list[str]:
    if "\t" in ln:
        return [c.strip() for c in ln.split("\t") if c.strip()]
    return [c.strip() for c in ln.split(",") if c.strip()]


def _split_nums(ln: str) -> list[str]:
    return [x for x in re.split(r"[\t,\s]+", ln.strip()) if x]


def _parse_kv(ln: str) -> tuple[str, str] | None:
    s = ln.strip()
    if not s or s.startswith("#"):
        return None
    if ": " in ln:
        k, v = ln.split(": ", 1)
        return k.strip(), v.strip()
    if ":" in s and not re.match(r"^\s*[-+0-9.]", s):
        k, v = s.split(":", 1)
        if k.strip():
            return k.strip(), v.strip()
    return None


def detect_dat_module(path: Path | str) -> str:
    """识别 aixPlorer 或标准模板 .dat 所属模块：PZM / PM / LM / CVM / UNKNOWN。"""
    head = ""
    for ln in safe_lines(path):
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        head += ln + "\n"
        if ln.startswith(("TfaModule:", "Time [", "Bias [", "Voltage [")) or len(head) >= 4000:
            break
    m = re.search(r"^TfaModule:\s*(\w+)", head, re.MULTILINE | re.IGNORECASE)
    if m:
        return m.group(1).strip().upper()
    if "Leakage Current Density" in head:
        return "LM"
    if "Pulse Sequence:" in head or ("Time [s]" in head and "V [V]" in head and "P [uC/cm2]" in head):
        return "PM"
    if "CVResult" in head or "EpsAv [1]" in head:
        return "CVM"
    if "V+ [V]" in head and "P1 [uC/cm2]" in head:
        return "PZM"
    return "UNKNOWN"


def safe_lines(p):
    raw = Path(p).read_bytes()
    for enc in ("utf-8-sig", "latin1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    for line in text.splitlines():
        yield line.rstrip("\r\n")


def parse_pzm_dat_si(path: Path | str) -> list[U.PZMDatasetSI]:
    p = Path(path)
    lines = list(safe_lines(p))
    out: list[U.PZMDatasetSI] = []
    hdr: dict[str, str] = {}
    k = 0
    while k < len(lines):
        ln = lines[k]
        if ln.strip().startswith("#"):
            k += 1
            continue
        if ln.startswith("Time [") and ("\t" in ln or "," in ln):
            cols = _split_cols(ln)
            j = k + 1
            rows = []
            while j < len(lines):
                s_j = lines[j].strip()
                if not s_j or s_j.startswith("#"):
                    j += 1
                    continue
                if not re.match(r"^[-+0-9.]", s_j):
                    break
                parts = _split_nums(s_j)
                if len(parts) >= len(cols):
                    rows.append([float(x) for x in parts[: len(cols)]])
                j += 1
            k = j
            if rows and "V+ [V]" in cols and "P1 [uC/cm2]" in cols:
                base_name = hdr.get("SampleName", f"table{len(out) + 1}")
                a = np.asarray(rows, dtype=float).T
                col = {c: a[n] for n, c in enumerate(cols)}
                vp = col["V+ [V]"]
                vm = col.get("V- [V]", np.zeros_like(vp))
                h_m = U.nm_to_m(_num(hdr.get("Thickness [nm]", "nan")))
                area_m2 = U.mm2_to_m2(_num(hdr.get("Area [mm2]", "nan")))
                freq = _num(hdr.get("Hysteresis Frequency [Hz]", "nan"))
                amp = _num(hdr.get("Hysteresis Amplitude [V]", "0"), 0.0)
                st = int(_num(hdr.get("Measurement Status", "0"), 0))
                ts = hdr.get("Timestamp", "")
                irg = _parse_irange_a(hdr.get("Current Range", ""))
                t_s = col["Time [s]"]
                is_single = hdr.get("SingleLoop", "").strip().upper() == "YES" or float(np.max(np.abs(vm))) < 1e-6
                has_3loop = (not is_single) and ("P2 [uC/cm2]" in col) and ("P3 [uC/cm2]" in col)
                if has_3loop:
                    half = (len(t_s) - 1) // 2
                    v1 = np.r_[vm[half : 2 * half], vp[half:]] if 2 * half < len(t_s) else vp
                    specs = [
                        ("P1", f"{base_name} [P1拼接]", v1, col["P1 [uC/cm2]"],
                         col.get("D1 [nm]", np.full(len(t_s), np.nan)), col.get("I1 [A]"), "三回线·P1/D1拼接闭合"),
                        ("P2", f"{base_name} [P2-Pulse1]", vp, col["P2 [uC/cm2]"],
                         col.get("D2 [nm]", np.full(len(t_s), np.nan)), col.get("I2 [A]"), "三回线·Pulse1(V+)"),
                        ("P3", f"{base_name} [P3-Pulse3]", vm, col["P3 [uC/cm2]"],
                         col.get("D3 [nm]", np.full(len(t_s), np.nan)), col.get("I3 [A]"), "三回线·Pulse3(V-)"),
                    ]
                else:
                    specs = [
                        (hdr.get("Channel","single"), base_name, vp, col["P1 [uC/cm2]"],
                         col.get("D1 [nm]", np.full(len(t_s), np.nan)), col.get("I1 [A]"), "单圈(V+)"),
                    ]
                sid = U.infer_sample_id(base_name, str(p))
                for ch, nm, vv, pp, dd, ii, nt in specs:
                    out.append(U.PZMDatasetSI(
                        uid=U.make_uid("PZM", nm, ts, str(p), ch),
                        sample_id=sid,
                        name=nm,
                        thickness_m=h_m,
                        area_m2=area_m2,
                        freq_hz=freq,
                        amp_v=amp,
                        t_s=t_s,
                        v_v=vv,
                        d_cm2=U.uC_cm2_to_C_m2(pp),
                        u_m=U.nm_to_m(dd),
                        i_a=ii,
                        i_range_a=irg,
                        status=st,
                        channel=ch,
                        timestamp=ts,
                        source=str(p),
                        note=nt,
                    ))
            hdr = {}
            continue
        if ": " in ln:
            key, val = ln.split(": ", 1)
            hdr[key.strip()] = val.strip()
        k += 1
    return out


def parse_pm_dat_si(path: Path | str) -> list[U.PMDatasetSI]:
    p = Path(path)
    lines = list(safe_lines(p))
    out: list[U.PMDatasetSI] = []
    hdr: dict[str, str] = {}
    k = 0
    while k < len(lines):
        ln = lines[k]
        if ln.strip().startswith("#"):
            k += 1
            continue
        if ln.startswith("Time [s]") and "V [V]" in ln and "P [uC/cm2]" in ln:
            cols = _split_cols(ln)
            j = k + 1
            rows = []
            while j < len(lines):
                s_j = lines[j].strip()
                if not s_j or s_j.startswith("#"):
                    j += 1
                    continue
                if not re.match(r"^[-+0-9.]", s_j):
                    break
                parts = _split_nums(s_j)
                if len(parts) >= len(cols):
                    rows.append([float(x) for x in parts[: len(cols)]])
                j += 1
            k = j
            if rows and len(cols) % 4 == 0:
                out.append(build_pm_si(hdr, np.asarray(rows, dtype=float), str(p), len(out) + 1))
            hdr = {}
            continue
        kv = _parse_kv(ln)
        if kv:
            hdr[kv[0]] = kv[1]
        k += 1
    if not out:
        raise ValueError(f"{p.name} 中未找到有效 PM 脉冲波形表")
    return out


def parse_lm_dat_si(path: Path | str) -> list[U.LMDatasetSI]:
    p = Path(path)
    lines = list(safe_lines(p))
    out: list[U.LMDatasetSI] = []
    hdr: dict[str, str] = {}
    k = 0
    while k < len(lines):
        ln = lines[k]
        if ln.strip().startswith("#"):
            k += 1
            continue
        if ln.startswith("Voltage [V]") and "Leakage Current Density" in ln:
            j = k + 1
            rows = []
            while j < len(lines):
                s_j = lines[j].strip()
                if not s_j or s_j.startswith("#"):
                    j += 1
                    continue
                if not re.match(r"^[-+0-9.]", s_j):
                    break
                parts = _split_nums(s_j)
                if len(parts) >= 5:
                    rows.append([float(x) for x in parts[:5]])
                j += 1
            k = j
            if rows:
                a = np.asarray(rows, dtype=float)
                thick_m = U.nm_to_m(_num(hdr.get("Thickness [nm]", "nan")))
                area_m2 = U.mm2_to_m2(_num(hdr.get("Area [mm2]", "nan")))
                if not np.isfinite([thick_m, area_m2]).all() or min(thick_m, area_m2) <= 0:
                    raise ValueError("LM 面积或厚度无效")
                name = hdr.get("SampleName", f"LM-{len(out) + 1}")
                ts = hdr.get("Timestamp", "")
                out.append(U.LMDatasetSI(
                    uid=U.make_uid("LM", name, ts, str(p), str(len(out) + 1)),
                    sample_id=U.infer_sample_id(name, str(p)),
                    name=name,
                    thickness_m=thick_m,
                    area_m2=area_m2,
                    status=int(_num(hdr.get("Measurement Status", "0"), 0)),
                    timestamp=ts,
                    source=str(p),
                    table_index=len(out) + 1,
                    headers=dict(hdr),
                    v_v=a[:, 0],
                    j_leak_am2=U.uA_cm2_to_A_m2(a[:, 1]),
                    j_med_am2=U.uA_cm2_to_A_m2(a[:, 2]),
                    i_range=a[:, 3],
                    point_status=a[:, 4],
                ))
            hdr = {}
            continue
        if ": " in ln:
            key, val = ln.split(": ", 1)
            hdr[key.strip()] = val.strip()
        k += 1
    if not out:
        raise ValueError(f"{p.name} 中未找到有效 LM 漏电流表")
    return out


def parse_cvm_dat_summary_si(path: Path | str) -> list[U.CVMSummarySI]:
    """读取 aixPlorer CVM .dat 各表的零偏/平均 εr 与 d₃₃ 摘要（严格 SI：d33_av_mv 为 m/V）。"""
    p = Path(path)
    lines = list(safe_lines(p))
    blocks=[]
    for j,line in enumerate(lines):
        if line.startswith("Bias [V]"):
            block=[]
            for x in lines[j+1:]:
                sx = x.strip()
                if not sx or sx.startswith("#"):
                    continue
                try: vals=list(map(float,_split_nums(sx)))
                except ValueError: break
                if len(vals)<5: break
                block.append((vals[0],vals[1],vals[2],vals[3]*1e-9,vals[4]))
            blocks.append(tuple(block))
    out: list[U.CVMSummarySI] = []
    hdr: dict[str, str] = {}
    for ln in lines:
        if ln.startswith("Table ") and hdr.get("SampleName") and "EpsAv [1]" in hdr:
            name = hdr["SampleName"]
            ts = hdr.get("Timestamp", "")
            # aixPlorer CVM 文件头 d33av 单位为 nm/V -> 乘 1e-9 得 m/V
            out.append(U.CVMSummarySI(
                bias_rows=blocks[len(out)] if len(out)<len(blocks) else (),
                uid=U.make_uid("CVM", name, ts, str(p), str(len(out) + 1)),
                sample_id=U.infer_sample_id(name, str(p)),
                name=name,
                eps_r=_num(hdr.get("EpsAv [1]", "nan")),
                d33_av_mv=_num(hdr.get("d33av [nm/V]", "nan")) * 1e-9,
                tan_d_av=_num(hdr.get("TanDav [1]", "nan")),
                status=int(_num(hdr.get("Measurement Status", "0"), 0)),
                timestamp=ts,
                source=str(p),
                table_index=len(out) + 1,
            ))
            hdr = {}
            continue
        if ": " in ln:
            key, val = ln.split(": ", 1)
            hdr[key.strip()] = val.strip()
    if hdr.get("SampleName") and "EpsAv [1]" in hdr:
        name = hdr["SampleName"]
        ts = hdr.get("Timestamp", "")
        out.append(U.CVMSummarySI(
                bias_rows=blocks[len(out)] if len(out)<len(blocks) else (),
            uid=U.make_uid("CVM", name, ts, str(p), str(len(out) + 1)),
            sample_id=U.infer_sample_id(name, str(p)),
            name=name,
            eps_r=_num(hdr.get("EpsAv [1]", "nan")),
            d33_av_mv=_num(hdr.get("d33av [nm/V]", "nan")) * 1e-9,
            tan_d_av=_num(hdr.get("TanDav [1]", "nan")),
            status=int(_num(hdr.get("Measurement Status", "0"), 0)),
            timestamp=ts,
            source=str(p),
            table_index=len(out) + 1,
        ))
    return out
