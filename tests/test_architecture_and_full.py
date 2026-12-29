"""Comprehensive architecture, SI numerical parity (Sample88 synthetic suite), and offscreen GUI tests.

- All GUI tests use an isolated `TemporaryDirectory` for `data_dir` and `export_dir`.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SAMPLE88 = ROOT / "examples" / "Sample88"


def test_zero_ui_imports_in_lower_layers() -> None:
    """Verify io_layer, core, and state import zero PySide6/Qt modules."""
    code = (
        "import sys; "
        "import io_layer, core, state; "
        "bad = [m for m in sys.modules if 'PySide6' in m or 'Qt' in m]; "
        "assert not bad, f'Unexpected UI imports: {bad}'"
    )
    res = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"Lower-layer isolation failed: {res.stderr}\n{res.stdout}"


def test_generic_sample_name() -> None:
    """Verify arbitrary sample names are accepted at both unit_converter and ProjectStore layers."""
    from io_layer import unit_converter as U
    from state.project_store import ProjectStore

    store = ProjectStore()
    fake = U.PZMDatasetSI(
        uid="mock1",
        sample_id="88",
        name="Sample88-Mock-1",
        thickness_m=8e-6,
        area_m2=7.069e-6,
        freq_hz=100.0,
        amp_v=800.0,
        t_s=np.linspace(0, 0.01, 10),
        v_v=np.zeros(10),
        d_cm2=np.zeros(10),
        u_m=np.zeros(10),
    )
    assert store.add_pzm(fake) and store.pzm[fake.uid] is fake


def test_p1_splice_guard_disables_r2_subtraction() -> None:
    """Verify three-loop spliced P1 record ignores R2 leakage subtraction."""
    from core.pipelines.preprocess import apply_leakage_compensation_si

    t = np.linspace(0, 0.01, 50)
    v = 100.0 * np.sin(2 * np.pi * 100 * t)
    d = np.linspace(-0.05, 0.05, 50)
    d_corr, leak = apply_leakage_compensation_si(t, v, d, 7.069e-6, 1e9, is_spliced_p1=True)
    assert np.allclose(leak, 0.0)
    assert np.allclose(d_corr, d)


def test_sample88_synthetic_numerical_parity() -> None:
    """Verify SI numerical parity against synthetic Sample88 ground truths."""
    from core.models.electrostriction import compute_harmonics_si, fit_katsouras_si, predict_d33_si
    from core.models.kinetics import analyze_pm_si
    from core.models.leakage import analyze_lm_si
    from io_layer import unit_converter as U
    from io_layer.parsers import load_any_file

    # 1. Sample88-LowB.csv -> pure electrostriction Q = -2.4, d_ES = -38.08 pm/V, 2w u2 ~ 0.140 nm
    p_low = SAMPLE88 / "Sample88-LowB.csv"
    assert p_low.exists(), f"Missing synthetic fixture: {p_low}"
    b_low = load_any_file(p_low, thickness_m=8e-6, area_m2=7.069e-6, freq_hz=100.0)
    assert len(b_low.pzm) == 1
    kat = fit_katsouras_si(b_low.pzm[0], r2_ohm=float("inf"), centered=False, drift_mode="raw")
    assert kat["ok_k"]
    assert abs(kat["q_a"] - (-2.4)) < 1e-3, f"Q_A={kat['q_a']}"
    assert abs(kat["q_k"] - (-2.4)) < 1e-3, f"Q_K={kat['q_k']}"
    d_es = U.mV_to_pmV(predict_d33_si(kat["q_k"], U.uC_cm2_to_C_m2(5.6), 16.0))
    assert abs(d_es - (-38.08)) < 0.02, f"d_ES={d_es}"
    harm = compute_harmonics_si(b_low.pzm[0])
    assert abs(U.m_to_nm(harm.u2_m) - 0.140) < 0.005, f"u2={U.m_to_nm(harm.u2_m)}"

    # 2. Sample88-YDPU.dat -> P0 = 5.6 uC/cm2, Pr = 6.0 uC/cm2, eta = 93.33%
    bpm = load_any_file(SAMPLE88 / "Sample88-YDPU.dat")
    assert len(bpm.pm) == 1
    pm_res = analyze_pm_si(bpm.pm[0])
    assert pm_res.sequence == "YDPU"
    assert abs(U.C_m2_to_uC_cm2(pm_res.p0_cm2) - 5.6) < 0.005
    assert abs(U.C_m2_to_uC_cm2(pm_res.pr_cm2) - 6.0) < 0.005
    assert abs(pm_res.eta_pct - 93.3333) < 0.05

    # 3. Sample88-LM.dat -> ascending branch R_dc = 80 GOhm, n = 1.0
    blm = load_any_file(SAMPLE88 / "Sample88-LM.dat")
    assert len(blm.lm) == 1
    lm_res = analyze_lm_si(blm.lm[0])
    assert abs(U.ohm_to_gohm(lm_res.r_dc_ohm) - 80.0) < 0.05
    assert abs(lm_res.power_n - 1.0) < 0.01

    # 4. Sample88-CVM.dat -> eps_r = 16.0, d33 = -37.5 pm/V
    bcvm = load_any_file(SAMPLE88 / "Sample88-CVM.dat")
    assert len(bcvm.cvm) == 1
    assert abs(bcvm.cvm[0].eps_r - 16.0) < 1e-4
    assert abs(U.mV_to_pmV(bcvm.cvm[0].d33_av_mv) - (-37.5)) < 0.01

    # 5. Sample88-3Loop.dat -> 3 channels (P1 spliced, P2, P3)
    b3 = load_any_file(SAMPLE88 / "Sample88-3Loop.dat")
    assert [d.channel for d in b3.pzm] == ["P1", "P2", "P3"]
    assert b3.pzm[0].is_spliced_p1 and not b3.pzm[1].is_spliced_p1


def test_kai_nls_merz_convergence() -> None:
    """Verify KAI, NLS, and Merz fitting convergence on synthetic SI switching curves."""
    from core.models.kinetics import fit_kai_si, fit_merz_si, fit_nls_si

    t_s = np.geomspace(1e-5, 1e-1, 40)
    tau_true = 2e-3
    n_true = 1.5
    p_sat = 0.12
    p_kai = p_sat * (1.0 - np.exp(-((t_s / tau_true) ** n_true)))
    res_kai = fit_kai_si(t_s, p_kai, linear=False)
    assert res_kai["R2"] > 0.99 and abs(res_kai["n"] - n_true) < 0.15

    res_nls = fit_nls_si(t_s, p_kai)
    assert res_nls["R2"] > 0.98

    e_vm = np.array([60e6, 75e6, 90e6, 110e6, 130e6])
    ea_true = 750e6
    t0_true = 1e-7
    tau_merz = t0_true * np.exp(ea_true / e_vm)
    res_merz = fit_merz_si(e_vm, tau_merz)
    assert res_merz["R2"] > 0.999 and abs(res_merz["Ea_vm"] - ea_true) / ea_true < 1e-3


def test_offscreen_gui_workflow_and_exports() -> None:
    """Verify MainWindow offscreen startup, tree, point exclusion, context-aware top_card, and exports."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtWidgets import QApplication
    from ui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        win = MainWindow(data_dir=tmp_path / "data", export_dir=tmp_path / "exports")

        syn = ROOT / "examples" / "synthetic_pe_loop.csv"
        assert syn.exists()
        n = win.import_file_direct(syn)
        assert n == 1
        uid = next(iter(win.store.pzm.keys()))
        win._on_record_selected("PZM", uid)

        # Point exclusion round-trip
        win.pzm_ws._on_point_toggled(5)
        assert 5 in win.store.get_recipe(uid).excluded_indices
        win.pzm_ws._on_point_toggled(5)
        assert win.store.get_recipe(uid).excluded_indices == []

        # Context-aware top_card visibility
        win.tabs.setCurrentIndex(win.TAB_PZM)
        assert not win.top_card.isHidden()
        win.tabs.setCurrentIndex(win.TAB_PM)
        assert win.top_card.isHidden()
        win.tabs.setCurrentIndex(win.TAB_LM)
        assert win.top_card.isHidden()
        win.tabs.setCurrentIndex(win.TAB_VAL)
        assert not win.top_card.isHidden()

        win.val_ws.p0_spin.setValue(4.1)
        win.val_ws.eps_spin.setValue(15)
        win.val_ws.flush_inputs()
        assert win.val_ws.summary_table.rowCount() == 6
        before_redraws = win.val_ws.plot_redraw_count
        win.val_ws.notes_edit.setText("测试备注不触发重绘")
        assert win.val_ws.plot_redraw_count == before_redraws

        xlsx_path = tmp_path / "report.xlsx"
        win.val_ws.export_excel_report(xlsx_path)
        assert xlsx_path.exists() and xlsx_path.stat().st_size > 1000

        win.close()


if __name__ == "__main__":
    test_zero_ui_imports_in_lower_layers()
    print("[PASS] test_zero_ui_imports_in_lower_layers")
    test_generic_sample_name()
    print("[PASS] test_generic_sample_name")
    test_p1_splice_guard_disables_r2_subtraction()
    print("[PASS] test_p1_splice_guard_disables_r2_subtraction")
    test_sample88_synthetic_numerical_parity()
    print("[PASS] test_sample88_synthetic_numerical_parity")
    test_kai_nls_merz_convergence()
    print("[PASS] test_kai_nls_merz_convergence")
    test_offscreen_gui_workflow_and_exports()
    print("[PASS] test_offscreen_gui_workflow_and_exports")
    print("ALL TESTS PASSED")
