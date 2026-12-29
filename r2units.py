"""Backward-compatibility facade re-exporting SI unit converters & AIX binary parser for legacy r2core/r2lab/r2kinetics."""

from __future__ import annotations

from io_layer.unit_converter import *  # noqa: F401, F403
from io_layer.unit_converter import (
    CVMSummarySI as CVMRecord,
    D_STAR_SI,
    EPS0 as EPS0_F_M,
    KineticsPointSI as KineticsPoint,
    LMDatasetSI as LMRecord,
    PMDatasetSI as PMRecord,
    PulseWaveSI as PulseWave,
)
from io_layer.parsers.aix_binary import read_aix_tables  # noqa: F401
from core.models.electrostriction import HarmonicSummarySI as HarmonicSummary  # noqa: F401

D_STAR_UC_CM2: float = D_STAR_SI * 100.0


def loop_area_kJ_m3(e_mvm, p_uC_cm2) -> float:
    """Compute hysteresis loop area W = ∮ E dP in kJ/m³ (1 MV/m * 1 μC/cm² = 10 kJ/m³)."""
    import numpy as np
    e = np.asarray(e_mvm, dtype=float)
    p = np.asarray(p_uC_cm2, dtype=float)
    if len(e) < 2:
        return 0.0
    return float(10.0 * np.trapezoid(e, p))


def integ_v_to_leak_uC_cm2(integ_v_s, area_mm2: float, r2_gohm: float):
    """Convert ∫V dt [V·s] / (A [mm²] * R2 [GΩ]) to μC/cm²."""
    import numpy as np
    arr = np.asarray(integ_v_s, dtype=float)
    if not np.isfinite(r2_gohm) or r2_gohm <= 0 or area_mm2 <= 0:
        return np.zeros_like(arr)
    # 1 C/m² = 100 μC/cm²; A_m2 = area_mm2 * 1e-6; R_ohm = r2_gohm * 1e9
    return arr / (area_mm2 * 1e-6 * r2_gohm * 1e9) * 100.0


def v_to_e_mvm(v_v, thickness_um: float):
    import numpy as np
    return np.asarray(v_v, dtype=float) / float(thickness_um)


def u_nm_to_strain(u_nm, thickness_um: float):
    import numpy as np
    return np.asarray(u_nm, dtype=float) / (float(thickness_um) * 1e3)


def strain_to_u_nm(strain, thickness_um: float):
    import numpy as np
    return np.asarray(strain, dtype=float) * (float(thickness_um) * 1e3)


