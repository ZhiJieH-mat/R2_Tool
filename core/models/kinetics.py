"""Layer 2 — 物理模型库：翻转动力学（KAI / NLS / Merz）与 PM 脉冲配对（XUNDP / -YDPU--）。

所有计算严格采用 SI 单位（s, V, V/m, A, C/m²）。
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from core.fitting_engine import solve_profiled_grid_nls
from io_layer import unit_converter as U


def _r2_score(y: np.ndarray, pred: np.ndarray) -> float:
    ss = float(np.sum((y - np.mean(y)) ** 2))
    return float(1.0 - np.sum((y - pred) ** 2) / ss) if ss > 0 else float("nan")


# ---------------------------------------------------------------- PM 脉冲分析 (XUNDP / YDPU)
@dataclass
class PMAnalysisSI:
    sequence: str
    columns: dict[str, np.ndarray]
    summary_text: str
    plots: list[tuple[str, str, list]]
    p0_cm2: float | None = None
    pr_cm2: float | None = None
    eta_pct: float | None = None
    dp1_cm2: float | None = None
    dp2_cm2: float | None = None


def analyze_pm_si(rec: U.PMDatasetSI) -> PMAnalysisSI:
    if rec.sequence == "XUNDP":
        columns = {}
        plots = []
        pairs = []
        for name, base in (("P", "U"), ("N", "D")):
            pw, bw = rec.pulses[name], rec.pulses[base]
            if not np.allclose(pw.t_s, bw.t_s, atol=1e-12, rtol=1e-5):
                raise ValueError(f"{name}/{base} 两脉冲相对时间不匹配")
            bg = bw.p_cm2 - bw.p_cm2[0]
            z_cm2 = pw.p_cm2 - bg
            t_us = U.s_to_us(pw.t_s)
            net_mA = U.A_to_mA(pw.i_a - bw.i_a)
            z_uc = U.C_m2_to_uC_cm2(z_cm2)
            pairs.append((pw.v_v, z_uc, f"{name}−{base}"))
            columns.update({
                f"{name}_us": t_us,
                f"{name}_V": pw.v_v,
                f"{name}_uC_cm2": U.C_m2_to_uC_cm2(pw.p_cm2),
                f"{base}_zero": U.C_m2_to_uC_cm2(bg),
                f"{name}_corrected": z_uc,
                f"{name}_delta": z_uc - z_uc[0],
                f"{name}_net_mA": net_mA,
                f"{base}_V": bw.v_v,
            })
            plots.append((t_us, net_mA, f"{name}−{base}"))
        delta_uc = [float(z[-1] - z[0]) for _, z, _ in pairs]
        msg = "   ".join(f"{k} 增量 {d:+.5g}" for (_, _, k), d in zip(pairs, delta_uc))
        msg += " μC/cm²  ·  U、D 各自起点归零，保留翻转支起点。请核对同向电压重合度。"
        return PMAnalysisSI(
            sequence="XUNDP",
            columns=columns,
            summary_text=msg,
            plots=[
                ("V (V)", "校正极化 (μC/cm²)", pairs),
                ("相对时间 (μs)", "差分电流 (mA)", plots),
                ("相对时间 (μs)", "电压 (V)", [(columns[n + "_us"], columns[k + "_V"], k) for n, b in (("P", "U"), ("N", "D")) for k in (n, b)]),
            ],
        )

    if rec.sequence == "YDPU":
        y, d, p, u = rec.pulses["Y"], rec.pulses["D"], rec.pulses["P"], rec.pulses["U"]
        for sym, pw in (("D", d), ("P", p), ("U", u)):
            if not np.allclose(y.t_s, pw.t_s, atol=1e-5, rtol=1e-4):
                raise ValueError(f"Y/{sym} 脉冲相对时间不匹配")
        t_ms = U.s_to_ms(y.t_s)
        y0 = y.p_cm2 - y.p_cm2[0]
        d0 = d.p_cm2 - d.p_cm2[0]
        p0_p = p.p_cm2 - p.p_cm2[0]
        u0 = u.p_cm2 - u.p_cm2[0]
        dp1_si = d0 - y0
        dp2_si = p0_p - u0
        p0_cum_si = dp1_si - 0.5 * dp2_si
        pr_si = 0.5 * float(dp2_si[-1])
        p0_si = float(p0_cum_si[-1])
        eta_pct = 100.0 * p0_si / pr_si if abs(pr_si) > 1e-12 else float("nan")
        dp1_uc = U.C_m2_to_uC_cm2(dp1_si)
        dp2_uc = U.C_m2_to_uC_cm2(dp2_si)
        p0_cum_uc = U.C_m2_to_uC_cm2(p0_cum_si)
        columns = dict(
            t_ms=t_ms,
            Y_zero_uC_cm2=U.C_m2_to_uC_cm2(y0),
            D_zero_uC_cm2=U.C_m2_to_uC_cm2(d0),
            P_zero_uC_cm2=U.C_m2_to_uC_cm2(p0_p),
            U_zero_uC_cm2=U.C_m2_to_uC_cm2(u0),
            D_minus_Y_uC_cm2=dp1_uc,
            P_minus_U_uC_cm2=dp2_uc,
            P0_cum_uC_cm2=p0_cum_uc,
            Y_net_mA=U.A_to_mA(y.i_a - d.i_a),
            P_net_mA=U.A_to_mA(p.i_a - u.i_a),
        )
        msg = (
            f"R 组初态读出 (-YDPU--)  ·  D−Y = {dp1_uc[-1]:.5f}  ·  P−U = {dp2_uc[-1]:.5f}  ·  "
            f"Pr = {U.C_m2_to_uC_cm2(pr_si):.5f}  ·  P₀ = {U.C_m2_to_uC_cm2(p0_si):.5f} μC/cm² "
            f"({U.C_m2_to_mC_m2(p0_si):.4f} mC/m²)  ·  η = {eta_pct:.2f}%\n"
            "适用前提：充分翻转且正负饱和剩余极化近似对称（四脉冲初态读出假设）；η 不等同于微观晶区取向百分比。"
        )
        return PMAnalysisSI(
            sequence="YDPU",
            columns=columns,
            summary_text=msg,
            plots=[
                ("相对时间 (ms)", "极化增量 (μC/cm²)", [(t_ms, dp1_uc, "D−Y (ΔP1)"), (t_ms, dp2_uc, "P−U (ΔP2)"), (t_ms, p0_cum_uc, "P0 累积")]),
                ("相对时间 (ms)", "差分电流 (mA)", [(t_ms, U.A_to_mA(y.i_a - d.i_a), "Y−D"), (t_ms, U.A_to_mA(p.i_a - u.i_a), "P−U")]),
                ("相对时间 (ms)", "电压 (V)", [(t_ms, y.v_v, "Y"), (t_ms, d.v_v, "D"), (t_ms, p.v_v, "P"), (t_ms, u.v_v, "U")]),
            ],
            p0_cm2=p0_si,
            pr_cm2=pr_si,
            eta_pct=eta_pct,
            dp1_cm2=float(dp1_si[-1]),
            dp2_cm2=float(dp2_si[-1]),
        )

    raise ValueError(f"暂不支持的 PM 脉冲序列：{rec.sequence}（当前支持 XUNDP 与 YDPU）")


# ---------------------------------------------------------------- 读取沿与平台提取 (SI)
def extract_plateau_si(pw: U.PulseWaveSI, vset: float) -> tuple[float, float, float, float]:
    """返回 (width_s, top_v, overshoot_ratio, risetime_s)。"""
    t = pw.t_s
    v = pw.polarity * pw.v_v
    high = np.flatnonzero(v > 0.9 * vset)
    if len(high) < 5:
        raise ValueError("无平台")
    mid = int(high[len(high) // 2])
    top = float(np.median(v[high]))
    ends = []
    rise_s = float("nan")
    for idx_r, region in enumerate((np.arange(mid), np.arange(mid, len(t)))):
        ix = region[(v[region] > 0.2 * top) & (v[region] < 0.8 * top)]
        if len(ix) < 3:
            raise ValueError("读取沿不足")
        sl, ic = np.polyfit(v[ix], t[ix], 1)
        ends.append(float(sl * top + ic))
        if idx_r == 0:
            rise_s = abs(float(sl * top))
    width_s = ends[1] - ends[0]
    if width_s <= 0:
        raise ValueError("平台宽度无效")
    return width_s, top, float(np.max(v) / vset), rise_s


def extract_kinetics_points_si(pm_list: list[U.PMDatasetSI], pol: int = 0) -> list[U.KineticsPointSI]:
    """从 PMDatasetSI 列表提取翻转动力学点（严格 SI：V/m, s, C/m²）。"""
    out: list[U.KineticsPointSI] = []
    series = set()
    for pm_rec in pm_list:
        if pm_rec.sequence != "XUNDP":
            raise ValueError(f"动力学分析需要 XUNDP 序列，当前为 {pm_rec.sequence}")
        series.add((pm_rec.name, pm_rec.thickness_m, pm_rec.area_m2, pm_rec.read_delay_s))
        V = pm_rec.amp_v
        if min(V, pm_rec.thickness_m) <= 0:
            raise ValueError("场强或厚度异常")
        an = analyze_pm_si(pm_rec)
        flags = []
        if pm_rec.status != 0:
            flags.append(f"状态 {pm_rec.status}")
        data = []
        rises = []
        for k in ([0], [1], [0, 1])[pol]:
            sym, base_sym = ("P", "U") if k == 0 else ("N", "D")
            sign = 1 if k == 0 else -1
            y_cm2 = U.uC_cm2_to_C_m2(sign * float(an.columns[sym + "_delta"][-1]))
            try:
                w_s, v_top, peak, r_s = extract_plateau_si(pm_rec.pulses[sym], V)
                wb_s, vb_top, pb, _ = extract_plateau_si(pm_rec.pulses[base_sym], V)
                if abs(wb_s / w_s - 1.0) > 0.15 or abs(vb_top / v_top - 1.0) > 0.1:
                    flags.append("背景不匹配")
                if max(peak, pb) > 1.1 or abs(v_top / V - 1.0) > 0.1:
                    flags.append("过冲或场偏差")
                rises.append(r_s)
            except ValueError as err:
                flags.append(str(err))
                w_s = v_top = float("nan")
            data.append([v_top / pm_rec.thickness_m if np.isfinite(v_top) else np.nan, w_s, y_cm2])
        m = np.mean(data, axis=0)
        out.append(U.KineticsPointSI(
            index=pm_rec.table_index,
            group_vm=V / pm_rec.thickness_m,
            e_vm=float(m[0]),
            t_s=float(m[1]),
            psw_cm2=float(m[2]),
            flag="、".join(dict.fromkeys(flags)),
            source=pm_rec.source,
            risetime_s=float(np.nanmean(rises)) if rises else float("nan"),
        ))
    if len(series) > 1:
        raise ValueError("样品、几何或读取间隔混杂，请按条件拆分")
    return out


# ---------------------------------------------------------------- KAI / NLS / Merz 模型
def kai_response(t, A, t0, n):
    return -A * np.expm1(-np.exp(np.clip(n * (np.log(t) - np.log(t0)), -700, 40)))


def nls_response(t, A, t0, w):
    """NLS (Nucleation-Limited Switching) Lorentzian log-time distribution model."""
    t_arr = np.asarray(t, dtype=float)
    ln_t = np.log(t_arr)
    ln_t0 = np.log(t0)
    # 41-point quadrature over u = (ln(tau) - ln(t0)) / w in [-10, 10]
    u = np.linspace(-10.0, 10.0, 41)
    du = u[1] - u[0]
    weight = (1.0 / np.pi) / (1.0 + u * u)
    weight = weight / (np.sum(weight) * du)  # normalized on truncated domain
    # shape broadcast: (..., len(t), len(u))
    ln_tau = np.expand_dims(ln_t0, -1)[..., None] + np.expand_dims(w, -1)[..., None] * u
    x = np.clip(2.0 * (ln_t[..., None] - ln_tau), -700.0, 40.0)
    kernel = -np.expm1(-np.exp(x))
    return A * np.sum(kernel * weight * du, axis=-1)


def fit_kai_si(t_s: np.ndarray, y_cm2: np.ndarray, linear: bool = False, sat_cm2: float = 0.0) -> dict:
    t, y = np.asarray(t_s, float), np.asarray(y_cm2, float)
    if len(np.unique(t)) < 4 or np.min(t) <= 0 or np.ptp(y) <= 0 or np.max(y) <= 0:
        raise ValueError("需 ≥4 个不同正脉宽及变化的极化量")
    lo, hi = float(np.log(np.min(t) / 100.0)), float(np.log(np.max(t) * 100.0))

    def basis(t_arr, a, b):
        return kai_response(t_arr, 1.0, np.exp(a[..., None]), np.exp(b[..., None]))

    A, ln_t0, ln_n = solve_profiled_grid_nls(
        t, y, basis,
        bounds=((lo, hi), (float(np.log(0.08)), float(np.log(8.0)))),
        init_center=((lo + hi) * 0.5, float(np.log(0.8))),
    )
    t0, n = float(np.exp(ln_t0)), float(np.exp(ln_n))
    if A <= 0:
        raise ValueError("饱和值无效")
    used = np.ones(len(t), bool)
    lr = float("nan")
    if linear:
        A = sat_cm2 or A
        used = (y > 0) & (y < A * (1.0 - 1e-10))
        if len(np.unique(t[used])) < 3:
            raise ValueError("线性化区间 0<P<A 内不足 3 档")
        x = np.log(t[used])
        z = np.log(-np.log1p(-y[used] / A))
        n, c = np.polyfit(x, z, 1)
        if n <= 0 or abs(c / n) > 100:
            raise ValueError("线性化斜率或截距异常")
        t0 = float(np.exp(-c / n))
        lr = _r2_score(z, n * x + c)
    pred = kai_response(t, A, t0, n)
    q = t0 * np.exp(np.clip(np.log(-np.log1p(-np.array([0.5, 0.9, 0.95]))) / n, -300, 300))
    r2 = _r2_score(y, pred)
    flags = []
    if not (np.min(t) < t0 < np.max(t)):
        flags.append("t0 超范围")
    if q[2] > np.max(t) or np.max(y) < 0.95 * A:
        flags.append("平台不足")
    if n <= 0.08001 or n >= 7.9999:
        flags.append("指数边界")
    if r2 < 0.9:
        flags.append("R²<0.90")
    return dict(
        model="KAI", A_cm2=float(A), t0_s=float(t0), n=float(n), w=float("nan"),
        t50_s=float(q[0]), t90_s=float(q[1]), t95_s=float(q[2]),
        R2=r2, RMSE_cm2=float(np.sqrt(np.mean((y - pred) ** 2))),
        linear_R2=lr, quality="、".join(flags) or "通过", used=used, pred_cm2=pred,
    )


def fit_nls_si(t_s: np.ndarray, y_cm2: np.ndarray) -> dict:
    """NLS 洛伦兹分布拟合（SI 单位），返回与 fit_kai_si 对齐的字典结构。"""
    t, y = np.asarray(t_s, float), np.asarray(y_cm2, float)
    if len(np.unique(t)) < 4 or np.min(t) <= 0 or np.ptp(y) <= 0 or np.max(y) <= 0:
        raise ValueError("需 ≥4 个不同正脉宽及变化的极化量")
    lo, hi = float(np.log(np.min(t) / 100.0)), float(np.log(np.max(t) * 100.0))

    def basis(t_arr, a, b):
        return nls_response(t_arr, 1.0, np.exp(a), np.exp(b))

    A, ln_t0, ln_w = solve_profiled_grid_nls(
        t, y, basis,
        bounds=((lo, hi), (float(np.log(0.05)), float(np.log(10.0)))),
        init_center=((lo + hi) * 0.5, float(np.log(1.0))),
        steps=8, grid_n=21,
    )
    t0, w = float(np.exp(ln_t0)), float(np.exp(ln_w))
    if A <= 0:
        raise ValueError("饱和值无效")
    pred = nls_response(t, A, t0, w)
    # 数值反求 t50 / t90 / t95
    grid = np.geomspace(np.min(t) / 100.0, np.max(t) * 100.0, 400)
    frac = nls_response(grid, 1.0, t0, w)
    t50 = float(np.interp(0.50, frac, grid))
    t90 = float(np.interp(0.90, frac, grid))
    t95 = float(np.interp(0.95, frac, grid))
    r2 = _r2_score(y, pred)
    flags = []
    if not (np.min(t) < t0 < np.max(t)):
        flags.append("t0 超范围")
    if t95 > np.max(t) or np.max(y) < 0.95 * A:
        flags.append("平台不足")
    if r2 < 0.9:
        flags.append("R²<0.90")
    return dict(
        model="NLS", A_cm2=float(A), t0_s=float(t0), n=float("nan"), w=float(w),
        t50_s=t50, t90_s=t90, t95_s=t95,
        R2=r2, RMSE_cm2=float(np.sqrt(np.mean((y - pred) ** 2))),
        linear_R2=float("nan"), quality="、".join(flags) or "通过",
        used=np.ones(len(t), bool), pred_cm2=pred,
    )


def fit_merz_si(e_vm: np.ndarray, t0_s: np.ndarray) -> dict:
    """Merz 激活场回归：ln(t0 / 1 ms) = intercept + slope * (1000 / E_MVm)，输出严格 SI (Ea_vm, t_inf_s)。"""
    e_mvm = U.vm_to_mvm(np.asarray(e_vm, float))
    t0_ms = U.s_to_ms(np.asarray(t0_s, float))
    x = 1000.0 / e_mvm
    y = np.log(t0_ms)
    if len(np.unique(x)) < 3:
        raise ValueError("Merz 需至少 3 个不同有效场强")
    m, b = np.polyfit(x, y, 1)
    if abs(b) > 700:
        raise ValueError("截距超范围")
    ea_mvm = float(m * 1000.0)
    t_inf_ms = float(np.exp(b))
    return dict(
        Ea_vm=U.mvm_to_vm(ea_mvm),
        Ea_MVm=ea_mvm,
        t_inf_s=U.ms_to_s(t_inf_ms),
        t_inf_ms=t_inf_ms,
        slope=float(m),
        intercept=float(b),
        R2=_r2_score(y, m * x + b),
    )
