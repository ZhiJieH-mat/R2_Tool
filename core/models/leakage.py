"""Layer 2 — 物理模型库：直流漏电机制（欧姆 / 幂律 SCLC / Poole–Frenkel 参照），严格 SI。"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from io_layer import unit_converter as U


@dataclass
class LMAnalysisSI:
    columns: dict[str, np.ndarray]
    summary_text: str
    plots: list[tuple[str, str, list]]
    n_used: int
    r_dc_ohm: float
    power_n: float
    rmse_ohm_am2: float
    rmse_pow_am2: float
    pf_r2: float


def analyze_lm_si(rec: U.LMDatasetSI, branch: int = 0, use_median: bool = False) -> LMAnalysisSI:
    """严格 SI 漏电分析：V [V], E = V/h [V/m], J [A/m²], R = V / (J·A) [Ω]。"""
    v = rec.v_v
    e_vm = v / rec.thickness_m
    j_am2 = rec.j_med_am2 if use_median else rec.j_leak_am2
    i_a = j_am2 * rec.area_m2
    r_ohm = np.divide(v, i_a, out=np.full_like(v, np.nan, dtype=float), where=i_a != 0)

    pk = int(np.argmax(np.abs(v)))
    idx = np.arange(len(v))
    ok = (rec.point_status == 0) & (v * j_am2 > 0) & ((idx <= pk) if branch == 0 else (idx >= pk))
    if rec.status != 0:
        ok[:] = False

    e_mvm = U.vm_to_mvm(e_vm)
    j_uc = U.A_m2_to_uA_cm2(j_am2)
    r_gohm = U.ohm_to_gohm(r_ohm)
    x_si = np.abs(e_vm[ok])
    z_si = np.abs(j_am2[ok])

    cols = dict(
        V=v, E_MVm=e_mvm,
        J_uA_cm2=U.A_m2_to_uA_cm2(rec.j_leak_am2),
        median_uA_cm2=U.A_m2_to_uA_cm2(rec.j_med_am2),
        status=rec.point_status, R_GOhm=r_gohm, fit_used=ok,
    )
    curves = [(e_mvm, j_uc, "实测")]
    summary = [f"仅拟合状态正常且 V·J>0 的点，n={len(x_si)}"]
    r_dc_ohm = power_n = rmse_ohm = rmse_pow = pf_r2 = float("nan")

    if len(np.unique(x_si)) >= 3:
        # 1. 过原点欧姆拟合 J = sigma * E  ->  R_dc = h / (sigma * A) [Ω]
        sigma = float((x_si @ z_si) / (x_si @ x_si))
        r_dc_ohm = float(rec.thickness_m / (sigma * rec.area_m2)) if sigma > 0 else float("nan")
        pred_ohm_si = sigma * x_si
        rmse_ohm = float(np.sqrt(np.mean((z_si - pred_ohm_si) ** 2)))

        # 2. 幂律 / SCLC 对数拟合 ln|J| = ln(k) + n ln|E|
        n_exp, b_log = np.polyfit(np.log(x_si), np.log(z_si), 1)
        power_n = float(n_exp)
        pred_pow_si = np.exp(b_log) * (x_si ** n_exp)
        rmse_pow = float(np.sqrt(np.mean((z_si - pred_pow_si) ** 2)))

        # 3. Poole–Frenkel 诊断：ln(|J|/|E|) vs sqrt(|E|)
        pf_x = np.sqrt(x_si)
        pf_y = np.log(z_si / x_si)
        pf_sl, pf_ic = np.polyfit(pf_x, pf_y, 1)
        pf_ss = float(np.sum((pf_y - np.mean(pf_y)) ** 2))
        pf_r2 = float(1.0 - np.sum((pf_y - (pf_sl * pf_x + pf_ic)) ** 2) / pf_ss) if pf_ss > 0 else float("nan")

        for key, pred_si in (("Ohm", pred_ohm_si), ("Power", pred_pow_si)):
            vals = np.full_like(j_uc, np.nan)
            vals[ok] = U.A_m2_to_uA_cm2(pred_si) * np.sign(v[ok])
            cols[key] = vals
            curves.append((e_mvm[ok], vals[ok], key))

        summary.append(f"Ohm RMSE {U.A_m2_to_uA_cm2(rmse_ohm):.4g} μA/cm²")
        summary.append(f"Power (n={power_n:.4g}) RMSE {U.A_m2_to_uA_cm2(rmse_pow):.4g} μA/cm²")
        summary.append(f"Poole–Frenkel R²={pf_r2:.4f}")
        summary.append(f"\n直流 R₂ 参考 {U.ohm_to_gohm(r_dc_ohm):.5g} GΩ（过原点欧姆拟合，不写入交流设置）")
    else:
        summary.append("有效场强不足，暂停拟合")

    return LMAnalysisSI(
        columns=cols,
        summary_text="   ".join(summary),
        plots=[
            ("E (MV/m)", "J (μA/cm²)", curves),
            ("E (MV/m)", "V/I (GΩ)", [(e_mvm, r_gohm, "带符号"), (e_mvm[ok], r_gohm[ok], "拟合用点")]),
        ],
        n_used=int(len(x_si)),
        r_dc_ohm=r_dc_ohm,
        power_n=power_n,
        rmse_ohm_am2=rmse_ohm,
        rmse_pow_am2=rmse_pow,
        pf_r2=pf_r2,
    )
