"""Layer 2 — 统一拟合引擎（支持点掩码、秩与条件数检查、标准误、95% CI、残差与非线性网格剖分）。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np


@dataclass
class OLSResult:
    ok: bool
    coef: np.ndarray
    se: np.ndarray
    ci95_lo: np.ndarray
    ci95_hi: np.ndarray
    rank: int
    cond: float
    dof: int
    r2: float
    rmse: float
    y_pred: np.ndarray
    residuals: np.ndarray
    note: str = ""


def solve_linear_ols(
    X: np.ndarray,
    y: np.ndarray,
    mask: np.ndarray | None = None,
    max_cond: float = 1e10,
) -> OLSResult:
    """带掩码与病态检查的最小二乘回归。"""
    X = np.asarray(X, dtype=float)
    y = np.asarray(y, dtype=float)
    n, p = X.shape
    m = np.isfinite(y) & np.all(np.isfinite(X), axis=1)
    if mask is not None:
        m = m & np.asarray(mask, dtype=bool)
    n_valid = int(np.sum(m))
    nan_c = np.full(p, np.nan)
    nan_y = np.full(n, np.nan)
    if n_valid < p:
        return OLSResult(False, nan_c, nan_c, nan_c, nan_c, 0, float("inf"), 0, np.nan, np.nan, nan_y, nan_y, "有效点数不足")

    Xv, yv = X[m], y[m]
    sc = np.linalg.norm(Xv, axis=0)
    cond = float(np.linalg.cond(Xv / np.where(sc > 0, sc, 1.0))) if np.all(sc > 0) else float("inf")
    coef, _, rank, _ = np.linalg.lstsq(Xv, yv, rcond=None)
    rank = int(rank)
    if rank < p or not np.isfinite(cond) or cond >= max_cond:
        return OLSResult(False, nan_c, nan_c, nan_c, nan_c, rank, cond, max(n_valid - rank, 0), np.nan, np.nan, nan_y, nan_y,
                         f"设计矩阵秩亏或病态 (rank={rank}/{p}, cond={cond:.2g})")

    pred_v = Xv @ coef
    resid_v = pred_v - yv
    dof = max(n_valid - rank, 1)
    s2 = float(resid_v @ resid_v) / dof
    cov = s2 * np.linalg.pinv(Xv.T @ Xv)
    se = np.sqrt(np.abs(np.diag(cov)))
    var_y = float(np.var(yv))
    r2 = 1.0 - float(np.mean(resid_v ** 2)) / var_y if var_y > 0 else np.nan
    rmse = float(np.sqrt(np.mean(resid_v ** 2)))

    y_pred = np.full(n, np.nan)
    residuals = np.full(n, np.nan)
    y_pred[m] = pred_v
    residuals[m] = resid_v
    return OLSResult(True, coef, se, coef - 1.96 * se, coef + 1.96 * se, rank, cond, dof, r2, rmse, y_pred, residuals)


def solve_profiled_grid_nls(
    t: np.ndarray,
    y: np.ndarray,
    basis_fn: Callable[[np.ndarray, np.ndarray, np.ndarray], np.ndarray],
    bounds: tuple[tuple[float, float], tuple[float, float]],
    init_center: tuple[float, float],
    steps: int = 10,
    grid_n: int = 33,
) -> tuple[float, float, float]:
    """多轮缩放网格搜索：对 (p1, p2) 搜索并解析消去线性幅值 A >= 0。"""
    (lo1, hi1), (lo2, hi2) = bounds
    center = np.array(init_center, dtype=float)
    span = np.array([(hi1 - lo1) * 0.5, (hi2 - lo2) * 0.5], dtype=float)
    amp_best = 0.0
    for _ in range(steps):
        g1 = np.linspace(center[0] - span[0], center[0] + span[0], grid_n)
        g2 = np.linspace(center[1] - span[1], center[1] + span[1], grid_n)
        a, b = np.meshgrid(g1, g2)
        a = np.clip(a, lo1, hi1)
        b = np.clip(b, lo2, hi2)
        f = basis_fn(t, a, b)
        amp = np.maximum(0.0, (f * y).sum(-1) / np.maximum((f * f).sum(-1), 1e-100))
        err = ((amp[..., None] * f - y) ** 2).sum(-1)
        ix = np.unravel_index(int(np.argmin(err)), a.shape)
        center = np.array([float(a[ix]), float(b[ix])])
        amp_best = float(amp[ix])
        span *= 0.25
    return amp_best, float(center[0]), float(center[1])
