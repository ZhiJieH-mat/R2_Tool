"""Layer 2 — 可插拔 SI 预处理管线（漏电修正 / 极化基准 / 应变去漂移 / 诊断相移 / 点掩码）。"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from io_layer import unit_converter as U


def _trapezoid_cum(y: np.ndarray, t: np.ndarray) -> np.ndarray:
    return np.r_[0.0, np.cumsum(0.5 * (y[1:] + y[:-1]) * np.diff(t))]


def _crossings(x: np.ndarray, y: np.ndarray, a: int, b: int) -> list[float]:
    if b <= a:
        return []
    xs, ys = x[a : b + 1], y[a : b + 1]
    s = np.sign(xs)
    out = [
        float(ys[k] - xs[k] * (ys[k + 1] - ys[k]) / (xs[k + 1] - xs[k]))
        for k in np.where(s[:-1] * s[1:] < 0)[0]
    ]
    for k in np.where(s == 0)[0]:
        left = s[:k][s[:k] != 0]
        right = s[k + 1 :][s[k + 1 :] != 0]
        if len(left) == 0 or len(right) == 0 or left[-1] != right[0]:
            out.append(float(ys[k]))
    return out


def init_zero_crossing_si(e_vm: np.ndarray, d_cm2: np.ndarray) -> float:
    n = len(e_vm)
    if n < 4:
        return float(d_cm2[0])
    first_ext = min(int(np.argmax(e_vm)), int(np.argmin(e_vm)))
    if first_ext < 1:
        first_ext = max(int(np.argmax(e_vm)), int(np.argmin(e_vm)))
    c = _crossings(e_vm, d_cm2, 0, first_ext)
    if c:
        return float(c[0])
    if abs(e_vm[0]) < 5e6 and e_vm[1] != e_vm[0]:
        return float(d_cm2[0] - e_vm[0] * (d_cm2[1] - d_cm2[0]) / (e_vm[1] - e_vm[0]))
    return float(d_cm2[0])


def apply_leakage_compensation_si(
    t_s: np.ndarray,
    v_v: np.ndarray,
    d_raw_cm2: np.ndarray,
    area_m2: float,
    r2_ohm: float,
    is_spliced_p1: bool = False,
) -> tuple[np.ndarray, np.ndarray]:
    """严格 SI 交流欧姆漏电扣除：ΔD_leak = ∫V dt / (A · R₂) [C/m²]。"""
    if is_spliced_p1 or not np.isfinite(r2_ohm) or r2_ohm <= 0 or area_m2 <= 0:
        leak = np.zeros_like(d_raw_cm2, dtype=float)
        return d_raw_cm2.copy(), leak
    leak = _trapezoid_cum(v_v, t_s) / (area_m2 * r2_ohm)
    return d_raw_cm2 - leak, leak


def apply_polarization_reference_si(
    d_raw_cm2: np.ndarray,
    leak_cm2: np.ndarray,
    e_vm: np.ndarray | None,
    mode: str,
    p0_cm2: float = 0.0,
    init_zero: bool = False,
) -> tuple[np.ndarray, float, float]:
    """按极化参考模式返回 (d_ref_cm2, offset_applied_cm2, peak_center_cm2)。"""
    d_base = d_raw_cm2 - leak_cm2
    c_peak = 0.5 * (float(np.max(d_base)) + float(np.min(d_base)))
    if mode == "bipolar":
        return d_base - c_peak, c_peak, c_peak
    if init_zero and e_vm is not None:
        z0 = init_zero_crossing_si(e_vm, d_base)
        dp = d_base - z0
    else:
        dp = d_raw_cm2 - (leak_cm2 - float(np.mean(leak_cm2)))
    if mode == "low_abs":
        return dp + p0_cm2, 0.0, c_peak
    return dp, 0.0, c_peak


def apply_strain_baseline_si(
    t_s: np.ndarray,
    s_raw: np.ndarray,
    d_cm2: np.ndarray,
    drift_mode: str = "raw",
    mask: np.ndarray | None = None,
) -> tuple[np.ndarray, float]:
    """应变基线去漂移（raw / endpoint / unified），返回 (s_corr, drift_cycle_strain)。"""
    if not (np.all(np.isfinite(s_raw)) and np.ptp(s_raw) > 0):
        return s_raw.copy(), float("nan")
    if drift_mode == "endpoint" and t_s[-1] != t_s[0]:
        slope = (s_raw[-1] - s_raw[0]) / (t_s[-1] - t_s[0])
        return s_raw - slope * (t_s - t_s[0]), float(s_raw[-1] - s_raw[0])
    if drift_mode == "unified":
        m = mask if mask is not None else (np.isfinite(s_raw) & np.isfinite(d_cm2))
        if int(np.sum(m)) >= 5:
            tt = t_s - float(np.mean(t_s))
            X = np.c_[np.ones(len(t_s)), tt, d_cm2, d_cm2 * d_cm2]
            try:
                coef = np.linalg.lstsq(X[m], s_raw[m], rcond=None)[0]
                k_t = float(coef[1])
                return s_raw - k_t * tt, float(k_t * (t_s[-1] - t_s[0]))
            except np.linalg.LinAlgError:
                return s_raw.copy(), float("nan")
    return s_raw.copy(), 0.0


def apply_phase_shift_diagnostic_si(arr: np.ndarray, shift_pts: int = 0) -> np.ndarray:
    """非循环采样点移位（仅诊断用途，默认 0 不启用）。"""
    if not shift_pts:
        return arr.copy()
    out = np.full_like(arr, np.nan, dtype=float)
    if shift_pts > 0:
        out[:-shift_pts] = arr[shift_pts:]
    else:
        out[-shift_pts:] = arr[:shift_pts]
    return out


def build_active_mask(n: int, excluded_indices: list[int] | set[int] | tuple[int, ...] = ()) -> np.ndarray:
    mask = np.ones(n, dtype=bool)
    for idx in excluded_indices or ():
        if 0 <= int(idx) < n:
            mask[int(idx)] = False
    return mask


@dataclass(frozen=True)
class PreprocessedPZMSI:
    e_vm: np.ndarray
    d_raw_cm2: np.ndarray
    leak_cm2: np.ndarray
    d_ref_cm2: np.ndarray
    s_raw: np.ndarray
    s_corr: np.ndarray
    active_mask: np.ndarray
    peak_center_cm2: float
    drift_cycle_strain: float


def run_pzm_pipeline_si(
    ds: U.PZMDatasetSI,
    r2_ohm: float = float("inf"),
    mode: str = "bipolar",
    p0_cm2: float = 0.0,
    init_zero: bool = False,
    drift_mode: str = "raw",
    phase_shift_pts: int = 0,
    excluded_indices: list[int] | tuple[int, ...] = (),
) -> PreprocessedPZMSI:
    e_vm = ds.e_vm
    _, leak = apply_leakage_compensation_si(ds.t_s, ds.v_v, ds.d_cm2, ds.area_m2, r2_ohm, ds.is_spliced_p1)
    d_ref, _, c_peak = apply_polarization_reference_si(ds.d_cm2, leak, e_vm, mode, p0_cm2, init_zero)
    s_raw = apply_phase_shift_diagnostic_si(ds.s_raw, phase_shift_pts)
    mask = build_active_mask(ds.n, excluded_indices) & np.isfinite(e_vm) & np.isfinite(d_ref) & np.isfinite(s_raw)
    s_corr, drift_s = apply_strain_baseline_si(ds.t_s, s_raw, d_ref, drift_mode=drift_mode, mask=mask)
    return PreprocessedPZMSI(e_vm, ds.d_cm2, leak, d_ref, s_raw, s_corr, mask, c_peak, drift_s)
