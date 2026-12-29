"""R2 分析核心：.dat 解析、交流导电扣除、Pr/Ec/面积、Q 拟合、诊断。

漏电扣除：P_corr = P1 - ∫V dt /(A·R2)
极化参考三种模式（由用户选择）：
  low_inc  低场增量模式：z = P1 - (leak - mean(leak))，保留仪器 P1 增量基准
  low_abs  低场绝对极化模式：z = P0 + P1 - (leak - mean(leak))，以手动输入 P0 为基准并做 P0 约束 Q 拟合
  bipolar  高场双极模式：z = (P1 - leak) - (max+min)/2，极值居中
Q：S = D1/h 对 P、P² 的回归；高场可逆拟合按入峰/离峰四支路在 P² 区间内做 S–P² 线性拟合。
"""
from __future__ import annotations

import csv
import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

import numpy as np

import r2units as U
from r2units import HarmonicSummary

PRESET_R2 = [np.inf, 100, 30, 15, 10, 5, 3, 2, 1, 0.5, 0.2, 0.1, 0.05, 0.0201]
EPS0 = U.EPS0_F_M            # 真空介电常数 (F/m)
D_STAR_UC = U.D_STAR_UC_CM2  # Katsouras 耦合尺度 D* = 1 μC/cm² = 0.01 C/m²
DOMAIN_NAME = "电位移 D 域"
DOMAIN_FORMULA = "S = Q_D·D²，d_ES = 2·Q_D·ε₀·εr·D₀"
GRADE_LABELS = {
    "pass": "通过",
    "exploratory": "探索性(未通)",
    "invalid": "无效",
}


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
MODES = {
    "low_inc": "低场增量模式",
    "low_abs": "低场绝对极化模式",
    "bipolar": "高场双极模式",
}
_LEGACY_MODES = {"leakmean": "low_inc", "none": "low_abs", "center": "bipolar"}
METHODS = {"p2": "高P²四支路可逆拟合", "window": "|E|区间离峰表观斜率"}
DRIFTS = {
    "raw": "原始位移",
    "endpoint": "首尾线性去漂移",
    "unified": "整圈统一漂移项",
}


def normalize_mode(mode: str) -> str:
    mode = _LEGACY_MODES.get(mode, mode)
    return mode if mode in MODES else "bipolar"


def r2_label(r) -> str:
    return "∞" if not np.isfinite(r) else f"{r:g}"


def parse_r2(text: str) -> float:
    s = str(text).strip().lower().replace("gω", "").strip()
    if s in ("∞", "inf", "infinity", "无穷", "无穷大", ""):
        return float("inf")
    v = float(s)
    if v <= 0:
        raise ValueError("R2 必须为正数")
    return v


@dataclass(frozen=True)
class Options:
    emin: float = 100.0          # |E| 窗口（window 方法）
    emax: float = 160.0
    minpts: int = 10
    mode: str = "bipolar"        # 极化参考：low_inc / low_abs / bipolar
    p0: float = 0.0              # 手动输入 P0 (μC/cm²)，用于低场绝对极化模式
    init_zero: bool = False      # 低场模式：按初始支路 E=0 插值归零
    drift: str = "raw"           # 高场位移去漂移：raw / endpoint / unified
    method: str = "p2"           # 高场 Q 方法
    frac: float = 0.8            # P² ≥ frac·Pmax²
    hi_frac: float = 1.0         # P² ≤ hi_frac·Pmax²（默认 1.0 即 100%）
    custom: bool = False         # 使用自定义绝对 P² 区间
    plo: float = 0.0             # (μC/cm²)²
    phi: float = 0.0
    min_branch_pts: int = 8      # 可逆性判据
    min_r2: float = 0.95
    max_dq: float = 0.15
    max_gap: float = 0.10


@dataclass
class Record:
    name: str
    thickness_um: float
    area_mm2: float
    freq_hz: float
    amp_v: float
    t: np.ndarray
    v: np.ndarray            # V+ - V-  (V)
    p: np.ndarray            # P1 (μC/cm²)
    d: np.ndarray            # D1 (nm)
    status: int = 0
    timestamp: str = ""
    source: str = ""
    i: np.ndarray | None = None
    i_range: float = float("nan")   # 电流量程 (A)
    channel: str = "single"         # single / P1 / P2 / P3
    joint: bool = False
    note: str = ""

    @property
    def n(self) -> int:
        return len(self.t)

    @property
    def e_amp(self) -> float:
        return self.amp_v / self.thickness_um if self.thickness_um else float("nan")

    @property
    def is_zero_amp(self) -> bool:
        return abs(self.amp_v) < 1e-9

    @property
    def is_spliced_p1(self) -> bool:
        return self.channel == "P1"

    @property
    def has_current(self) -> bool:
        return self.i is not None and len(self.i) == self.n and bool(np.all(np.isfinite(self.i)))

    @property
    def is_near_irange(self) -> bool:
        return bool(self.has_current and np.isfinite(self.i_range) and float(np.max(np.abs(self.i))) >= 0.98 * self.i_range)

    @property
    def e_mvm(self) -> np.ndarray:
        return U.v_to_e_mvm(self.v, self.thickness_um) if self.thickness_um else np.full(self.n, np.nan)

    @property
    def s_raw(self) -> np.ndarray:
        return U.u_nm_to_strain(self.d, self.thickness_um) if self.thickness_um else np.full(self.n, np.nan)

    @property
    def s_pct(self) -> np.ndarray:
        return U.strain_to_pct(self.s_raw)

    def key(self):
        return (self.name, self.timestamp, Path(self.source).name)

    def to_json(self) -> dict:
        return dict(
            name=self.name, thickness_um=self.thickness_um, area_mm2=self.area_mm2,
            freq_hz=self.freq_hz, amp_v=self.amp_v, status=self.status,
            timestamp=self.timestamp, source=self.source, joint=self.joint, note=self.note,
            i_range=None if not np.isfinite(self.i_range) else self.i_range,
            channel=self.channel,
            t=self.t.tolist(), v=self.v.tolist(), p=self.p.tolist(), d=self.d.tolist(),
            i=None if self.i is None else self.i.tolist(),
        )

    @staticmethod
    def from_json(o: dict) -> "Record":
        ir = o.get("i_range")
        return Record(
            name=o["name"], thickness_um=o["thickness_um"], area_mm2=o["area_mm2"],
            freq_hz=o["freq_hz"], amp_v=o["amp_v"], status=o.get("status", 0),
            timestamp=o.get("timestamp", ""), source=o.get("source", ""),
            joint=o.get("joint", False), note=o.get("note", ""),
            i_range=float("nan") if ir is None else float(ir),
            channel=o.get("channel", "single"),
            t=np.array(o["t"], float), v=np.array(o["v"], float),
            p=np.array(o["p"], float), d=np.array(o["d"], float),
            i=None if o.get("i") is None else np.array(o["i"], float),
        )


# ---------------------------------------------------------------- 解析
def _num(s, default=float("nan")):
    m = re.search(r"[-+]?\d+\.?\d*(?:[eE][-+]?\d+)?", str(s))
    return float(m.group()) if m else default


def _irange(s: str) -> float:
    m = re.search(r"\(\s*([\d.]+)\s*([mμunp]?)A\s*\)", s or "")
    if not m:
        return float("nan")
    return float(m.group(1)) * {"": 1, "m": 1e-3, "μ": 1e-6, "u": 1e-6, "n": 1e-9, "p": 1e-12}[m.group(2)]



def parse_tfz(path) -> list[Record]:
    """Read aixPlorer AIX-TFA PZM single-loop tables with named, unit-checked channels."""
    path = Path(path)
    _, tables = U.read_aix_tables(path, allowed_types=("Piezo",))
    out: list[Record] = []
    required = {"Time": "s", "V+": "V", "V-": "V", "P1": "uC/cm2", "D1": "nm", "I1": "A"}
    for tbl in tables:
        h = tbl.headers
        if tbl.data.shape[1] != 13 or tbl.module != "PZM" or h.get("SingleLoop") != "YES":
            raise ValueError(f"第 {tbl.index} 表不是支持的 13 列 PZM 单回线，请导出 DAT")
        sample_name = h.get("SampleName", f"table{tbl.index}")
        names, units = tbl.col_names, tbl.col_units
        if len(set(names)) != len(names) or not required.items() <= dict(zip(names, units)).items():
            raise ValueError("TFZ 列名或单位不匹配")
        a = dict(zip(names, tbl.data.T))
        if not all(np.isfinite(a[k]).all() for k in required) or np.any(np.diff(a["Time"]) <= 0):
            raise ValueError(f"第 {tbl.index} 表存在无效波形或非递增时间")
        dims = [float(h[k]) for k in ("Thickness [nm]", "Area [mm2]", "Hysteresis Frequency [Hz]", "Hysteresis Amplitude [V]")]
        if not np.isfinite(dims).all() or min(dims[:3]) <= 0:
            raise ValueError("TFZ 厚度、面积或频率无效")
        out.append(Record(
            name=sample_name,
            thickness_um=U.nm_to_um(dims[0]),
            area_mm2=dims[1],
            freq_hz=dims[2],
            amp_v=dims[3],
            t=a["Time"],
            v=a["V+"],
            p=a["P1"],
            d=a["D1"],
            i=a["I1"],
            status=int(h["Measurement Status"]),
            timestamp=h.get("Timestamp", ""),
            source=str(path),
            i_range=_irange(h.get("Current Range", "")),
            note=f"TFZ 单圈(V+) #{tbl.index} " + h.get("Error", ""),
        ))
    return out


def parse_dat(path) -> list[Record]:
    """解析 aixPlorer 导出的 .dat，返回所有含 Time/V+/P1 列的表。"""
    path = Path(path)
    from io_layer.parsers.aix_dat import safe_lines
    lines = list(safe_lines(path))
    out: list[Record] = []
    hdr: dict[str, str] = {}
    k = 0
    while k < len(lines):
        ln = lines[k]
        if ln.startswith("Time [") and "\t" in ln:
            cols = [c.strip() for c in ln.split("\t") if c.strip()]
            j = k + 1
            rows = []
            while j < len(lines) and re.match(r"^\s*[-+0-9.]", lines[j]):
                parts = lines[j].split()
                if len(parts) >= len(cols):
                    rows.append([float(x) for x in parts[: len(cols)]])
                j += 1
            k = j
            if rows and "V+ [V]" in cols and "P1 [uC/cm2]" in cols:
                base_name = hdr.get("SampleName", f"table{len(out) + 1}")
                a = np.array(rows).T
                col = {c: a[n] for n, c in enumerate(cols)}
                vp = col["V+ [V]"]
                vm = col.get("V- [V]", np.zeros_like(vp))
                h_um = U.nm_to_um(_num(hdr.get("Thickness [nm]", "nan")))
                area = _num(hdr.get("Area [mm2]", "nan"))
                freq = _num(hdr.get("Hysteresis Frequency [Hz]", "nan"))
                amp = _num(hdr.get("Hysteresis Amplitude [V]", "0"), 0.0)
                st = int(_num(hdr.get("Measurement Status", "0"), 0))
                ts = hdr.get("Timestamp", "")
                irg = _irange(hdr.get("Current Range", ""))
                t_arr = col["Time [s]"]
                is_single = hdr.get("SingleLoop", "").strip().upper() == "YES" or float(np.max(np.abs(vm))) < 1e-6
                has_3loop = (not is_single) and ("P2 [uC/cm2]" in col) and ("P3 [uC/cm2]" in col)
                if has_3loop:
                    half = (len(t_arr) - 1) // 2
                    v1 = np.r_[vm[half:2 * half], vp[half:]] if 2 * half < len(t_arr) else vp
                    specs = [
                        ("P1", f"{base_name} [P1拼接]", v1, col["P1 [uC/cm2]"],
                         col.get("D1 [nm]", np.full(len(t_arr), np.nan)), col.get("I1 [A]"), "三回线·P1/D1拼接闭合"),
                        ("P2", f"{base_name} [P2-Pulse1]", vp, col["P2 [uC/cm2]"],
                         col.get("D2 [nm]", np.full(len(t_arr), np.nan)), col.get("I2 [A]"), "三回线·Pulse1(V+)"),
                        ("P3", f"{base_name} [P3-Pulse3]", vm, col["P3 [uC/cm2]"],
                         col.get("D3 [nm]", np.full(len(t_arr), np.nan)), col.get("I3 [A]"), "三回线·Pulse3(V-)"),
                    ]
                else:
                    specs = [
                        ("single", base_name, vp, col["P1 [uC/cm2]"],
                         col.get("D1 [nm]", np.full(len(t_arr), np.nan)), col.get("I1 [A]"), "单圈(V+)"),
                    ]
                for ch, nm, vv, pp, dd, ii, nt in specs:
                    out.append(Record(
                        name=nm, thickness_um=h_um, area_mm2=area, freq_hz=freq, amp_v=amp,
                        t=t_arr, v=vv, p=pp, d=dd, status=st, timestamp=ts, source=str(path),
                        i=ii, i_range=irg, channel=ch, note=nt,
                    ))
            hdr = {}
            continue
        if ": " in ln:
            key, val = ln.split(": ", 1)
            hdr[key.strip()] = val.strip()
        k += 1
    return out


def parse_pzm_csv(
    path,
    thickness_um: float | None = None,
    area_mm2: float | None = None,
    freq_hz: float | None = None,
    name: str | None = None,
) -> list[Record]:
    """解析单圈 PZM CSV（如 Sample88-High.csv、synthetic_pe_loop.csv），自动识别单位并转规范内部单位。"""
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

    def pick_col(candidates):
        for cand in candidates:
            if cand in cols_map:
                return cols_map[cand], cand
        return None, None

    t_col, t_key = pick_col(("t_s", "time_s", "time [s]", "t_ms", "time_ms", "t_us", "time_us", "time"))
    v_col, _ = pick_col(("v", "v_v", "v+ [v]", "voltage", "v_pos"))
    e_col, _ = pick_col(("e_mvm", "e [mv/m]", "e"))
    p_col, _ = pick_col(("p1_uccm2", "p1_uc_cm2", "p_uc_cm2", "d_uccm2", "d_uc_cm2", "p1_raw_uccm2", "p1 [uc/cm2]", "p", "d"))
    u_col, u_key = pick_col(("u_nm", "d_nm", "d1_raw_nm", "d1 [nm]", "u_meas_nm", "s_percent", "s_raw"))
    i_col, i_key = pick_col(("i_a", "i1 [a]", "i_ma", "i_ua", "i"))

    if not p_col or (not v_col and not e_col):
        raise ValueError("CSV 缺少必需列（需包含 V/E_MVm 及 P1/P/D 列）")

    rows = list(reader)
    if len(rows) < 8:
        raise ValueError("CSV 有效采样点不足 (<8)")

    def col_arr(cname):
        return np.array([float(r[cname]) for r in rows], dtype=float)

    h_um = float(thickness_um) if thickness_um is not None else meta.get("thickness_um", 8.0)
    a_mm2 = float(area_mm2) if area_mm2 is not None else meta.get("area_mm2", 7.069)

    p_arr = col_arr(p_col)
    v_arr = col_arr(v_col) if v_col else col_arr(e_col) * h_um
    if u_col:
        u_raw = col_arr(u_col)
        if u_key == "s_percent":
            d_arr = U.strain_to_u_nm(U.pct_to_strain(u_raw), h_um)
        elif u_key == "s_raw":
            d_arr = U.strain_to_u_nm(u_raw, h_um)
        else:
            d_arr = u_raw
    else:
        d_arr = np.full(len(v_arr), np.nan)

    if i_col:
        i_raw = col_arr(i_col)
        if i_key == "i_ma":
            i_arr = U.mA_to_A(i_raw)
        elif i_key == "i_ua":
            i_arr = U.uA_to_A(i_raw)
        else:
            i_arr = i_raw
    else:
        i_arr = None

    if t_col:
        t_raw = col_arr(t_col)
        if t_key in ("t_ms", "time_ms"):
            t_arr = U.ms_to_s(t_raw)
        elif t_key in ("t_us", "time_us"):
            t_arr = U.us_to_s(t_raw)
        else:
            t_arr = t_raw
    else:
        f_tmp = float(freq_hz) if freq_hz is not None else meta.get("freq_hz", 100.0)
        t_arr = np.arange(len(v_arr), dtype=float) / (f_tmp * (len(v_arr) - 1))

    if freq_hz is not None:
        f_hz = float(freq_hz)
    elif "freq_hz" in meta:
        f_hz = float(meta["freq_hz"])
    elif t_arr[-1] > t_arr[0]:
        f_hz = round(1.0 / float(t_arr[-1] - t_arr[0]), 6)
    else:
        f_hz = 100.0

    amp_v = float(np.max(np.abs(v_arr)))
    return [Record(
        name=rec_name,
        thickness_um=h_um,
        area_mm2=a_mm2,
        freq_hz=f_hz,
        amp_v=amp_v,
        t=t_arr,
        v=v_arr,
        p=p_arr,
        d=d_arr,
        i=i_arr,
        status=0,
        source=str(p),
        channel="single",
        note=f"CSV 导入 ({'含电流' if i_arr is not None else '无电流'})",
    )]


def parse_pasted(text: str, layout: str, t_unit: str = "s", i_unit: str = "uA", return_i: bool = False):
    """layout: 'V,P' | 'V,P,D' | 't,V,P' | 't,V,P,D' | 't,V,I,P,D' | 'V,I,P,D'。"""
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
    a = np.array(rows).T
    names = layout.split(",")
    if a.shape[0] < len(names):
        raise ValueError(f"数据只有 {a.shape[0]} 列，布局 {layout} 需要 {len(names)} 列")
    c = {n: a[i] for i, n in enumerate(names)}
    t_arr = c.get("t")
    if t_arr is not None:
        if t_unit == "ms":
            t_arr = U.ms_to_s(t_arr)
        elif t_unit == "us":
            t_arr = U.us_to_s(t_arr)
    i_arr = c.get("I")
    if i_arr is not None:
        if i_unit == "uA":
            i_arr = U.uA_to_A(i_arr)
        elif i_unit == "mA":
            i_arr = U.mA_to_A(i_arr)
    d_arr = c.get("D", np.full(a.shape[1], np.nan))
    if return_i:
        return t_arr, c["V"], c["P"], d_arr, i_arr
    return t_arr, c["V"], c["P"], d_arr


# ---------------------------------------------------------------- 计算
def _integ(y, t):
    return np.r_[0.0, np.cumsum((y[1:] + y[:-1]) / 2 * np.diff(t))]


def _init_zero_val(e, z):
    """在初始支路（0 到首个电场极值）内插值 E=0 对应的极化基准值。"""
    n = len(e)
    if n < 4:
        return z[0]
    first_ext = min(int(np.argmax(e)), int(np.argmin(e)))
    if first_ext < 1:
        first_ext = max(int(np.argmax(e)), int(np.argmin(e)))
    c = _crossings(e, z, 0, first_ext)
    if c:
        return float(c[0])
    if abs(e[0]) < 5.0 and e[1] != e[0]:
        return float(z[0] - e[0] * (z[1] - z[0]) / (e[1] - e[0]))
    return float(z[0])


def reference(p, leak, mode, p0: float = 0.0, e=None, init_zero: bool = False):
    """按极化参考模式得到扣除漏电后的极化（μC/cm²）。"""
    mode = normalize_mode(mode)
    if mode == "bipolar":
        z = p - leak
        return z - 0.5 * (z.max() + z.min())
    if init_zero and e is not None:
        z_raw = p - leak
        dp = z_raw - _init_zero_val(e, z_raw)
    else:
        dp = p - (leak - leak.mean())
    if mode == "low_abs":
        return dp + p0
    return dp


def leak_term(rec: Record, r2: float) -> np.ndarray:
    if rec.is_spliced_p1 or not np.isfinite(r2):
        return np.zeros(rec.n)
    return U.integ_v_to_leak_uC_cm2(_integ(rec.v, rec.t), rec.area_mm2, r2)


def compute_z(rec: Record, r2: float, mode: str = "bipolar", p0: float = 0.0, init_zero: bool = False) -> np.ndarray:
    e = rec.v / rec.thickness_um if rec.thickness_um else None
    return reference(rec.p, leak_term(rec, r2), mode, p0, e=e, init_zero=init_zero)


def _crossings(x, y, a, b):
    """x 在索引区间 [a,b] 内的过零点处 y 值列表。恰为零的采样点按符号变化只计一次。"""
    if b <= a:
        return []
    xs = x[a:b + 1]
    ys = y[a:b + 1]
    s = np.sign(xs)
    out = [ys[k] - xs[k] * (ys[k + 1] - ys[k]) / (xs[k + 1] - xs[k])
           for k in np.where(s[:-1] * s[1:] < 0)[0]]
    for k in np.where(s == 0)[0]:
        left = s[:k][s[:k] != 0]
        right = s[k + 1:][s[k + 1:] != 0]
        if len(left) == 0 or len(right) == 0 or left[-1] != right[0]:
            out.append(ys[k])
    return out


def _pick(x, y, ranges, notes, label):
    """按优先级在若干区间中取唯一交点。"""
    for a, b in ranges:
        c = _crossings(x, y, a, b)
        if len(c) == 1:
            return c[0]
        if len(c) > 1:
            notes.append(f"{label}有多个交点")
            return np.nan
    notes.append(f"{label}无交点")
    return np.nan


@dataclass
class Result:
    r2: float
    e: np.ndarray
    p_raw: np.ndarray
    leak: np.ndarray
    p_corr: np.ndarray
    pr: float = np.nan
    pr_down: float = np.nan
    pr_up: float = np.nan
    p_offset: float = np.nan
    ec: float = np.nan
    ec_down: float = np.nan
    ec_up: float = np.nan
    e_bias: float = np.nan
    area: float = np.nan
    closure: float = np.nan        # 首尾极化差 / 极化峰峰
    cross_notes: tuple = ()
    q_full: float = np.nan
    q_full_rms: float = np.nan
    lin_full: float = np.nan
    fit_full: np.ndarray | None = None
    q_con: float = np.nan          # P0 约束拟合 Q33（S = c + kt + Q·P_abs²）
    q_con_rms: float = np.nan      # nm
    q_con_se: float = np.nan
    fit_con: np.ndarray | None = None   # [c0, k, Q_con]
    q_pos: float = np.nan          # 正侧：p2 方法为入/离峰均线斜率；window 方法为离峰斜率
    q_neg: float = np.nan
    q_pos_ok: bool | None = None
    q_neg_ok: bool | None = None
    q_pos_n: int = 0
    q_neg_n: int = 0
    q_pos_r2: float = np.nan
    q_neg_r2: float = np.nan
    idx_pos: np.ndarray | None = None
    idx_neg: np.ndarray | None = None
    fit_pos: tuple | None = None
    fit_neg: tuple | None = None
    p2: dict | None = None         # {"pos": {...}, "neg": {...}}
    s_hf: np.ndarray | None = None # 高场分析实际使用的应变（含可选去漂移）
    drift_nm: float = np.nan       # 高场整周期线性漂移量 (nm)


def _p2_side(P, S, hn, sg, opt: Options):
    """Liu 高场可逆区单极性拟合：从本侧峰值沿时间向两端连续单调搜索入峰、离峰支路。

    不跨折返、不外推、不静默截短窗口。
    在 [lo, hi] 上用 101 个等间距 D² 点插值，两支 S 算术平均后带截距线性拟合。
    P 单位 C/m²，S 无量纲，斜率直接为 Q (m⁴/C²)。
    """
    n = len(P)
    s = sg * P
    pk = int(np.argmax(s))
    if not np.isfinite(s[pk]) or s[pk] <= 0:
        return {"status": "无该极性极化", "ok": False}
    X = P * P
    b = float(X[pk])
    if opt.custom:
        lo, hi = opt.plo * 1e-4, opt.phi * 1e-4          # (μC/cm²)² → (C/m²)²
        if lo < 0 or hi <= lo:
            return {"status": "自定义D²区间无效", "ok": False, "pk": pk, "lo": lo, "hi": hi}
        if hi > b + 1e-12:
            return {"status": "窗口上限超过本侧峰值", "ok": False, "pk": pk, "lo": lo, "hi": hi}
    else:
        lo, hi = opt.frac * b, min(opt.hi_frac, 1.0) * b
        if lo < 0 or hi <= lo:
            return {"status": "窗口区间无效（下限须小于上限）", "ok": False, "pk": pk, "lo": lo, "hi": hi}

    walks = {}
    cov_reasons = []
    raw_in_win = {}
    for tag, d, nm in (("in", -1, "入峰"), ("out", 1, "离峰")):
        i = pk
        idx = [pk]
        while 0 <= i + d < n and sg * P[i + d] > 0 and X[i + d] < X[i]:
            i += d
            idx.append(i)
            if X[i] <= lo:
                break
        walks[tag] = idx
        j = np.array(idx[1:], dtype=int)
        if len(j):
            j = j[(X[j] >= lo) & (X[j] <= hi + 1e-15)]
        raw_in_win[tag] = j
        if X[i] > lo:
            if not (0 <= i + d < n):
                why = "抵达边界"
            elif sg * P[i + d] <= 0:
                why = "极化反号"
            else:
                why = "遇到非单调折返"
            cov_reasons.append(f"{nm}未连续单调覆盖下限({why})")

    r = {
        "pk": pk, "lo": lo, "hi": hi, "cl": lo, "ch": hi,
        "idx_in": raw_in_win["in"], "idx_out": raw_in_win["out"],
        "n_in": int(len(raw_in_win["in"])), "n_out": int(len(raw_in_win["out"])),
        "mono": len(cov_reasons) == 0, "ok": False, "status": "",
    }
    if cov_reasons:
        r["status"] = "未通过：" + "，".join(cov_reasons)
        return r
    if min(r["n_in"], r["n_out"]) < 3:
        r["status"] = "未通过：窗口内支路原始点数不足(<3)"
        return r

    G = np.linspace(lo, hi, 101)
    q, r2s, ys, fits = {}, {}, {}, {}
    for tag in ("in", "out"):
        w_rev = walks[tag][::-1]                  # 严格递增 D²，无需排序
        ys[tag] = np.interp(G, X[w_rev], S[w_rev])
        j = raw_in_win[tag]
        sl, ic = np.polyfit(X[j], S[j], 1)
        var = float(np.var(S[j]))
        q[tag], fits[tag] = float(sl), (float(sl), float(ic))
        r2s[tag] = 1.0 - float(np.var(S[j] - (sl * X[j] + ic))) / var if var > 0 else np.nan

    y_mean = 0.5 * (ys["in"] + ys["out"])
    qmean, icmean = np.polyfit(G, y_mean, 1)
    qmean, icmean = float(qmean), float(icmean)
    var_m = float(np.var(y_mean))
    r2_mean = 1.0 - float(np.var(y_mean - (qmean * G + icmean))) / var_m if var_m > 0 else np.nan
    gap_s = float(np.sqrt(np.mean((ys["in"] - ys["out"]) ** 2)))
    gap_nm = gap_s * hn
    ptp_m = float(np.ptp(y_mean))
    rel = gap_s / ptp_m if ptp_m > 0 else np.nan
    dq = abs(q["in"] - q["out"]) / abs(qmean) if (np.isfinite(qmean) and abs(qmean) > 1e-12) else np.nan

    ok = (
        min(r["n_in"], r["n_out"]) >= opt.min_branch_pts
        and np.isfinite(r2s["in"]) and np.isfinite(r2s["out"])
        and min(r2s["in"], r2s["out"]) > opt.min_r2
        and np.isfinite(rel) and rel < opt.max_gap
        and np.isfinite(dq) and dq < opt.max_dq
    )
    reasons = []
    if min(r["n_in"], r["n_out"]) < opt.min_branch_pts:
        reasons.append(f"点数<{opt.min_branch_pts}")
    if not (np.isfinite(r2s["in"]) and np.isfinite(r2s["out"]) and min(r2s["in"], r2s["out"]) > opt.min_r2):
        reasons.append(f"R²≤{opt.min_r2:g}")
    if not np.isfinite(rel):
        reasons.append("均线幅值为零")
    elif rel >= opt.max_gap:
        reasons.append(f"相对间距 {rel * 100:.2f}%")
    if not np.isfinite(dq):
        reasons.append("均线斜率为零")
    elif dq >= opt.max_dq:
        reasons.append(f"斜率差 {dq * 100:.2f}%")

    r.update(
        q_in=q["in"], q_out=q["out"], q_mean=qmean,
        ic_in=fits["in"][1], ic_out=fits["out"][1], ic_mean=icmean,
        r2_in=r2s["in"], r2_out=r2s["out"], r2_mean=r2_mean,
        gap_nm=gap_nm, rel_gap=rel, dq=dq, ok=bool(ok),
        fits=fits, fit_mean=(qmean, icmean),
        g=G, ys_in=ys["in"], ys_out=ys["out"], y_mean=y_mean,
        status="通过" if ok else "未通过：" + "，".join(reasons),
    )
    return r


def compute(rec: Record, r2: float, opt: Options | None = None) -> Result:
    opt = opt or Options()
    t, v, p, u = rec.t, rec.v, rec.p, rec.d
    h = rec.thickness_um
    e = v / h                                  # V/μm = MV/m
    leak = leak_term(rec, r2)
    mode = normalize_mode(opt.mode)
    z = reference(p, leak, mode, opt.p0, e=e, init_zero=opt.init_zero)
    p_raw = reference(p, np.zeros_like(p), mode, opt.p0, e=e, init_zero=opt.init_zero)
    res = Result(r2=r2, e=e, p_raw=p_raw, leak=leak, p_corr=z)
    n = len(t)
    if n < 8 or not np.all(np.isfinite(e)):
        return res
    rng = np.ptp(z)
    res.closure = abs(z[-1] - z[0]) / rng if rng > 0 else np.nan
    notes: list[str] = []
    if rec.is_spliced_p1:
        notes.append("P1拼接通道已停用自动漏电扣除及Pr/Ec/面积（请查看P2/P3独立脉冲）")
        res.cross_notes = tuple(notes)
    else:
        ipk, itr = int(np.argmax(e)), int(np.argmin(e))
        if ipk < itr:                       # 先正后负：降支 [ipk,itr]；升支先末段再首段
            desc = [(ipk, itr)]
            asc = [(itr, n - 1), (0, ipk)]
        else:                               # 先负后正
            asc = [(itr, ipk)]
            desc = [(ipk, n - 1), (0, itr)]
        a_ = _pick(e, z, desc, notes, "降支零场")
        b_ = _pick(e, z, asc, notes, "升支零场")
        step_end = max(1.0, abs(e[-1] - e[-2]))
        if np.isnan(b_) and abs(e[-1]) < step_end and e[-1] != e[-2] and e[-1] > e[-2]:
            b_ = z[-1] - e[-1] * (z[-1] - z[-2]) / (e[-1] - e[-2])
            if "升支零场无交点" in notes:
                notes.remove("升支零场无交点")
        if np.isnan(a_) and abs(e[-1]) < step_end and e[-1] != e[-2] and e[-1] < e[-2]:
            a_ = z[-1] - e[-1] * (z[-1] - z[-2]) / (e[-1] - e[-2])
            if "降支零场无交点" in notes:
                notes.remove("降支零场无交点")
        c_ = _pick(z, e, desc, notes, "降支极化过零")
        d_ = _pick(z, e, asc, notes, "升支极化过零")
        res.cross_notes = tuple(notes)
        res.pr_down, res.pr_up = a_, b_
        res.pr, res.p_offset = (a_ - b_) / 2, (a_ + b_) / 2
        res.ec_down, res.ec_up = c_, d_
        res.ec, res.e_bias = (d_ - c_) / 2, (c_ + d_) / 2
        res.area = U.loop_area_kJ_m3(e, z)
    ipk, itr = int(np.argmax(e)), int(np.argmin(e))
    if np.all(np.isfinite(u)) and np.ptp(u) > 0:
        hn = h * 1000.0
        S = u / hn
        P = z * 0.01
        tt = t - t.mean()
        X = np.c_[np.ones(n), tt, P, P * P]
        try:
            c = np.linalg.lstsq(X, S, rcond=None)[0]
            res.q_full, res.lin_full, res.fit_full = c[3], c[2], c
            res.q_full_rms = float(np.std(S - X @ c) * hn)
        except np.linalg.LinAlgError:
            pass
        Xc = np.c_[np.ones(n), tt, P * P]
        try:
            cc, _, rank_c, _ = np.linalg.lstsq(Xc, S, rcond=None)
            rc = S - Xc @ cc
            res.q_con, res.fit_con = cc[2], cc
            res.q_con_rms = float(np.std(rc) * hn)
            dof_c = max(n - rank_c, 1)
            cov_c = (float(rc @ rc) / dof_c) * np.linalg.pinv(Xc.T @ Xc)
            res.q_con_se = float(np.sqrt(abs(cov_c[-1, -1])))
        except np.linalg.LinAlgError:
            pass
        # 高场位移去漂移（整圈统一处理，默认 raw 保留原始位移）
        S_hf = S
        if opt.drift == "endpoint" and t[-1] != t[0]:
            slope_s = (S[-1] - S[0]) / (t[-1] - t[0])
            S_hf = S - slope_s * (t - t[0])
            res.drift_nm = float((S[-1] - S[0]) * hn)
        elif opt.drift == "unified":
            fit_ref = res.fit_con if (mode == "low_abs" and res.fit_con is not None) else res.fit_full
            if fit_ref is not None:
                k_t = float(fit_ref[1])
                S_hf = S - k_t * tt
                res.drift_nm = float(k_t * (t[-1] - t[0]) * hn)
        else:
            res.drift_nm = 0.0
        res.s_hf = S_hf
        if opt.method == "p2":
            res.p2 = {}
            for sg, tag in ((1, "pos"), (-1, "neg")):
                r = _p2_side(P, S_hf, hn, sg, opt)
                res.p2[tag] = r
                if "q_mean" in r:
                    setattr(res, "q_" + tag, r["q_mean"])
                    setattr(res, "q_%s_ok" % tag, r["ok"])
                    setattr(res, "q_%s_n" % tag, r["n_in"] + r["n_out"])
                    setattr(res, "q_%s_r2" % tag, min(r["r2_in"], r["r2_out"]))
        else:
            for tag, pkidx in (("pos", ipk), ("neg", itr)):
                seg = np.arange(pkidx, min(pkidx + n // 4 + 1, n))
                m = seg[(np.abs(e[seg]) >= opt.emin) & (np.abs(e[seg]) <= opt.emax)]
                if len(m) > opt.minpts:
                    x, y = P[m] ** 2, S_hf[m]
                    sl, ic = np.polyfit(x, y, 1)
                    ss = np.var(y)
                    setattr(res, "q_" + tag, sl)
                    setattr(res, "idx_" + tag, m)
                    setattr(res, "fit_" + tag, (sl, ic))
                    setattr(res, "q_%s_n" % tag, len(m))
                    setattr(res, "q_%s_r2" % tag, 1 - np.var(y - (sl * x + ic)) / ss if ss > 0 else np.nan)
    return res


# ---------------------------------------------------------------- 联合回归
@dataclass
class JointResult:
    q: float
    lin: float
    p0_fit: float            # μC/cm²  = a/(2b)·100
    rms_nm: float
    se_q: float
    se_lin: float
    ci_q: tuple
    ci_lin: tuple
    corr: float              # a,b 相关系数
    cond: float              # 列归一化后设计矩阵条件数
    dof: int
    names: list
    loop_rms: list           # 各圈残差 RMS (nm)
    loop_q: list             # 各圈单独拟合 Q
    n: int
    q_con: float = np.nan    # P0 约束联合拟合 Q33（S_i = c_i + k_i t + Q·P_abs,i²）
    se_q_con: float = np.nan
    ci_q_con: tuple = (np.nan, np.nan)
    rms_con_nm: float = np.nan
    cond_con: float = np.nan
    dof_con: int = 0
    loop_rms_con: list | None = None
    loop_q_con: list | None = None


def joint_q(recs: list[Record], r2: float, mode: str = "bipolar", p0: float = 0.0, init_zero: bool = False) -> JointResult | None:
    mode = normalize_mode(mode)
    recs = [r for r in recs if np.all(np.isfinite(r.d)) and r.n > 8]
    if not recs:
        return None
    blocks, shared, shared_c, ys, hn = [], [], [], [], []
    for r in recs:
        P = compute_z(r, r2, mode, p0, init_zero=init_zero) * 0.01
        tt = r.t - r.t.mean()
        blocks.append(np.c_[np.ones(r.n), tt])
        shared.append(np.c_[P, P * P])
        shared_c.append(np.c_[P * P])
        ys.append(r.d / (r.thickness_um * 1000.0))
        hn.append(np.full(r.n, r.thickness_um * 1000.0))
    N = sum(r.n for r in recs)
    k = 2 * len(recs) + 2
    X = np.zeros((N, k))
    Xc = np.zeros((N, 2 * len(recs) + 1))
    o = 0
    for kk, (b, s, sc_col) in enumerate(zip(blocks, shared, shared_c)):
        m = len(b)
        X[o:o + m, 2 * kk:2 * kk + 2] = b
        X[o:o + m, -2:] = s
        Xc[o:o + m, 2 * kk:2 * kk + 2] = b
        Xc[o:o + m, -1:] = sc_col
        o += m
    y = np.hstack(ys)
    c, _, rank, _ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ c
    hh = np.hstack(hn)
    dof = max(N - rank, 1)
    s2 = float(resid @ resid) / dof
    cov = s2 * np.linalg.pinv(X.T @ X)
    se = np.sqrt(np.abs(np.diag(cov)))
    corr = cov[-2, -1] / (se[-2] * se[-1]) if se[-2] > 0 and se[-1] > 0 else np.nan
    sc = np.linalg.norm(X, axis=0)
    cond = float(np.linalg.cond(X / np.where(sc > 0, sc, 1)))

    # P0 约束联合拟合（共享唯一二次系数 Q）
    cc, _, rank_c, _ = np.linalg.lstsq(Xc, y, rcond=None)
    resid_c = y - Xc @ cc
    dof_c = max(N - rank_c, 1)
    s2_c = float(resid_c @ resid_c) / dof_c
    cov_c = s2_c * np.linalg.pinv(Xc.T @ Xc)
    se_qc = float(np.sqrt(abs(cov_c[-1, -1])))
    sc_c = np.linalg.norm(Xc, axis=0)
    cond_c = float(np.linalg.cond(Xc / np.where(sc_c > 0, sc_c, 1)))
    qc = float(cc[-1])

    lrms, lq, lrms_c, lq_c, o = [], [], [], [], 0
    for r, b in zip(recs, blocks):
        m = len(b)
        lrms.append(float(np.std(resid[o:o + m] * hh[o:o + m])))
        lrms_c.append(float(np.std(resid_c[o:o + m] * hh[o:o + m])))
        cr = compute(r, r2, Options(mode=mode, p0=p0, init_zero=init_zero))
        lq.append(cr.q_full)
        lq_c.append(cr.q_con)
        o += m
    q, a = c[-1], c[-2]
    return JointResult(
        q=q, lin=a, p0_fit=(a / (2 * q) * 100.0 if q else np.nan), rms_nm=float(np.std(resid * hh)),
        se_q=se[-1], se_lin=se[-2], ci_q=(q - 1.96 * se[-1], q + 1.96 * se[-1]),
        ci_lin=(a - 1.96 * se[-2], a + 1.96 * se[-2]), corr=corr, cond=cond, dof=dof,
        names=[r.name for r in recs], loop_rms=lrms, loop_q=lq, n=len(recs),
        q_con=qc, se_q_con=se_qc, ci_q_con=(qc - 1.96 * se_qc, qc + 1.96 * se_qc),
        rms_con_nm=float(np.std(resid_c * hh)), cond_con=cond_c, dof_con=dof_c,
        loop_rms_con=lrms_c, loop_q_con=lq_c)


def check_joint_warnings(recs: list[Record]) -> list[str]:
    """检查联合回归参与记录的异质性（仅提醒，不拦截计算）。"""
    if len(recs) <= 1:
        return []
    warns = []
    thicks = sorted({round(float(r.thickness_um), 4) for r in recs})
    if len(thicks) > 1:
        warns.append(f"含不同膜厚（{', '.join(f'{x:g}' for x in thicks)} μm）")
    areas = sorted({round(float(r.area_mm2), 4) for r in recs})
    if len(areas) > 1:
        warns.append(f"含不同电极面积（{', '.join(f'{x:g}' for x in areas)} mm²）")
    freqs = sorted({round(float(r.freq_hz), 4) for r in recs})
    if len(freqs) > 1:
        warns.append(f"含不同测试频率（{', '.join(f'{x:g}' for x in freqs)} Hz）")
    chs = sorted({r.channel or "single" for r in recs})
    if len(chs) > 1:
        warns.append(f"混用不同通道（{', '.join(chs)}）")
    srcs = sorted({Path(r.source).name for r in recs if r.source})
    if len(srcs) > 1:
        warns.append(f"来自 {len(srcs)} 个不同源文件（请确认样品与极化历史一致）")
    bad_n = sum(1 for r in recs if r.status != 0)
    if bad_n:
        warns.append(f"包含 {bad_n} 条仪器状态≠0 的记录")
    return warns


# ---------------------------------------------------------------- 诊断
def n_self_intersections(x, y, target=100) -> int:
    n = len(x)
    st = max(1, n // target)
    x, y = np.asarray(x)[::st], np.asarray(y)[::st]
    if len(x) < 5 or np.ptp(x) == 0 or np.ptp(y) == 0:
        return 0
    x, y = (x - x.min()) / np.ptp(x), (y - y.min()) / np.ptp(y)
    a, b = np.c_[x[:-1], y[:-1]], np.c_[x[1:], y[1:]]

    def ccw(A, B, Cc):
        return (Cc[..., 1] - A[..., 1]) * (B[..., 0] - A[..., 0]) - (B[..., 1] - A[..., 1]) * (Cc[..., 0] - A[..., 0])

    A, B, Cc, D = a[:, None], b[:, None], a[None], b[None]
    hit = (ccw(A, B, Cc) * ccw(A, B, D) < 0) & (ccw(Cc, D, A) * ccw(Cc, D, B) < 0)
    return int(np.triu(hit, 2).sum())


def diagnose(rec: Record, raw: Result, cor: Result, opt: Options) -> list[str]:
    out = []
    if rec.status != 0:
        out.append(f"仪器状态 {rec.status}")
    if rec.i is not None and np.isfinite(rec.i_range) and np.max(np.abs(rec.i)) >= 0.98 * rec.i_range:
        out.append("电流接近/超过量程")
    if np.isfinite(cor.area) and cor.area < 0:
        out.append("回线面积为负")
    if np.isfinite(cor.pr) and cor.pr < 0:
        out.append("Pr<0")
    elif np.isfinite(raw.pr) and np.isfinite(cor.pr) and raw.pr * cor.pr < 0:
        out.append("Pr 相对原始反号")
    out.extend(cor.cross_notes)
    nx = n_self_intersections(cor.e, cor.p_corr)
    if nx:
        out.append(f"回线自交 {nx} 处（含首尾重叠）")
    if np.isfinite(cor.closure) and cor.closure > 0.10:
        out.append(f"首尾极化差 {cor.closure * 100:.0f}%")
    if cor.p2:
        for tag, nm in (("pos", "正"), ("neg", "负")):
            r = cor.p2.get(tag, {})
            if r and r.get("status") not in ("通过", None) and r.get("status"):
                out.append(f"{nm}侧高P²支路：{r['status']}")
    return out


def overcorrect(res: Result, raw: Result | None = None) -> bool:
    if np.isfinite(res.area) and res.area < 0:
        return True
    if np.isfinite(res.pr) and res.pr < 0:
        return True
    return bool(raw is not None and np.isfinite(raw.pr) and np.isfinite(res.pr) and raw.pr * res.pr < 0)


# ---------------------------------------------------------------- 导出
POINT_COLS = ["Time[s]", "V[V]", "E[MV/m]", "P_raw[uC/cm2]", "P_raw_ref", "P_leak=intVdt/(A*R2)",
              "P_corrected_ref", "D1[nm]", "S=D1/h"]


def point_table(rec: Record, res: Result) -> np.ndarray:
    S = rec.d / (rec.thickness_um * 1000.0)
    return np.c_[rec.t, rec.v, res.e, rec.p, res.p_raw, res.leak, res.p_corr, rec.d, S]


def write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def write_xlsx(path, header, rows, title="data"):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = title[:31]
    ws.append(list(header))
    for r in rows:
        ws.append([None if (isinstance(x, float) and not np.isfinite(x)) else x for x in r])
    wb.save(path)


# ================================================================ 高场 Q33 提取与 d33 模型验证
def prepare_highfield_d(rec: Record, r2: float = np.inf, centered: bool = False):
    """高场电位移 D 预处理（不加手填 P0）。

    先按所选 R2 扣除漏电积分，再计算整条有符号 D 的正负峰值中心 c=(max D+min D)/2。
    centered=False 且 R2=∞ 时逐点等于原始 P1。
    返回 (d_used_uC, offset_applied_uC, peak_center_c_uC)。
    """
    leak = leak_term(rec, r2)
    d_base = rec.p - leak
    c_peak = 0.5 * (float(np.max(d_base)) + float(np.min(d_base)))
    if centered:
        # 与 reference(..., "bipolar") 数学等价，避免重复扣除
        d_used = reference(rec.p, leak, "bipolar")
        return d_used, c_peak, c_peak
    return d_base, 0.0, c_peak


def prepare_highfield_s(rec: Record, d_uC: np.ndarray, drift: str = "raw"):
    """高场应变 S = D1/h 及可选整圈统一去漂移。返回 (S_hf, drift_nm)。"""
    hn = rec.thickness_um * 1000.0
    S = rec.d / hn
    t = rec.t
    if not (np.all(np.isfinite(S)) and np.ptp(S) > 0):
        return S, np.nan
    if drift == "endpoint" and t[-1] != t[0]:
        slope = (S[-1] - S[0]) / (t[-1] - t[0])
        return S - slope * (t - t[0]), float((S[-1] - S[0]) * hn)
    if drift == "unified":
        tt = t - t.mean()
        P = d_uC * 0.01
        X = np.c_[np.ones(len(t)), tt, P, P * P]
        try:
            c = np.linalg.lstsq(X, S, rcond=None)[0]
            k_t = float(c[1])
            return S - k_t * tt, float(k_t * (t[-1] - t[0]) * hn)
        except np.linalg.LinAlgError:
            return S, np.nan
    return S, 0.0


@dataclass
class LiuResult:
    centered: bool
    r2: float
    drift: str
    cut: float
    offset_c: float          # 实际应用的居中偏移 (μC/cm²)，原始 D 时为 0
    peak_center_c: float     # 整条有符号 D 的 (max+min)/2 (μC/cm²)
    drift_nm: float
    d_uC: np.ndarray
    s_hf: np.ndarray
    pos: dict
    neg: dict
    hi_cut: float = 1.0
    custom: bool = False
    plo: float = 0.0
    phi: float = 0.0

    def side(self, polarity: str) -> dict:
        return self.pos if polarity == "pos" else self.neg

    def window_label(self) -> str:
        if self.custom:
            return f"D²={self.plo:g}–{self.phi:g}"
        return f"{self.cut * 100:g}%–{self.hi_cut * 100:g}%"


def fit_liu(
    rec: Record,
    r2: float = np.inf,
    cut: float = 0.70,
    centered: bool = False,
    drift: str = "raw",
    min_branch_pts: int = 8,
    min_r2: float = 0.95,
    max_dq: float = 0.15,
    max_gap: float = 0.10,
    custom: bool = False,
    plo: float = 0.0,
    phi: float = 0.0,
    hi_cut: float = 1.0,
) -> LiuResult:
    """Liu 高场可逆区正/负双极性拟合。支持相对百分比区间 [cut, hi_cut] 或自定义绝对 D² 区间 [plo, phi]。"""
    d_uC, c_used, c_peak = prepare_highfield_d(rec, r2=r2, centered=centered)
    s_hf, drift_nm = prepare_highfield_s(rec, d_uC, drift=drift)
    hn = rec.thickness_um * 1000.0
    if not (np.all(np.isfinite(d_uC)) and np.all(np.isfinite(s_hf)) and np.ptp(s_hf) > 0):
        empty = {"status": "缺少有效位移或极化数据", "ok": False}
        return LiuResult(
            centered, r2, drift, cut, c_used, c_peak, drift_nm, d_uC, s_hf,
            dict(empty), dict(empty), hi_cut=hi_cut, custom=custom, plo=plo, phi=phi,
        )
    opt = Options(
        frac=cut, hi_frac=hi_cut, custom=custom, plo=plo, phi=phi,
        min_branch_pts=min_branch_pts, min_r2=min_r2, max_dq=max_dq, max_gap=max_gap,
    )
    D_si = d_uC * 0.01
    pos = _p2_side(D_si, s_hf, hn, 1, opt)
    neg = _p2_side(D_si, s_hf, hn, -1, opt)
    return LiuResult(
        centered, r2, drift, cut, c_used, c_peak, drift_nm, d_uC, s_hf,
        pos, neg, hi_cut=hi_cut, custom=custom, plo=plo, phi=phi,
    )


def scan_liu_windows(
    rec: Record,
    r2: float = np.inf,
    centered: bool = False,
    drift: str = "raw",
    cuts=None,
    min_branch_pts: int = 8,
    min_r2: float = 0.95,
    max_dq: float = 0.15,
    max_gap: float = 0.10,
) -> list[dict]:
    """扫描多个 D² 窗口下限（如 50%–90%），返回正负侧结果列表。"""
    cuts = list(cuts) if cuts is not None else [k / 100.0 for k in range(50, 91, 5)]
    out = []
    for c in cuts:
        lr = fit_liu(
            rec, r2=r2, cut=c, centered=centered, drift=drift,
            min_branch_pts=min_branch_pts, min_r2=min_r2, max_dq=max_dq, max_gap=max_gap,
        )
        for pol, s in (("pos", lr.pos), ("neg", lr.neg)):
            out.append({
                "cut_pct": c * 100.0,
                "polarity": pol,
                "lo_uC2": s.get("lo", np.nan) * 1e4 if "lo" in s else np.nan,
                "hi_uC2": s.get("hi", np.nan) * 1e4 if "hi" in s else np.nan,
                "n_in": s.get("n_in", 0),
                "n_out": s.get("n_out", 0),
                "q_in": s.get("q_in", np.nan),
                "q_out": s.get("q_out", np.nan),
                "r2_in": s.get("r2_in", np.nan),
                "r2_out": s.get("r2_out", np.nan),
                "q_mean": s.get("q_mean", np.nan),
                "gap_nm": s.get("gap_nm", np.nan),
                "rel_gap_pct": s.get("rel_gap", np.nan) * 100.0 if np.isfinite(s.get("rel_gap", np.nan)) else np.nan,
                "dq_pct": s.get("dq", np.nan) * 100.0 if np.isfinite(s.get("dq", np.nan)) else np.nan,
                "ok": bool(s.get("ok", False)),
                "status": s.get("status", ""),
            })
    return out


@dataclass
class KatsourasResult:
    centered: bool
    r2: float
    drift: str
    offset_c: float          # 实际应用的居中偏移 (μC/cm²)
    peak_center_c: float
    drift_nm: float
    d_star_uC: float
    n_valid: int
    d_uC: np.ndarray
    e_mvm: np.ndarray
    s_hf: np.ndarray
    # 全圈纯电致伸缩基准：S = S0_A + Q_A · D²
    s0_a: float = np.nan
    q_a: float = np.nan
    r2_a: float = np.nan
    rmse_a_nm: float = np.nan
    s_pred_a: np.ndarray | None = None
    resid_a_nm: np.ndarray | None = None
    rank_a: int = 0
    ok_a: bool = False
    # Katsouras 全圈联合模型：S = S0_K + Q_K · D² + d_c · (E p̂)
    s0_k: float = np.nan
    q_k: float = np.nan
    d_c: float = np.nan      # pm/V（保留符号）
    r2_k: float = np.nan
    rmse_k_nm: float = np.nan
    s_pred_k: np.ndarray | None = None
    resid_k_nm: np.ndarray | None = None
    rank_k: int = 0
    cond_k: float = np.nan
    ok_k: bool = False
    note: str = ""


def fit_katsouras(
    rec: Record,
    r2: float = np.inf,
    centered: bool = False,
    drift: str = "raw",
    d_star_uC: float = D_STAR_UC,
    excluded_indices=(),
) -> KatsourasResult:
    """Katsouras 全圈联合拟合与同点同截距纯电致伸缩全圈基准拟合。

    使用实测 D 完整时序一次最小二乘回归（含常数截距），在完整时序预处理后排除手动标记点。
    耦合项：E·p̂ = |E|·tanh(D / D*)，D* = 1 μC/cm² = 0.01 C/m²。
    E 以 MV/m 输入，耦合列乘 1e-6 后回归系数直接为 d_c (pm/V)。
    """
    d_uC, c_used, c_peak = prepare_highfield_d(rec, r2=r2, centered=centered)
    s_hf, drift_nm = prepare_highfield_s(rec, d_uC, drift=drift)
    e_mvm = rec.v / rec.thickness_um if rec.thickness_um else np.full(rec.n, np.nan)
    hn = rec.thickness_um * 1000.0

    valid = np.isfinite(d_uC) & np.isfinite(s_hf) & np.isfinite(e_mvm)
    for idx in excluded_indices:
        if 0<=idx<len(valid):valid[idx]=False
    n_valid = int(np.sum(valid))
    res = KatsourasResult(
        centered=centered, r2=r2, drift=drift, offset_c=c_used, peak_center_c=c_peak,
        drift_nm=drift_nm, d_star_uC=d_star_uC, n_valid=n_valid,
        d_uC=d_uC, e_mvm=e_mvm, s_hf=s_hf,
    )
    if n_valid < 5 or not np.isfinite(hn) or hn <= 0 or np.ptp(s_hf[valid]) <= 0:
        res.note = "有效数据点不足或无位移变化"
        return res

    D_si = d_uC[valid] * 0.01
    D_star_si = d_star_uC * 0.01
    E_v = e_mvm[valid]
    S_v = s_hf[valid]
    D2 = D_si * D_si
    # E * p_hat = sign(E*D)*tanh(|D|/D*)*E = |E|*tanh(D/D*)
    coup = 1e-6 * np.abs(E_v) * np.tanh(D_si / D_star_si)
    var_s = float(np.var(S_v))

    # 1. 全圈纯电致伸缩基准：S = S0_A + Q_A · D²
    Xa = np.c_[np.ones(n_valid), D2]
    ca, _, rank_a, _ = np.linalg.lstsq(Xa, S_v, rcond=None)
    res.rank_a = int(rank_a)
    if rank_a >= 2:
        pred_a_v = Xa @ ca
        err_a_v = pred_a_v - S_v
        s_pred_a = np.full(rec.n, np.nan)
        resid_a_nm = np.full(rec.n, np.nan)
        s_pred_a[valid] = pred_a_v
        resid_a_nm[valid] = err_a_v * hn
        res.s0_a = float(ca[0])
        res.q_a = float(ca[1])
        res.rmse_a_nm = float(np.sqrt(np.mean((err_a_v * hn) ** 2)))
        res.r2_a = 1.0 - float(np.mean(err_a_v ** 2)) / var_s if var_s > 0 else np.nan
        res.s_pred_a = s_pred_a
        res.resid_a_nm = resid_a_nm
        res.ok_a = True
    else:
        res.note = "纯电致伸缩全圈回归秩亏"

    # 2. Katsouras 全圈联合模型：S = S0_K + Q_K · D² + d_c · (1e-6 |E| tanh(D/D*))
    Xk = np.c_[np.ones(n_valid), D2, coup]
    ck, _, rank_k, _ = np.linalg.lstsq(Xk, S_v, rcond=None)
    sc = np.linalg.norm(Xk, axis=0)
    cond_k = float(np.linalg.cond(Xk / np.where(sc > 0, sc, 1.0))) if np.all(sc > 0) else np.inf
    res.rank_k = int(rank_k)
    res.cond_k = cond_k
    if rank_k >= 3 and np.isfinite(cond_k) and cond_k < 1e10:
        pred_k_v = Xk @ ck
        err_k_v = pred_k_v - S_v
        s_pred_k = np.full(rec.n, np.nan)
        resid_k_nm = np.full(rec.n, np.nan)
        s_pred_k[valid] = pred_k_v
        resid_k_nm[valid] = err_k_v * hn
        res.s0_k = float(ck[0])
        res.q_k = float(ck[1])
        res.d_c = float(ck[2])
        res.rmse_k_nm = float(np.sqrt(np.mean((err_k_v * hn) ** 2)))
        res.r2_k = 1.0 - float(np.mean(err_k_v ** 2)) / var_s if var_s > 0 else np.nan
        res.s_pred_k = s_pred_k
        res.resid_k_nm = resid_k_nm
        res.ok_k = True
    else:
        msg = f"Katsouras 联合回归秩亏或病态（rank={rank_k}, cond={cond_k:.2g}），d_c 留空"
        res.note = (res.note + "；" + msg) if res.note else msg
    return res


def compute_harmonics(rec: Record) -> U.HarmonicSummary | None:
    """低场四步分解与前 400 点同步谐波提取。"""
    if rec.n < 16 or not rec.thickness_um or not np.all(np.isfinite(rec.d)) or not np.all(np.isfinite(rec.v)):
        return None
    t, v, u = rec.t, rec.v, rec.d
    v_peak = rec.amp_v if (np.isfinite(rec.amp_v) and rec.amp_v > 0) else float(np.max(np.abs(v)))
    if v_peak <= 0 or np.ptp(u) == 0:
        return None
    x = v / v_peak
    X = np.c_[np.ones(rec.n), t, x, x * x]
    try:
        c, k_rate, A_lin, _ = np.linalg.lstsq(X, u, rcond=None)[0]
    except np.linalg.LinAlgError:
        return None
    u_corr = u - c - k_rate * t
    d33_reg = 1000.0 * float(A_lin) / v_peak
    drift_cycle = float(k_rate * (t[-1] - t[0]))

    # 升降场支分解（按 dE/dt 符号）
    e = U.v_to_e_mvm(v, rec.thickness_um)
    de = np.gradient(e, t)
    up_mask = de > 0
    dn_mask = de < 0
    h_rms = np.nan
    h_rel = np.nan
    if np.sum(up_mask) >= 5 and np.sum(dn_mask) >= 5:
        e_up, u_up = e[up_mask], u_corr[up_mask]
        e_dn, u_dn = e[dn_mask], u_corr[dn_mask]
        ou = np.argsort(e_up)
        od = np.argsort(e_dn)
        lo = max(float(e_up[ou[0]]), float(e_dn[od[0]]))
        hi = min(float(e_up[ou[-1]]), float(e_dn[od[-1]]))
        if hi > lo:
            grid = np.linspace(lo, hi, 101)
            m_up = np.interp(grid, e_up[ou], u_up[ou])
            m_dn = np.interp(grid, e_dn[od], u_dn[od])
            h_half = 0.5 * (m_up - m_dn)
            h_rms = float(np.sqrt(np.mean(h_half ** 2)))
            span = float(np.ptp(u_corr))
            h_rel = (200.0 * h_rms / span) if span > 0 else np.nan

    # 前 N=400 点（剔除 401 重复端点）同步谐波 DFT 投影
    n_dft = rec.n - 1 if (rec.n == 401 or (rec.n > 16 and abs(v[-1] - v[0]) < 0.05 * v_peak)) else rec.n
    j = np.arange(n_dft, dtype=float)
    exp1 = np.exp(-1j * 2.0 * np.pi * j / n_dft)
    exp2 = np.exp(-1j * 4.0 * np.pi * j / n_dft)
    u_seg = u_corr[:n_dft]
    v_seg = v[:n_dft]
    e_seg = e[:n_dft]
    U1 = (2.0 / n_dft) * np.sum(u_seg * exp1)
    U2 = (2.0 / n_dft) * np.sum(u_seg * exp2)
    V1 = (2.0 / n_dft) * np.sum(v_seg * exp1)
    E2_2w = (2.0 / n_dft) * np.sum((e_seg * e_seg) * exp2)

    d33_star = (1000.0 * U1 / V1) if abs(V1) > 1e-12 else (np.nan + 0j)
    # 应变 S = u_nm / (h_um * 1000)，E_MVm^2 = 1e12 (V/m)^2 -> M [m²/V²] = (U2 / (h_um * 1000)) / (E2_2w * 1e12)
    m_2w = float(np.real(U2 / E2_2w) / (U.um_to_nm(rec.thickness_um) * 1e12)) if abs(E2_2w) > 1e-12 else np.nan
    return U.HarmonicSummary(
        n_pts=int(n_dft),
        drift_rate_nm_s=float(k_rate),
        drift_cycle_nm=drift_cycle,
        d33_reg_pmV=d33_reg,
        d33_1w_real_pmV=float(np.real(d33_star)),
        d33_1w_imag_pmV=float(np.imag(d33_star)),
        d33_1w_mag_pmV=float(abs(d33_star)),
        phase_1w_deg=float(np.degrees(np.angle(d33_star))) if np.isfinite(d33_star) else np.nan,
        u1_nm=float(abs(U1)),
        u2_nm=float(abs(U2)),
        m_2w_m2_V2=m_2w,
        h_rms_nm=h_rms,
        h_rel_pct=h_rel,
    )


def d33_electrostrictive(q: float | None, p0_uC: float | None, eps_r: float | None) -> float:
    """经典电致伸缩预测 d_ES (pm/V) = 2 · Q · ε0 · εr · (0.01·P0) × 1e12（保留符号）。"""
    if q is None or p0_uC is None or eps_r is None:
        return np.nan
    if not (np.isfinite(q) and np.isfinite(p0_uC) and np.isfinite(eps_r)):
        return np.nan
    return float(2.0 * q * EPS0 * eps_r * (0.01 * p0_uC) * 1e12)


def compare_d33(pred: float | None, meas: float | None) -> tuple[float, float]:
    """返回 (有符号偏差 pred - meas [pm/V], 百分误差 100*|pred-meas|/|meas| [%])。"""
    if pred is None or meas is None or not (np.isfinite(pred) and np.isfinite(meas)):
        return np.nan, np.nan
    diff = float(pred - meas)
    pct = float(100.0 * abs(diff) / abs(meas)) if abs(meas) > 0 else np.nan
    return diff, pct


def parse_opt_float(text: str) -> float | None:
    """解析可选手填浮点框；空串返回 None。"""
    s = str(text).strip()
    if not s:
        return None
    v = float(s)
    if not np.isfinite(v):
        raise ValueError("数值无效")
    return v


@dataclass
class ValidationRow:
    key: str
    model: str
    basis: str
    q33: float
    fit_info: str
    d_es: float
    d_c: float
    d_pred: float
    cvm_diff: float
    cvm_pct: float
    pzm_diff: float
    pzm_pct: float
    grade: str = "pass"           # pass / exploratory / invalid
    grade_label: str = "通过"


@dataclass
class ValidationBundle:
    rec_name: str
    thickness_um: float
    area_mm2: float
    freq_hz: float
    e_amp: float
    r2: float
    drift: str
    liu_cut: float
    liu_polarity: str
    kat_centered: bool
    p0_uC: float | None
    eps_r: float | None
    cvm_d33: float | None
    pzm_d33: float | None
    note: str
    liu_raw: LiuResult
    liu_cen: LiuResult
    kat: KatsourasResult
    rows: list[ValidationRow]
    liu_hi_cut: float = 1.0
    liu_custom: bool = False
    liu_plo: float = 0.0
    liu_phi: float = 0.0
    rec: Record | None = None

    def liu_window_label(self) -> str:
        if self.liu_custom:
            return f"D²={self.liu_plo:g}–{self.liu_phi:g} (μC/cm²)²"
        return f"{self.liu_cut * 100:g}%–{self.liu_hi_cut * 100:g}%"


def evaluate_validation(
    rec: Record,
    r2: float = np.inf,
    drift: str = "raw",
    liu_cut: float = 0.70,
    liu_polarity: str = "pos",
    kat_centered: bool = False,
    p0_uC: float | None = None,
    eps_r: float | None = None,
    cvm_d33: float | None = None,
    pzm_d33: float | None = None,
    note: str = "",
    min_branch_pts: int = 8,
    min_r2: float = 0.95,
    max_dq: float = 0.15,
    max_gap: float = 0.10,
    liu_hi_cut: float = 1.0,
    liu_custom: bool = False,
    liu_plo: float = 0.0,
    liu_phi: float = 0.0,
    excluded_indices=(),
) -> ValidationBundle:
    """统一执行 Liu（原始 D 与峰值居中 D）+ Katsouras（全圈纯模型 Q_A 与联合模型 Q_K + d_c）及 d33 预测对照。

    手填实测 d33 (cvm_d33 / pzm_d33) 仅参与偏差与误差计算，绝不影响 Q 拟合与理论预测。
    """
    liu_raw = fit_liu(
        rec, r2=r2, cut=liu_cut, hi_cut=liu_hi_cut, custom=liu_custom, plo=liu_plo, phi=liu_phi,
        centered=False, drift=drift,
        min_branch_pts=min_branch_pts, min_r2=min_r2, max_dq=max_dq, max_gap=max_gap,
    )
    liu_cen = fit_liu(
        rec, r2=r2, cut=liu_cut, hi_cut=liu_hi_cut, custom=liu_custom, plo=liu_plo, phi=liu_phi,
        centered=True, drift=drift,
        min_branch_pts=min_branch_pts, min_r2=min_r2, max_dq=max_dq, max_gap=max_gap,
    )
    kat = fit_katsouras(rec, r2=r2, centered=kat_centered, drift=drift, excluded_indices=excluded_indices)

    pol_cn = "正侧(+D)" if liu_polarity == "pos" else "负侧(-D)"
    win_lbl = liu_raw.window_label()

    def make_row(key, model, basis, q_val, info, d_es_val, d_c_val, d_pred_val, grade):
        cd, cp = compare_d33(d_pred_val, cvm_d33)
        pd, pp = compare_d33(d_pred_val, pzm_d33)
        return ValidationRow(
            key=key, model=model, basis=basis, q33=q_val, fit_info=info,
            d_es=d_es_val, d_c=d_c_val, d_pred=d_pred_val,
            cvm_diff=cd, cvm_pct=cp, pzm_diff=pd, pzm_pct=pp,
            grade=grade, grade_label=GRADE_LABELS.get(grade, grade),
        )

    def liu_grade(side_dict):
        if "q_mean" not in side_dict or not np.isfinite(side_dict.get("q_mean", np.nan)):
            return "invalid"
        return "pass" if side_dict.get("ok") else "exploratory"

    def liu_info(side_dict):
        if "q_mean" not in side_dict:
            return side_dict.get("status", "无效")
        return (
            f"n={side_dict['n_in']}/{side_dict['n_out']}, "
            f"gap={side_dict['gap_nm']:.2f}nm ({side_dict['rel_gap'] * 100:.2f}%), "
            f"ΔQ={side_dict['dq'] * 100:.2f}%"
        )

    sr = liu_raw.side(liu_polarity)
    q_lr = sr.get("q_mean", np.nan)
    des_lr = d33_electrostrictive(q_lr, p0_uC, eps_r)

    sc = liu_cen.side(liu_polarity)
    q_lc = sc.get("q_mean", np.nan)
    des_lc = d33_electrostrictive(q_lc, p0_uC, eps_r)

    kat_basis = f"峰值居中D (c={kat.offset_c:+.4f})" if kat.centered else "原始D (c=0)"
    q_a = kat.q_a if kat.ok_a else np.nan
    des_a = d33_electrostrictive(q_a, p0_uC, eps_r)
    info_a = f"R²={kat.r2_a:.5f}, RMSE={kat.rmse_a_nm:.2f}nm (n={kat.n_valid})" if kat.ok_a else (kat.note or "无效")

    q_k = kat.q_k if kat.ok_k else np.nan
    dc_k = kat.d_c if kat.ok_k else np.nan
    des_k = d33_electrostrictive(q_k, p0_uC, eps_r)
    d_imp = (des_k + dc_k) if (np.isfinite(des_k) and np.isfinite(dc_k)) else np.nan
    info_k = f"R²={kat.r2_k:.5f}, RMSE={kat.rmse_k_nm:.2f}nm (n={kat.n_valid})" if kat.ok_k else (kat.note or "未拟合/秩亏")

    rows = [
        make_row("liu_raw", "Liu 高场可逆区 (原始D)", f"{pol_cn}, 原始D (c=0), {win_lbl}",
                 q_lr, liu_info(sr), des_lr, np.nan, des_lr, liu_grade(sr)),
        make_row("liu_cen", "Liu 高场可逆区 (峰值居中D)", f"{pol_cn}, 居中D (c={liu_cen.offset_c:+.4f}), {win_lbl}",
                 q_lc, liu_info(sc), des_lc, np.nan, des_lc, liu_grade(sc)),
        make_row("kat_pure", "全圈纯电致伸缩基准 (Q_A)", f"整圈, {kat_basis}",
                 q_a, info_a, des_a, np.nan, des_a, "pass" if kat.ok_a else "invalid"),
        make_row("kat_imp", "Katsouras 改进模型", f"整圈, {kat_basis}, 含耦合",
                 q_k, info_k, des_k, dc_k, d_imp, "pass" if kat.ok_k else "invalid"),
    ]
    return ValidationBundle(
        rec_name=rec.name, thickness_um=rec.thickness_um, area_mm2=rec.area_mm2,
        freq_hz=rec.freq_hz, e_amp=rec.e_amp, r2=r2, drift=drift,
        liu_cut=liu_cut, liu_polarity=liu_polarity, kat_centered=kat_centered,
        p0_uC=p0_uC, eps_r=eps_r, cvm_d33=cvm_d33, pzm_d33=pzm_d33, note=note,
        liu_raw=liu_raw, liu_cen=liu_cen, kat=kat, rows=rows,
        liu_hi_cut=liu_hi_cut, liu_custom=liu_custom, liu_plo=liu_plo, liu_phi=liu_phi, rec=rec,
    )


def validation_export_rows(b: ValidationBundle):
    """生成扁平导出表（CSV 与 Excel 汇总页共用）。"""
    header = [
        "记录", "厚度_um", "面积_mm2", "频率_Hz", "场强_MVm", "R2_GOhm", "高场位移模式",
        "极化域", "Liu区间模式", "Liu窗口下限_pct", "Liu窗口上限_pct", "Liu自定义D2下限", "Liu自定义D2上限",
        "Liu极性", "峰值中心c_uCcm2",
        "手填P0_uCcm2", "手填eps_r", "手填CVM_d33_pmV", "手填PZM_d33_pmV",
        "模型", "结果分级", "基准说明", "Q33_m4C2", "拟合信息",
        "电致伸缩贡献_pmV", "额外耦合贡献_pmV", "总d₃₃_pmV",
        "CVM偏差_pmV", "CVM误差_pct", "PZM偏差_pmV", "PZM误差_pct", "状态备注",
    ]
    win_mode = "自定义绝对D2" if b.liu_custom else "相对比例"
    rows = []
    for r in b.rows:
        rows.append([
            b.rec_name, b.thickness_um, b.area_mm2, b.freq_hz, b.e_amp, r2_label(b.r2), DRIFTS.get(b.drift, b.drift),
            f"{DOMAIN_NAME} ({DOMAIN_FORMULA})", win_mode,
            np.nan if b.liu_custom else b.liu_cut * 100.0,
            np.nan if b.liu_custom else b.liu_hi_cut * 100.0,
            b.liu_plo if b.liu_custom else np.nan,
            b.liu_phi if b.liu_custom else np.nan,
            b.liu_polarity, b.liu_cen.peak_center_c,
            b.p0_uC if b.p0_uC is not None else np.nan,
            b.eps_r if b.eps_r is not None else np.nan,
            b.cvm_d33 if b.cvm_d33 is not None else np.nan,
            b.pzm_d33 if b.pzm_d33 is not None else np.nan,
            r.model, r.grade_label, r.basis, r.q33, r.fit_info,
            r.d_es, r.d_c, r.d_pred,
            r.cvm_diff, r.cvm_pct, r.pzm_diff, r.pzm_pct, b.note,
        ])
    return header, rows


def _branch_tags(lr: LiuResult, n: int) -> list[str]:
    """为每个原始采样点标注所属 Liu 支路（如 '正入峰'、'负离峰'）。"""
    tags: list[list[str]] = [[] for _ in range(n)]
    for pol, pnm in (("pos", "正"), ("neg", "负")):
        s = lr.side(pol)
        for br, bnm in (("in", "入峰"), ("out", "离峰")):
            idx = s.get("idx_" + br)
            if idx is not None:
                for k in idx:
                    if 0 <= int(k) < n:
                        tags[int(k)].append(f"{pnm}{bnm}")
    return ["+".join(t) for t in tags]


def write_validation_xlsx(path, b: ValidationBundle):
    """导出一站式 5 工作表 Excel 报告：
    1. 模型预测对照
    2. 原始与处理后逐点数据（含原始字段、去漂移及两种方法的选点标记）
    3. Liu正负支路明细
    4. Liu拟合曲线(101点)
    5. Katsouras逐点与残差（含耦合项拆分与残差）
    """
    from openpyxl import Workbook

    def clean(row):
        return [None if (isinstance(x, float) and not np.isfinite(x)) else x for x in row]

    wb = Workbook()
    # ---- Sheet 1: 模型预测对照
    ws1 = wb.active
    ws1.title = "模型预测对照"
    h1, r1 = validation_export_rows(b)
    ws1.append(h1)
    for r in r1:
        ws1.append(clean(r))

    k = b.kat
    hn = b.thickness_um * 1000.0
    n = len(k.d_uC)
    rec = b.rec
    leak = leak_term(rec, b.r2) if rec is not None else np.full(n, np.nan)
    t_arr = rec.t if rec is not None else np.full(n, np.nan)
    v_arr = rec.v if rec is not None else np.full(n, np.nan)
    p_raw_arr = rec.p if rec is not None else np.full(n, np.nan)
    d1_raw_arr = rec.d if rec is not None else np.full(n, np.nan)
    s_raw_arr = (d1_raw_arr / hn) if hn > 0 else np.full(n, np.nan)
    d_raw_tags = _branch_tags(b.liu_raw, n)
    d_cen_tags = _branch_tags(b.liu_cen, n)
    kat_valid = np.isfinite(k.s_pred_k) if k.ok_k else np.zeros(n,dtype=bool)

    # ---- Sheet 2: 原始与处理后逐点数据
    ws2 = wb.create_sheet("原始与处理后逐点数据")
    ws2.append([
        "idx", "Time_s", "V_V", "E_MVm",
        "P1_raw_uCcm2", "P_leak_uCcm2", "D_corr_raw_uCcm2", "D_centered_uCcm2",
        "D1_raw_nm", "S_raw", "S_hf_detrend", "u_hf_nm",
        "Liu原始D支路", "Liu居中D支路", "Katsouras参与拟合",
    ])
    for idx in range(n):
        ws2.append(clean([
            idx, float(t_arr[idx]), float(v_arr[idx]), float(k.e_mvm[idx]),
            float(p_raw_arr[idx]), float(leak[idx]),
            float(b.liu_raw.d_uC[idx]), float(b.liu_cen.d_uC[idx]),
            float(d1_raw_arr[idx]), float(s_raw_arr[idx]),
            float(k.s_hf[idx]), float(k.s_hf[idx] * hn),
            d_raw_tags[idx], d_cen_tags[idx],
            "是" if bool(kat_valid[idx]) else "否",
        ]))

    # ---- Sheet 3: Liu正负支路明细
    ws3 = wb.create_sheet("Liu正负支路明细")
    ws3.append([
        "零点方式", "偏移c_uCcm2", "极性", "区间设置", "窗口下限_uC2cm4", "窗口上限_uC2cm4",
        "入峰点数", "入峰Q", "入峰R2", "离峰点数", "离峰Q", "离峰R2",
        "均线Q", "均线R2", "RMS间距_nm", "相对间距_pct", "斜率差_pct", "通过", "状态",
    ])
    for tag, lr in (("原始D", b.liu_raw), ("峰值居中D", b.liu_cen)):
        for pol, s in (("正侧(+D)", lr.pos), ("负侧(-D)", lr.neg)):
            ws3.append(clean([
                tag, lr.offset_c, pol, lr.window_label(),
                s.get("lo", np.nan) * 1e4 if "lo" in s else np.nan,
                s.get("hi", np.nan) * 1e4 if "hi" in s else np.nan,
                s.get("n_in", 0), s.get("q_in", np.nan), s.get("r2_in", np.nan),
                s.get("n_out", 0), s.get("q_out", np.nan), s.get("r2_out", np.nan),
                s.get("q_mean", np.nan), s.get("r2_mean", np.nan),
                s.get("gap_nm", np.nan),
                s.get("rel_gap", np.nan) * 100.0 if np.isfinite(s.get("rel_gap", np.nan)) else np.nan,
                s.get("dq", np.nan) * 100.0 if np.isfinite(s.get("dq", np.nan)) else np.nan,
                "是" if s.get("ok") else "否", s.get("status", ""),
            ]))

    # ---- Sheet 4: Liu拟合曲线(101点)
    ws4 = wb.create_sheet("Liu拟合曲线(101点)")
    ws4.append([
        "零点方式", "极性", "区间设置", "网格序", "D2_grid_uC2cm4",
        "S_in_interp", "S_out_interp", "S_mean", "S_mean_fit",
        "u_in_nm", "u_out_nm", "u_mean_nm", "u_mean_fit_nm", "branch_diff_nm",
    ])
    for tag, lr in (("原始D", b.liu_raw), ("峰值居中D", b.liu_cen)):
        for pol, s in (("正侧(+D)", lr.pos), ("负侧(-D)", lr.neg)):
            if "g" not in s or "fit_mean" not in s:
                continue
            G = s["g"]
            ys_in, ys_out, y_m = s["ys_in"], s["ys_out"], s["y_mean"]
            qm, icm = s["fit_mean"]
            y_fit = qm * G + icm
            for gi in range(len(G)):
                ws4.append(clean([
                    tag, pol, lr.window_label(), gi, float(G[gi] * 1e4),
                    float(ys_in[gi]), float(ys_out[gi]), float(y_m[gi]), float(y_fit[gi]),
                    float(ys_in[gi] * hn), float(ys_out[gi] * hn),
                    float(y_m[gi] * hn), float(y_fit[gi] * hn),
                    float((ys_in[gi] - ys_out[gi]) * hn),
                ]))

    # ---- Sheet 5: Katsouras逐点与残差
    ws5 = wb.create_sheet("Katsouras逐点与残差")
    ws5.append([
        "idx", "Time_s", "V_V", "E_MVm", "P1_raw_uCcm2", "D1_raw_nm",
        "D_used_uCcm2", "D2_uC2cm4", "coup_E_phat_MVm", "in_fit",
        "S_meas", "u_meas_nm",
        "u_pure_QA_nm", "resid_QA_nm",
        "u_joint_QK_dc_nm", "u_joint_ES_part_nm", "u_joint_coup_part_nm", "resid_QK_dc_nm",
    ])
    d_star_si = k.d_star_uC * 0.01
    for idx in range(n):
        d_si = k.d_uC[idx] * 0.01
        coup_mvm = (abs(k.e_mvm[idx]) * np.tanh(d_si / d_star_si)) if (
            np.isfinite(k.e_mvm[idx]) and np.isfinite(d_si) and d_star_si > 0
        ) else np.nan
        ua = k.s_pred_a[idx] * hn if k.s_pred_a is not None else np.nan
        ra = k.resid_a_nm[idx] if k.resid_a_nm is not None else np.nan
        uk = k.s_pred_k[idx] * hn if k.s_pred_k is not None else np.nan
        rk = k.resid_k_nm[idx] if k.resid_k_nm is not None else np.nan
        u_es_part = ((k.s0_k + k.q_k * d_si * d_si) * hn) if (k.ok_k and np.isfinite(d_si)) else np.nan
        u_coup_part = (k.d_c * 1e-6 * coup_mvm * hn) if (k.ok_k and np.isfinite(coup_mvm)) else np.nan
        ws5.append(clean([
            idx, float(t_arr[idx]), float(v_arr[idx]), float(k.e_mvm[idx]),
            float(p_raw_arr[idx]), float(d1_raw_arr[idx]),
            float(k.d_uC[idx]), float(k.d_uC[idx] ** 2), float(coup_mvm),
            "是" if bool(kat_valid[idx]) else "否",
            float(k.s_hf[idx]), float(k.s_hf[idx] * hn),
            ua, ra, uk, u_es_part, u_coup_part, rk,
        ]))
    wb.save(path)
