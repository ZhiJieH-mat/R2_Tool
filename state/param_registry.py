"""Per-sample derived & confirmed SI parameter registry (zero UI dependencies).

Stores derived physical parameters in strict SI units alongside provenance tags
(source module, record uid, timestamp). Downstream modules (e.g. Validation)
read from this registry ONLY on explicit user action ("从样品参数池载入"),
never silently overwriting manual inputs.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional


# Canonical SI parameter keys & their display metadata
PARAM_SPECS: Dict[str, Dict[str, str]] = {
    "p0": {"label": "P₀ (退极化后剩极化)", "si_unit": "C/m²", "display_unit": "μC/cm²"},
    "pr": {"label": "Pr (剩极化)", "si_unit": "C/m²", "display_unit": "μC/cm²"},
    "eps_r": {"label": "εr (相对介电常数)", "si_unit": "1", "display_unit": "1"},
    "cvm_d33": {"label": "CVM d₃₃", "si_unit": "m/V", "display_unit": "pm/V"},
    "pzm_d33": {"label": "PZM d₃₃", "si_unit": "m/V", "display_unit": "pm/V"},
    "q33_liu": {"label": "Q₃₃ (Liu 高场)", "si_unit": "m⁴/C²", "display_unit": "m⁴/C²"},
    "q33_kat": {"label": "Q₃₃ (Katsouras)", "si_unit": "m⁴/C²", "display_unit": "m⁴/C²"},
    "dc_kat": {"label": "d_c (Katsouras 附加项)", "si_unit": "m/V", "display_unit": "pm/V"},
    "r_dc": {"label": "R_dc (LM 直流电阻)", "si_unit": "Ω", "display_unit": "GΩ"},
    "ea": {"label": "Ea (Merz 激活场)", "si_unit": "V/m", "display_unit": "MV/m"},
}


@dataclass(frozen=True)
class ParamEntry:
    """Single SI parameter value with provenance."""

    key: str
    value_si: float
    source_module: str  # e.g. "PM", "CVM", "PZM", "Katsouras", "LM", "Kinetics", "Manual"
    source_uid: str = ""
    source_label: str = ""
    note: str = ""
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: Dict[str, Any]) -> "ParamEntry":
        return cls(
            key=str(raw.get("key", "")),
            value_si=float(raw.get("value_si", 0.0)),
            source_module=str(raw.get("source_module", "")),
            source_uid=str(raw.get("source_uid", "")),
            source_label=str(raw.get("source_label", "")),
            note=str(raw.get("note", "")),
            updated_at=str(raw.get("updated_at", "")),
        )


class SampleParamRegistry:
    """Per-sample SI parameter pool with optional change subscribers."""

    def __init__(self) -> None:
        self.state_tag = ""
        self._data: Dict[str, Dict[str, ParamEntry]] = {}
        self._listeners: List[Callable[[str, str, ParamEntry], None]] = []

    def scoped(self,sample_id):
        sid=(sample_id or "default").strip() or "default"
        return sid+" / "+self.state_tag if self.state_tag else sid

    def subscribe(self, callback: Callable[[str, str, ParamEntry], None]) -> None:
        if callback not in self._listeners:
            self._listeners.append(callback)

    def unsubscribe(self, callback: Callable[[str, str, ParamEntry], None]) -> None:
        if callback in self._listeners:
            self._listeners.remove(callback)

    def set_param(
        self,
        sample_id: str,
        key: str,
        value_si: float,
        source_module: str,
        *,
        source_uid: str = "",
        source_label: str = "",
        note: str = "",
    ) -> ParamEntry:
        sid = self.scoped(sample_id)
        entry = ParamEntry(
            key=key,
            value_si=float(value_si),
            source_module=source_module,
            source_uid=source_uid,
            source_label=source_label,
            note=note,
        )
        self._data.setdefault(sid, {})[key] = entry
        for cb in list(self._listeners):
            cb(sid, key, entry)
        return entry

    def get_param(self, sample_id: str, key: str) -> Optional[ParamEntry]:
        sid = self.scoped(sample_id)
        return self._data.get(sid, {}).get(key)

    def get_value(self, sample_id: str, key: str, default: Optional[float] = None) -> Optional[float]:
        entry = self.get_param(sample_id, key)
        return entry.value_si if entry is not None else default

    def sample_params(self, sample_id: str) -> Dict[str, ParamEntry]:
        sid = self.scoped(sample_id)
        return dict(self._data.get(sid, {}))

    def sample_ids(self) -> List[str]:
        return sorted(self._data.keys())

    def clear_sample(self, sample_id: str) -> None:
        self._data.pop((sample_id or "default").strip() or "default", None)

    def clear_all(self) -> None:
        self._data.clear()

    def to_dict(self) -> Dict[str, Dict[str, Any]]:
        return {
            sid: {k: entry.to_dict() for k, entry in params.items()}
            for sid, params in self._data.items()
        }

    def load_dict(self, raw: Dict[str, Any]) -> None:
        self._data.clear()
        if not isinstance(raw, dict):
            return
        for sid, params in raw.items():
            if not isinstance(params, dict):
                continue
            bucket: Dict[str, ParamEntry] = {}
            for k, v in params.items():
                if isinstance(v, dict):
                    bucket[str(k)] = ParamEntry.from_dict(v)
            if bucket:
                self._data[str(sid)] = bucket
