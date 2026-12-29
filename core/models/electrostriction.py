"""Layer 2 — 物理模型库：电致伸缩（低场 / Liu 高场可逆区 / Katsouras 全圈 / 前 400 点同步谐波 DFT），严格 SI。"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from core.fitting_engine import solve_linear_ols
from core.pipelines.preprocess import run_pzm_pipeline_si
from io_layer import unit_converter as U


@dataclass(frozen=True)
class HarmonicSummarySI:
    n_pts: int
    drift_rate_m_s: float
    drift_cycle_m: float
    d33_reg_mv: float
    d33_1w_real_mv: float
    d33_1w_imag_mv: float
    d33_1w_mag_mv: float
    phase_1w_deg: float
    u1_m: float
    u2_m: float
    m_2w_m2_V2: float
    h_rms_m: float
    h_rel_pct: float


def predict_d33_si(q_m4c2: float | None, p0_cm2: float | None, eps_r: float | None) -> float:
    """严格 SI 电致伸缩压电预测：d_ES [m/V] = 2 · Q [m⁴/C²] · ε₀ [F/m] · εr · P₀ [C/m²]。"""
    if q_m4c2 is None or p0_cm2 is None or eps_r is None:
        return float("nan")
    if not (np.isfinite(q_m4c2) and np.isfinite(p0_cm2) and np.isfinite(eps_r)):
        return float("nan")
    return float(2.0 * q_m4c2 * U.EPS0 * eps_r * p0_cm2)


def fit_katsouras_si(
    ds: U.PZMDatasetSI,
    r2_ohm: float = float("inf"),
    centered: bool = False,
    drift_mode: str = "raw",
    d_star_cm2: float = U.D_STAR_SI,
    excluded_indices: list[int] | tuple[int, ...] = (),
) -> dict:
    """严格 SI Katsouras 全圈回归：S = S₀ + Q_K D² + d_c |E| tanh(D/D*)，d_c 直接输出 m/V。"""
    pp = run_pzm_pipeline_si(
        ds, r2_ohm=r2_ohm, mode="bipolar" if centered else "low_inc",
        drift_mode=drift_mode, excluded_indices=excluded_indices,
    )
    # 原始 D 且 R2=∞ 时 d_ref_cm2 == ds.d_cm2；居中时减 c_peak
    d_si = pp.d_ref_cm2 if centered else (ds.d_cm2 - pp.leak_cm2)
    mask = pp.active_mask & np.isfinite(d_si)
    n_valid = int(np.sum(mask))
    if n_valid < 5 or not np.isfinite(ds.thickness_m) or ds.thickness_m <= 0 or np.ptp(pp.s_corr[mask]) <= 0:
        return {"ok_a": False, "ok_k": False, "n_valid": n_valid, "note": "有效数据点不足或无位移变化"}

    D2 = d_si * d_si
    coup_vm = np.abs(pp.e_vm) * np.tanh(d_si / d_star_cm2)
    ols_a = solve_linear_ols(np.c_[np.ones(ds.n), D2], pp.s_corr, mask=mask)
    ols_k = solve_linear_ols(np.c_[np.ones(ds.n), D2, coup_vm], pp.s_corr, mask=mask)
    return {
        "n_valid": n_valid,
        "offset_cm2": pp.peak_center_cm2 if centered else 0.0,
        "peak_center_cm2": pp.peak_center_cm2,
        "ok_a": ols_a.ok,
        "s0_a": float(ols_a.coef[0]) if ols_a.ok else float("nan"),
        "q_a": float(ols_a.coef[1]) if ols_a.ok else float("nan"),
        "r2_a": ols_a.r2,
        "rmse_a_m": ols_a.rmse * ds.thickness_m if ols_a.ok else float("nan"),
        "s_pred_a": ols_a.y_pred,
        "resid_a_m": ols_a.residuals * ds.thickness_m,
        "ok_k": ols_k.ok,
        "s0_k": float(ols_k.coef[0]) if ols_k.ok else float("nan"),
        "q_k": float(ols_k.coef[1]) if ols_k.ok else float("nan"),
        "d_c_mv": float(ols_k.coef[2]) if ols_k.ok else float("nan"),
        "r2_k": ols_k.r2,
        "rmse_k_m": ols_k.rmse * ds.thickness_m if ols_k.ok else float("nan"),
        "cond_k": ols_k.cond,
        "s_pred_k": ols_k.y_pred,
        "resid_k_m": ols_k.residuals * ds.thickness_m,
        "note": ols_k.note or ols_a.note,
    }


def compute_harmonics_si(ds: U.PZMDatasetSI) -> HarmonicSummarySI | None:
    """低场四步去漂移、升降支迟滞 HRMS 与前 400 点同步谐波 DFT（严格 SI）。"""
    if ds.n < 16 or ds.thickness_m <= 0 or not np.all(np.isfinite(ds.u_m)) or not np.all(np.isfinite(ds.v_v)):
        return None
    t, v, u = ds.t_s, ds.v_v, ds.u_m
    v_peak = ds.amp_v if (np.isfinite(ds.amp_v) and ds.amp_v > 0) else float(np.max(np.abs(v)))
    if v_peak <= 0 or np.ptp(u) == 0:
        return None
    x = v / v_peak
    ols = solve_linear_ols(np.c_[np.ones(ds.n), t, x, x * x], u)
    if not ols.ok:
        return None
    c, k_rate, A_lin, _ = ols.coef
    u_corr = u - c - k_rate * t
    d33_reg_mv = float(A_lin) / v_peak
    drift_cycle_m = float(k_rate * (t[-1] - t[0]))

    e = ds.e_vm
    de = np.gradient(e, t)
    up, dn = de > 0, de < 0
    h_rms_m = h_rel_pct = float("nan")
    if int(np.sum(up)) >= 5 and int(np.sum(dn)) >= 5:
        eu, uu = e[up], u_corr[up]
        ed, ud = e[dn], u_corr[dn]
        ou, od = np.argsort(eu), np.argsort(ed)
        lo, hi = max(float(eu[ou[0]]), float(ed[od[0]])), min(float(eu[ou[-1]]), float(ed[od[-1]]))
        if hi > lo:
            g = np.linspace(lo, hi, 101)
            half = 0.5 * (np.interp(g, eu[ou], uu[ou]) - np.interp(g, ed[od], ud[od]))
            h_rms_m = float(np.sqrt(np.mean(half ** 2)))
            span = float(np.ptp(u_corr))
            h_rel_pct = (200.0 * h_rms_m / span) if span > 0 else float("nan")

    n_dft = ds.n - 1 if (ds.n == 401 or (ds.n > 16 and abs(v[-1] - v[0]) < 0.05 * v_peak)) else ds.n
    j = np.arange(n_dft, dtype=float)
    exp1 = np.exp(-1j * 2.0 * np.pi * j / n_dft)
    exp2 = np.exp(-1j * 4.0 * np.pi * j / n_dft)
    U1 = (2.0 / n_dft) * np.sum(u_corr[:n_dft] * exp1)
    U2 = (2.0 / n_dft) * np.sum(u_corr[:n_dft] * exp2)
    V1 = (2.0 / n_dft) * np.sum(v[:n_dft] * exp1)
    E2_2w = (2.0 / n_dft) * np.sum((e[:n_dft] ** 2) * exp2)
    d33_star = (U1 / V1) if abs(V1) > 1e-12 else (np.nan + 0j)
    m_2w = float(np.real((U2 / ds.thickness_m) / E2_2w)) if abs(E2_2w) > 1e-12 else float("nan")
    return HarmonicSummarySI(
        n_pts=int(n_dft),
        drift_rate_m_s=float(k_rate),
        drift_cycle_m=drift_cycle_m,
        d33_reg_mv=d33_reg_mv,
        d33_1w_real_mv=float(np.real(d33_star)),
        d33_1w_imag_mv=float(np.imag(d33_star)),
        d33_1w_mag_mv=float(abs(d33_star)),
        phase_1w_deg=float(np.degrees(np.angle(d33_star))) if np.isfinite(d33_star) else float("nan"),
        u1_m=float(abs(U1)),
        u2_m=float(abs(U2)),
        m_2w_m2_V2=m_2w,
        h_rms_m=h_rms_m,
        h_rel_pct=h_rel_pct,
    )
