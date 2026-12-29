"""AIX-TFA 二进制文件统一解析器（.tfz / .tfp / .tfl / .tfc），输出严格 SI 数据集。"""
from __future__ import annotations

import re
import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from io_layer import unit_converter as U


@dataclass(frozen=True)
class AixTable:
    index: int
    module: str
    headers: dict[str, str]
    col_names: list[str]
    col_units: list[str]
    data: np.ndarray


def _parse_irange_a(s: str) -> float:
    m = re.search(r"\(\s*([\d.]+)\s*([mμunp]?)A\s*\)", s or "")
    if not m:
        return float("nan")
    return float(m.group(1)) * {"": 1.0, "m": 1e-3, "μ": 1e-6, "u": 1e-6, "n": 1e-9, "p": 1e-12}[m.group(2)]


def read_aix_tables(path: Path | str, allowed_types: tuple[str, ...] | None = None) -> tuple[str, list[AixTable]]:
    """读取 aixPlorer AIX-TFA 二进制表。"""
    p = Path(path)
    with p.open("rb", buffering=0) as stream:
        return _stream(stream,p.stat().st_size,allowed_types)

def _stream(stream,size,allowed_types):
    magic = b"AIX-TFA\0"
    pos = 0

    def take(n: int) -> bytes:
        nonlocal pos
        if n < 0 or pos + n > size:
            raise ValueError(f"AIX 文件截断，位置 {pos}")
        start = pos
        pos += n
        return stream.read(n)

    def expect(tag: bytes) -> None:
        if take(len(tag)) != tag:
            raise ValueError(f"不支持的 AIX 结构或文件损坏，位置 {pos - len(tag)}")

    def number() -> int:
        return struct.unpack("<I", take(4))[0]

    def string(tag: bytes) -> str:
        expect(tag)
        val = take(number())
        if not val.endswith(b"\0"):
            raise ValueError("AIX 文本字段损坏")
        return val[:-1].decode("gb18030", errors="replace")

    expect(magic)
    if number() != 1:
        raise ValueError("仅支持 aixPlorer AIX-TFA 测量文件")
    lines, count = number(), number()
    file_type = string(b"T")
    if allowed_types is not None and file_type not in allowed_types:
        raise ValueError(f"不支持的 AIX 类型：{file_type}（期望 {', '.join(allowed_types)}）")
    if not 0 < count <= 10000:
        raise ValueError(f"AIX 表数量异常：{count}")
    for _ in range(lines):
        string(b"L")

    tables: list[AixTable] = []
    for idx in range(count):
        expect(b"D" + magic)
        fields, rows, cols, kind = number(), number(), number(), number()
        if kind != 2 or rows < 3 or cols < 1:
            raise ValueError(f"第 {idx + 1} 表维度或数据类型不受支持")
        hdr: dict[str, str] = {}
        for _ in range(fields):
            key, _, val = string(b"C").partition(": ")
            hdr[key] = val.strip()
        expect(b"A")
        arr = np.frombuffer(take(rows * cols * 8), dtype="<f8").reshape(rows, cols).copy()
        for _ in range(rows):
            expect(b"R")
            take(number())
        names = [string(b"N") for _ in range(cols)]
        units = [string(b"U") for _ in range(cols)]
        expect(b"B")
        take(16 * cols)
        tables.append(AixTable(idx + 1, hdr.get("(#)Module", ""), hdr, names, units, arr))
    if pos != size:
        raise ValueError("AIX 文件存在未识别的尾部数据")
    return file_type, tables


def _seq_symbols(seq_raw: str) -> str:
    return "".join(ch for ch in str(seq_raw or "").upper() if ch in "XUNDPY")


def build_pm_si(h: dict[str, str], arr: np.ndarray, source: str, idx: int) -> U.PMDatasetSI:
    seq = _seq_symbols(h.get("Pulse Sequence", ""))
    n_pulses = arr.shape[1] // 4
    if not seq or len(seq) != n_pulses:
        raise ValueError(f"表 {idx} 脉冲序列 '{h.get('Pulse Sequence', '')}' 与列数 {arr.shape[1]} 不匹配")
    pol_map = {"X": -1, "U": 1, "N": -1, "D": -1, "P": 1, "Y": -1}
    pulses: dict[str, U.PulseWaveSI] = {}
    for k, sym in enumerate(seq):
        t_raw, v_v, i_a, p_uc = arr[:, 4 * k : 4 * k + 4].T
        if np.any(np.diff(t_raw) <= 0):
            raise ValueError(f"表 {idx} 脉冲 {sym} 时间非严格递增")
        pulses[sym] = U.PulseWaveSI(
            symbol=sym,
            polarity=pol_map[sym],
            t_s=t_raw - t_raw[0],
            t_raw_s=t_raw,
            v_v=v_v,
            i_a=i_a,
            p_cm2=U.uC_cm2_to_C_m2(p_uc),
        )
    thick_m = U.nm_to_m(float(h.get("Thickness [nm]", "nan")))
    area_m2 = U.mm2_to_m2(float(h.get("Area [mm2]", "nan")))
    amp_v = abs(float(h.get("Pund Amplitude [V]", "0")))
    if not np.isfinite([thick_m, area_m2]).all() or min(thick_m, area_m2) <= 0:
        raise ValueError(f"表 {idx} 厚度或面积无效")
    name = h.get("SampleName", f"PM-{idx}")
    ts = h.get("Timestamp", "")
    return U.PMDatasetSI(
        uid=U.make_uid("PM", name, ts, source, str(idx)),
        sample_id=U.infer_sample_id(name, source),
        name=name,
        sequence=seq,
        thickness_m=thick_m,
        area_m2=area_m2,
        amp_v=amp_v,
        read_delay_s=float(h.get("Read Pulse Delay [s]", "nan")),
        write_delay_s=float(h.get("Write Pulse Delay [s]", "nan")),
        status=int(float(h.get("Measurement Status", "0"))),
        timestamp=ts,
        source=source,
        table_index=idx,
        headers=dict(h),
        pulses=pulses,
    )


def parse_tfz_si(path: Path | str) -> list[U.PZMDatasetSI]:
    p = Path(path)
    _, tables = read_aix_tables(p, allowed_types=("Piezo",))
    required = {"Time": "s", "V+": "V", "V-": "V", "P1": "uC/cm2", "D1": "nm", "I1": "A"}
    out: list[U.PZMDatasetSI] = []
    for tbl in tables:
        h = tbl.headers
        if tbl.data.shape[1] != 13 or tbl.module != "PZM":
            raise ValueError(f"第 {tbl.index} 表不是支持的 13 列 PZM 数据表，请导出 DAT")
        name = h.get("SampleName", f"table{tbl.index}")
        col_units = dict(zip(tbl.col_names, tbl.col_units))
        if len(set(tbl.col_names)) != len(tbl.col_names) or not required.items() <= col_units.items():
            raise ValueError("TFZ 列名或单位不匹配")
        a = dict(zip(tbl.col_names, tbl.data.T))
        if not all(np.isfinite(a[k]).all() for k in required) or np.any(np.diff(a["Time"]) <= 0):
            raise ValueError(f"第 {tbl.index} 表存在无效波形或非递增时间")
        dims = [float(h[k]) for k in ("Thickness [nm]", "Area [mm2]", "Hysteresis Frequency [Hz]", "Hysteresis Amplitude [V]")]
        if not np.isfinite(dims).all() or min(dims[:3]) <= 0:
            raise ValueError("TFZ 厚度、面积或频率无效")
        ts = h.get("Timestamp", "")
        t_s = a["Time"]
        vp, vm = a["V+"], a["V-"]
        h_m = U.nm_to_m(dims[0])
        area_m2 = U.mm2_to_m2(dims[1])
        irg = _parse_irange_a(h.get("Current Range", ""))
        st = int(h["Measurement Status"])
        sid = U.infer_sample_id(name, str(p))
        err_txt = h.get("Error", "").strip()
        wf_txt = h.get("Waveform", "").strip()
        tail = " ".join(x for x in (f"#{tbl.index}", wf_txt, err_txt) if x)

        is_single = h.get("SingleLoop", "").strip().upper() == "YES" or float(np.max(np.abs(vm))) < 1e-6
        extra_3loop = {"P2": "uC/cm2", "P3": "uC/cm2", "D2": "nm", "D3": "nm", "I2": "A", "I3": "A"}
        has_3loop = (
            (not is_single)
            and extra_3loop.items() <= col_units.items()
            and all(np.isfinite(a[k]).all() for k in ("P2", "P3", "D2", "D3", "I2", "I3"))
        )
        if has_3loop:
            half = (len(t_s) - 1) // 2
            v1 = np.r_[vm[half : 2 * half], vp[half:]] if 2 * half < len(t_s) else vp
            specs = [
                ("P1", f"{name} [P1拼接]", v1, a["P1"], a["D1"], a["I1"], f"TFZ 三回线·P1/D1拼接闭合 {tail}"),
                ("P2", f"{name} [P2-Pulse1]", vp, a["P2"], a["D2"], a["I2"], f"TFZ 三回线·Pulse1(V+) {tail}"),
                ("P3", f"{name} [P3-Pulse3]", vm, a["P3"], a["D3"], a["I3"], f"TFZ 三回线·Pulse3(V-) {tail}"),
            ]
        else:
            specs = [
                ("single", name, vp, a["P1"], a["D1"], a["I1"], f"TFZ 单圈(V+) {tail}"),
            ]
        for ch, rec_name, vv, pp, dd, ii, nt in specs:
            uid_extra = str(tbl.index) if ch == "single" else f"{tbl.index}-{ch}"
            out.append(U.PZMDatasetSI(
                uid=U.make_uid("PZM", rec_name, ts, str(p), uid_extra),
                sample_id=sid,
                name=rec_name,
                thickness_m=h_m,
                area_m2=area_m2,
                freq_hz=dims[2],
                amp_v=dims[3],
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
                note=nt.strip(),
            ))
    return out


def parse_tfp_si(path: Path | str) -> list[U.PMDatasetSI]:
    p = Path(path)
    _, tables = read_aix_tables(p, allowed_types=("Pulse",))
    return [build_pm_si(t.headers, t.data, str(p), t.index) for t in tables]


def parse_tfl_si(path: Path | str) -> list[U.LMDatasetSI]:
    p = Path(path)
    _, tables = read_aix_tables(p, allowed_types=("Leakage",))
    out: list[U.LMDatasetSI] = []
    for t in tables:
        h, a = t.headers, t.data
        thick_m = U.nm_to_m(float(h["Thickness [nm]"]))
        area_m2 = U.mm2_to_m2(float(h["Area [mm2]"]))
        if not np.isfinite([thick_m, area_m2]).all() or min(thick_m, area_m2) <= 0:
            raise ValueError("LM 面积或厚度无效")
        name = h.get("SampleName", f"LM-{t.index}")
        ts = h.get("Timestamp", "")
        out.append(U.LMDatasetSI(
            uid=U.make_uid("LM", name, ts, str(p), str(t.index)),
            sample_id=U.infer_sample_id(name, str(p)),
            name=name,
            thickness_m=thick_m,
            area_m2=area_m2,
            status=int(float(h.get("Measurement Status", "0"))),
            timestamp=ts,
            source=str(p),
            table_index=t.index,
            headers=dict(h),
            v_v=a[:, 0],
            j_leak_am2=U.uA_cm2_to_A_m2(a[:, 1]),
            j_med_am2=U.uA_cm2_to_A_m2(a[:, 2]),
            i_range=a[:, 3],
            point_status=a[:, 4],
        ))
    return out


def parse_tfc_si(path: Path | str) -> list[U.CVMSummarySI]:
    p = Path(path)
    _, tables = read_aix_tables(p, allowed_types=("CV","CVM"))
    out = []
    for table in tables:
        h = table.headers
        if table.module and table.module != "CVM":
            raise ValueError(f"第 {table.index} 表不是 CVM 记录")
        pairs = list(zip(table.col_names,table.col_units))
        required = [("Bias","V"),("C","F"),("tan(delta)","1")]
        if ("d33","nm/V") in pairs:
            required += [("d33","nm/V"),("phi33","deg")]
        if any(pairs.count(item)!=1 for item in required) or ("d33" in table.col_names and len(required)==3):
            raise ValueError(f"CVM 第 {table.index} 表的列名或单位不受支持")
        rows = []
        for row in table.data[:,[pairs.index(item) for item in required]]:
            d,phase = (row[3]*1e-9,row[4]) if len(row)==5 else (np.nan,np.nan)
            rows.append((float(row[0]),float(row[1]),float(row[2]),float(d),float(phase)))
        name = h.get("SampleName") or f"{p.stem}-{table.index}"
        ts = h.get("Timestamp","")
        out.append(U.CVMSummarySI(
            uid=U.make_uid("CVM",name,ts,str(p),str(table.index)),
            sample_id=U.infer_sample_id(name,str(p)),name=name,
            eps_r=float(h.get("EpsAv [1]","nan")),
            d33_av_mv=float(h.get("d33av [nm/V]","nan"))*1e-9,
            tan_d_av=float(h.get("TanDav [1]","nan")),
            status=int(h.get("Measurement Status","0")),timestamp=ts,
            source=str(p),table_index=table.index,bias_rows=tuple(rows)))
    return out
