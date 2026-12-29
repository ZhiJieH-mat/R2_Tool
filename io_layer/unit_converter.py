"""Layer 1 — 数据适配层：强制统一内部标准单位（SI）与只读原始数据模型。

内部严格 SI 单位规范：
- 长度 / 厚度 / 位移：m (1 μm = 1e-6 m, 1 nm = 1e-9 m)
- 面积：m² (1 mm² = 1e-6 m², 1 cm² = 1e-4 m²)
- 时间：s (1 ms = 1e-3 s, 1 μs = 1e-6 s)
- 频率：Hz
- 电压：V；电场 E：V/m (1 MV/m = 1e6 V/m)
- 电流 I：A (1 mA = 1e-3 A, 1 μA = 1e-6 A)
- 电流密度 J：A/m² (1 μA/cm² = 1e-2 A/m²)
- 电位移 / 极化 D, P, P₀：C/m² (1 μC/cm² = 1e-2 C/m², 1 mC/m² = 1e-3 C/m²)
- 极化平方 D²：C²/m⁴ (1 (μC/cm²)² = 1e-4 C²/m⁴)
- 电阻 R₂ / R_dc：Ω (1 GΩ = 1e9 Ω)
- 应变 S：无量纲 1 (1 % = 1e-2)
- 电致伸缩 Q₃₃：m⁴/C²
- 压电 / 耦合系数 d₃₃, d_ES, d_c：m/V (1 pm/V = 1e-12 m/V)
- 能量密度 W = ∮E dD：J/m³ (1 kJ/m³ = 1e3 J/m³)
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

# ---------------------------------------------------------------- 物理常量（SI）
EPS0: float = 8.8541878128e-12          # 真空介电常数 (F/m)
D_STAR_SI: float = 0.01                 # Katsouras 耦合尺度 D* = 1 μC/cm² = 0.01 C/m²

# ---------------------------------------------------------------- 显式 SI ↔ 展示单位换算
def um_to_m(x): return np.asarray(x, float) * 1e-6 if isinstance(x, np.ndarray) else x * 1e-6
def m_to_um(x): return np.asarray(x, float) * 1e6 if isinstance(x, np.ndarray) else x * 1e6
def nm_to_m(x): return np.asarray(x, float) * 1e-9 if isinstance(x, np.ndarray) else x * 1e-9
def m_to_nm(x): return np.asarray(x, float) * 1e9 if isinstance(x, np.ndarray) else x * 1e9
def nm_to_um(x): return np.asarray(x, float) * 1e-3 if isinstance(x, np.ndarray) else x * 1e-3
def um_to_nm(x): return np.asarray(x, float) * 1e3 if isinstance(x, np.ndarray) else x * 1e3

def mm2_to_m2(x): return np.asarray(x, float) * 1e-6 if isinstance(x, np.ndarray) else x * 1e-6
def m2_to_mm2(x): return np.asarray(x, float) * 1e6 if isinstance(x, np.ndarray) else x * 1e6
def cm2_to_m2(x): return np.asarray(x, float) * 1e-4 if isinstance(x, np.ndarray) else x * 1e-4
def m2_to_cm2(x): return np.asarray(x, float) * 1e4 if isinstance(x, np.ndarray) else x * 1e4

def ms_to_s(x): return np.asarray(x, float) * 1e-3 if isinstance(x, np.ndarray) else x * 1e-3
def s_to_ms(x): return np.asarray(x, float) * 1e3 if isinstance(x, np.ndarray) else x * 1e3
def us_to_s(x): return np.asarray(x, float) * 1e-6 if isinstance(x, np.ndarray) else x * 1e-6
def s_to_us(x): return np.asarray(x, float) * 1e6 if isinstance(x, np.ndarray) else x * 1e6

def mvm_to_vm(x): return np.asarray(x, float) * 1e6 if isinstance(x, np.ndarray) else x * 1e6
def vm_to_mvm(x): return np.asarray(x, float) * 1e-6 if isinstance(x, np.ndarray) else x * 1e-6

def mA_to_A(x): return np.asarray(x, float) * 1e-3 if isinstance(x, np.ndarray) else x * 1e-3
def A_to_mA(x): return np.asarray(x, float) * 1e3 if isinstance(x, np.ndarray) else x * 1e3
def uA_to_A(x): return np.asarray(x, float) * 1e-6 if isinstance(x, np.ndarray) else x * 1e-6
def A_to_uA(x): return np.asarray(x, float) * 1e6 if isinstance(x, np.ndarray) else x * 1e6

def uA_cm2_to_A_m2(x): return np.asarray(x, float) * 1e-2 if isinstance(x, np.ndarray) else x * 1e-2
def A_m2_to_uA_cm2(x): return np.asarray(x, float) * 1e2 if isinstance(x, np.ndarray) else x * 1e2

def uC_cm2_to_C_m2(x): return np.asarray(x, float) * 1e-2 if isinstance(x, np.ndarray) else x * 1e-2
def C_m2_to_uC_cm2(x): return np.asarray(x, float) * 1e2 if isinstance(x, np.ndarray) else x * 1e2
def C_m2_to_mC_m2(x): return np.asarray(x, float) * 1e3 if isinstance(x, np.ndarray) else x * 1e3
def uC_cm2_to_mC_m2(x): return np.asarray(x, float) * 10.0 if isinstance(x, np.ndarray) else x * 10.0
def uC2_cm4_to_C2_m4(x): return np.asarray(x, float) * 1e-4 if isinstance(x, np.ndarray) else x * 1e-4
def C2_m4_to_uC2_cm4(x): return np.asarray(x, float) * 1e4 if isinstance(x, np.ndarray) else x * 1e4

def gohm_to_ohm(x): return np.asarray(x, float) * 1e9 if isinstance(x, np.ndarray) else x * 1e9
def ohm_to_gohm(x): return np.asarray(x, float) * 1e-9 if isinstance(x, np.ndarray) else x * 1e-9

def pct_to_strain(x): return np.asarray(x, float) * 1e-2 if isinstance(x, np.ndarray) else x * 1e-2
def strain_to_pct(x): return np.asarray(x, float) * 1e2 if isinstance(x, np.ndarray) else x * 1e2

def pmV_to_mV(x): return np.asarray(x, float) * 1e-12 if isinstance(x, np.ndarray) else x * 1e-12
def mV_to_pmV(x): return np.asarray(x, float) * 1e12 if isinstance(x, np.ndarray) else x * 1e12

def J_m3_to_kJ_m3(x): return np.asarray(x, float) * 1e-3 if isinstance(x, np.ndarray) else x * 1e-3
def kJ_m3_to_J_m3(x): return np.asarray(x, float) * 1e3 if isinstance(x, np.ndarray) else x * 1e3


def make_uid(kind: str, name: str, timestamp: str, source: str, extra: str = "") -> str:
    raw = f"{kind}|{name}|{timestamp}|{Path(source).name if source else ''}|{extra}"
    return hashlib.sha1(raw.encode("utf-8", errors="replace")).hexdigest()[:12]


def infer_sample_id(name: str, source: str = "") -> str:
    """从文件名或记录名推断所属样品编号（用于左侧项目树归组）。"""
    src_stem = Path(source).stem if source else ""
    for text in (src_stem, name):
        s = str(text or "").strip()
        if not s:
            continue
        m = re.match(r"^sample(\d+)", s, re.IGNORECASE)
        if m:
            return m.group(1).zfill(2)
        m = re.match(r"^(\d+-\d+)", s)
        if m:
            return m.group(1)
        m = re.match(r"^(\d+)[-_]", s)
        if m:
            return m.group(1)
    return src_stem or "未分组"


# ---------------------------------------------------------------- 只读 SI 原始数据模型
@dataclass(frozen=True)
class PZMDatasetSI:
    """只读 PZM 铁电压电单圈原始数据（严格 SI 单位）。"""
    uid: str
    sample_id: str
    name: str
    thickness_m: float
    area_m2: float
    freq_hz: float
    amp_v: float
    t_s: np.ndarray
    v_v: np.ndarray
    d_cm2: np.ndarray
    u_m: np.ndarray
    i_a: np.ndarray | None = None
    i_range_a: float = float("nan")
    status: int = 0
    channel: str = "single"         # single / P1 / P2 / P3
    timestamp: str = ""
    source: str = ""
    note: str = ""

    @property
    def n(self) -> int:
        return len(self.t_s)

    @property
    def e_vm(self) -> np.ndarray:
        return self.v_v / self.thickness_m if self.thickness_m > 0 else np.full(self.n, np.nan)

    @property
    def e_amp_vm(self) -> float:
        return self.amp_v / self.thickness_m if self.thickness_m > 0 else float("nan")

    @property
    def s_raw(self) -> np.ndarray:
        return self.u_m / self.thickness_m if self.thickness_m > 0 else np.full(self.n, np.nan)

    @property
    def is_zero_amp(self) -> bool:
        return abs(self.amp_v) < 1e-9

    @property
    def is_spliced_p1(self) -> bool:
        return self.channel == "P1"

    @property
    def has_current(self) -> bool:
        return self.i_a is not None and len(self.i_a) == self.n and bool(np.all(np.isfinite(self.i_a)))

    @property
    def is_near_irange(self) -> bool:
        return bool(self.has_current and np.isfinite(self.i_range_a) and float(np.max(np.abs(self.i_a))) >= 0.98 * self.i_range_a)


@dataclass(frozen=True)
class PulseWaveSI:
    """单个 PM 脉冲波形（严格 SI：s, V, A, C/m²）。"""
    symbol: str
    polarity: int
    t_s: np.ndarray
    t_raw_s: np.ndarray
    v_v: np.ndarray
    i_a: np.ndarray
    p_cm2: np.ndarray


@dataclass(frozen=True)
class PMDatasetSI:
    """只读 PM 脉冲极化记录（支持 XUNDP 与 YDPU，严格 SI）。"""
    uid: str
    sample_id: str
    name: str
    sequence: str
    thickness_m: float
    area_m2: float
    amp_v: float
    read_delay_s: float = float("nan")
    write_delay_s: float = float("nan")
    status: int = 0
    timestamp: str = ""
    source: str = ""
    table_index: int = 1
    headers: dict[str, str] = field(default_factory=dict)
    pulses: dict[str, PulseWaveSI] = field(default_factory=dict)


@dataclass(frozen=True)
class LMDatasetSI:
    """只读 LM 直流漏电流记录（严格 SI：m, m², V, A/m²）。"""
    uid: str
    sample_id: str
    name: str
    thickness_m: float
    area_m2: float
    status: int = 0
    timestamp: str = ""
    source: str = ""
    table_index: int = 1
    headers: dict[str, str] = field(default_factory=dict)
    v_v: np.ndarray = field(default_factory=lambda: np.array([], float))
    j_leak_am2: np.ndarray = field(default_factory=lambda: np.array([], float))
    j_med_am2: np.ndarray = field(default_factory=lambda: np.array([], float))
    i_range: np.ndarray = field(default_factory=lambda: np.array([], float))
    point_status: np.ndarray = field(default_factory=lambda: np.array([], float))


@dataclass(frozen=True)
class CVMSummarySI:
    """只读 CVM 零偏/偏置摘要记录（严格 SI：d33_av_mv 单位 m/V）。"""
    uid: str
    sample_id: str
    name: str
    eps_r: float
    d33_av_mv: float
    tan_d_av: float
    bias_rows: tuple = ()
    status: int = 0
    timestamp: str = ""
    source: str = ""
    table_index: int = 1


@dataclass(frozen=True)
class KineticsPointSI:
    """只读翻转动力学单点（严格 SI：V/m, s, C/m²）。"""
    index: int
    group_vm: float
    e_vm: float
    t_s: float
    psw_cm2: float
    flag: str = ""
    source: str = ""
    risetime_s: float = float("nan")
