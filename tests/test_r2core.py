"""Minimal verification tests for R2_Tool using synthetic ground-truth data."""
from __future__ import annotations

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
import r2core


def load_synthetic_record() -> r2core.Record:
    ex_file = ROOT / "examples" / "synthetic_pe_loop.csv"
    assert ex_file.exists(), f"Missing example file: {ex_file}"
    t_list, v_list, p_list, d_list = [], [], [], []
    with ex_file.open("r", encoding="utf-8") as f:
        rows = (line for line in f if line.strip() and not line.lstrip().startswith("#"))
        reader = csv.DictReader(rows)
        for row in reader:
            t_list.append(float(row["t_s"]))
            v_list.append(float(row["V_V"]))
            p_list.append(float(row["P_uC_cm2"]))
            d_list.append(float(row["D_nm"]))
    return r2core.Record(
        name="synthetic_pe_loop",
        thickness_um=10.0,
        area_mm2=4.0,
        freq_hz=10.0,
        amp_v=2000.0,
        t=np.asarray(t_list, dtype=float),
        v=np.asarray(v_list, dtype=float),
        p=np.asarray(p_list, dtype=float),
        d=np.asarray(d_list, dtype=float),
    )


def test_r2_leakage_and_q_recovery():
    rec = load_synthetic_record()
    opt = r2core.Options(mode="bipolar", method="p2", drift="raw")

    res_inf = r2core.compute(rec, float("inf"), opt)
    res_true = r2core.compute(rec, 1.0, opt)

    # Without leakage subtraction (R2=inf), Ohmic leakage inflates apparent Pr and loop area
    assert res_inf.area > res_true.area * 1.15, (
        f"Expected leakage to inflate loop area: inf={res_inf.area:.2f}, 1G={res_true.area:.2f}"
    )
    assert res_inf.pr > res_true.pr * 1.15, (
        f"Expected leakage to inflate apparent Pr: inf={res_inf.pr:.3f}, 1G={res_true.pr:.3f}"
    )
    assert abs(res_inf.q_full - (-2.5)) > 0.1, (
        f"Expected uncompensated leakage to distort q_full, got {res_inf.q_full:.4f}"
    )
    # At ground-truth R2 = 1.0 GOhm, electrostriction Q recovers -2.5 m^4/C^2 accurately
    assert res_true.closure < 1e-3, f"Expected closed loop at R2=1.0 GOhm, got closure={res_true.closure:.6f}"
    assert abs(res_true.q_full - (-2.5)) < 1e-3, f"Expected q_full ~ -2.5, got {res_true.q_full:.4f}"
    assert abs(res_true.q_pos - (-2.5)) < 1e-2, f"Expected q_pos ~ -2.5, got {res_true.q_pos:.4f}"
    assert abs(res_true.q_neg - (-2.5)) < 1e-2, f"Expected q_neg ~ -2.5, got {res_true.q_neg:.4f}"
    assert res_true.q_pos_ok and res_true.q_neg_ok, "Expected high-field P2 branches to pass reversibility check"

    print(
        f"[PASS] R2_Tool synthetic test: Pr(inf)={res_inf.pr:.3f} -> Pr(1G)={res_true.pr:.3f} uC/cm^2, "
        f"q_full={res_true.q_full:.4f}, q_pos={res_true.q_pos:.4f}, q_neg={res_true.q_neg:.4f} m^4/C^2"
    )


if __name__ == "__main__":
    test_r2_leakage_and_q_recovery()
    print("All R2_Tool core tests passed.")
