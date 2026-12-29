"""Project state store: read-only SI datasets, per-record recipes, and persistence.

Zero UI dependencies (no PySide6 / matplotlib).
Maintains 100% backward compatibility with existing `records.json` and `settings.json`
while storing SI datasets, per-record `ProcessingRecipe` (excluded_indices, joint flags,
notes), and `SampleParamRegistry`.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional

import numpy as np

from io_layer import unit_converter as U
from io_layer.exporters.recipe_json import atomic_write_text
from io_layer.parsers import ParsedBatch, load_any_file
from state.param_registry import SampleParamRegistry


@dataclass
class ProcessingRecipe:
    """Mutable, JSON-serializable processing recipe for one dataset record."""

    uid: str
    excluded_indices: List[int] = field(default_factory=list)
    joint_selected: bool = False
    r2_ohm: Optional[float] = None  # None = use global / ∞
    p_ref_mode: Optional[str] = None
    strain_mode: Optional[str] = None
    phase_shift_pts: int = 0
    fit_min_frac: float = 0.70
    fit_max_frac: float = 1.00
    notes: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: Dict[str, Any]) -> "ProcessingRecipe":
        return cls(
            uid=str(raw.get("uid", "")),
            excluded_indices=[int(i) for i in raw.get("excluded_indices", [])],
            joint_selected=bool(raw.get("joint_selected", False)),
            r2_ohm=None if raw.get("r2_ohm") is None else float(raw["r2_ohm"]),
            p_ref_mode=raw.get("p_ref_mode"),
            strain_mode=raw.get("strain_mode"),
            phase_shift_pts=int(raw.get("phase_shift_pts", 0)),
            fit_min_frac=float(raw.get("fit_min_frac", 0.70)),
            fit_max_frac=float(raw.get("fit_max_frac", 1.00)),
            notes=str(raw.get("notes", "")),
        )


def _default_settings() -> Dict[str, Any]:
    return {
        "p_ref_mode": "low_abs",
        "p0_uC_cm2": 5.6,
        "init_zero": True,
        "strain_mode": "unified",
        "fit_min_frac": 0.70,
        "fit_max_frac": 1.00,
        "phase_shift_pts": 0,
        "r2_gohm": 0.0,  # 0.0 means ∞ (no R2 subtraction)
        "eps_r": 16.0,
        "cvm_d33_pm_v": -37.5,
        "pzm_d33_pm_v": -38.08,
        "last_import_dir": "",
        "last_export_dir": "",
        "active_uid": "",
    }


def _pzm_to_legacy_record(ds: U.PZMDatasetSI) -> Dict[str, Any]:
    """Serialize PZMDatasetSI to backward-compatible records.json entry."""
    return {
        "uid": ds.uid,
        "name": ds.name,
        "sample_id": ds.sample_id,
        "source": ds.source,
        "timestamp": ds.timestamp,
        "thickness_um": float(U.m_to_um(ds.thickness_m)),
        "area_mm2": float(U.m2_to_mm2(ds.area_m2)),
        "freq_hz": float(ds.freq_hz),
        "amp_v": float(ds.amp_v),
        "channel": ds.channel,
        "status": int(ds.status),
        "i_range_a": None if not np.isfinite(ds.i_range_a) else float(ds.i_range_a),
        "t_s": ds.t_s.tolist(),
        "v_v": ds.v_v.tolist(),
        "i_a": None if ds.i_a is None else ds.i_a.tolist(),
        "p_uC_cm2": U.C_m2_to_uC_cm2(ds.d_cm2).tolist(),
        "u_nm": U.m_to_nm(ds.u_m).tolist(),
        "note": ds.note,
    }


def _legacy_record_to_pzm(raw: Dict[str, Any]) -> Optional[U.PZMDatasetSI]:
    """Deserialize a legacy records.json entry into PZMDatasetSI."""
    name = str(raw.get("name", ""))
    src = str(raw.get("source") or raw.get("source_path") or "")
    try:
        t_s = np.asarray(raw.get("t_s", []), dtype=float)
        v_v = np.asarray(raw.get("v_v", []), dtype=float)
        if len(t_s) == 0 or len(v_v) == 0:
            return None
        i_raw = raw.get("i_a")
        i_a = None if i_raw is None else np.asarray(i_raw, dtype=float)
        p_raw = raw.get("p_uC_cm2")
        if p_raw is None:
            d_cm2 = np.asarray(raw.get("d_cm2", []), dtype=float)
        else:
            d_cm2 = U.uC_cm2_to_C_m2(np.asarray(p_raw, dtype=float))
        u_raw = raw.get("u_nm")
        if u_raw is None:
            u_m = np.asarray(raw.get("u_m", []), dtype=float)
        else:
            u_m = U.nm_to_m(np.asarray(u_raw, dtype=float))
        thickness_m = float(U.um_to_m(float(raw.get("thickness_um", 8.0))))
        area_m2 = float(U.mm2_to_m2(float(raw.get("area_mm2", 7.069))))
        sample_id = str(raw.get("sample_id") or U.infer_sample_id(name, src))
        i_range = raw.get("i_range_a")
        return U.PZMDatasetSI(
            uid=str(raw.get("uid", "")),
            sample_id=sample_id,
            name=name,
            thickness_m=thickness_m,
            area_m2=area_m2,
            freq_hz=float(raw.get("freq_hz", 100.0)),
            amp_v=float(raw.get("amp_v", raw.get("amplitude_v", float(np.max(np.abs(v_v)))))),
            t_s=t_s,
            v_v=v_v,
            d_cm2=d_cm2,
            u_m=u_m,
            i_a=i_a,
            i_range_a=float("nan") if i_range is None else float(i_range),
            status=int(raw.get("status", 0)),
            channel=str(raw.get("channel", raw.get("channel_role", "single"))),
            timestamp=str(raw.get("timestamp", "")),
            source=src,
            note=str(raw.get("note", "")),
        )
    except Exception:
        return None


class ProjectStore:
    """Centralized state container for datasets, recipes, settings, and param registry."""

    def __init__(self, data_dir: Optional[Path] = None, *, cache_records: bool = False) -> None:
        self.cache_records = cache_records
        self.data_dir: Optional[Path] = Path(data_dir) if data_dir is not None else None
        self.pzm: Dict[str, U.PZMDatasetSI] = {}
        self.pm: Dict[str, U.PMDatasetSI] = {}
        self.lm: Dict[str, U.LMDatasetSI] = {}
        self.cvm: Dict[str, U.CVMSummarySI] = {}
        self.recipes: Dict[str, ProcessingRecipe] = {}
        self.settings: Dict[str, Any] = _default_settings()
        self.tags={}
        self.history=[]
        self.param_registry = SampleParamRegistry()
        self.param_registry.subscribe(self._publish_history)

        self._subscribers: Dict[str, List[Callable[[Any], None]]] = {}

    # ------------------------------------------------------------------
    # Pub / Sub event bus
    # ------------------------------------------------------------------
    def _publish_history(self,sid,key,entry):
        from state.session import log
        log(self,"参数入池",sample=sid,entry=entry.to_dict())

    def subscribe(self, topic: str, callback: Callable[[Any], None]) -> None:
        bucket = self._subscribers.setdefault(topic, [])
        if callback not in bucket:
            bucket.append(callback)

    def unsubscribe(self, topic: str, callback: Callable[[Any], None]) -> None:
        bucket = self._subscribers.get(topic, [])
        if callback in bucket:
            bucket.remove(callback)

    def emit(self, topic: str, payload: Any = None) -> None:
        for cb in list(self._subscribers.get(topic, [])):
            cb(payload)

    # ------------------------------------------------------------------
    # Dataset registration
    # ------------------------------------------------------------------
    def add_pzm(self, ds: U.PZMDatasetSI, *, save: bool = False) -> bool:
        self.pzm[ds.uid] = ds
        if ds.uid not in self.recipes:
            self.recipes[ds.uid] = ProcessingRecipe(uid=ds.uid)
        self.emit("datasets_changed", {"kind": "PZM", "uid": ds.uid})
        if save:
            self.save_all()
        return True

    def add_pm(self, ds: U.PMDatasetSI) -> bool:
        self.pm[ds.uid] = ds
        self.emit("datasets_changed", {"kind": "PM", "uid": ds.uid})
        return True

    def add_lm(self, ds: U.LMDatasetSI) -> bool:
        self.lm[ds.uid] = ds
        self.emit("datasets_changed", {"kind": "LM", "uid": ds.uid})
        return True

    def add_cvm(self, ds: U.CVMSummarySI) -> bool:
        self.cvm[ds.uid] = ds
        self.emit("datasets_changed", {"kind": "CVM", "uid": ds.uid})
        return True

    def import_file(
        self,
        path: str | Path,
        *,
        thickness_m: float = 8e-6,
        area_m2: float = 7.069e-6,
        freq_hz: float = 100.0,
        save: bool = False,
    ) -> ParsedBatch:
        batch = load_any_file(
            path,
            thickness_m=thickness_m,
            area_m2=area_m2,
            freq_hz=freq_hz,
        )
        for ds in batch.pzm:
            self.add_pzm(ds, save=False)
        for ds in batch.pm:
            self.add_pm(ds)
        for ds in batch.lm:
            self.add_lm(ds)
        for ds in batch.cvm:
            self.add_cvm(ds)
        if save and batch.pzm:
            self.save_all()
        return batch

    def remove_record(self, uid: str, *, save: bool = False) -> bool:
        removed = False
        for bucket in (self.pzm, self.pm, self.lm, self.cvm):
            if uid in bucket:
                del bucket[uid]
                removed = True
        self.recipes.pop(uid, None)
        if removed:
            self.emit("datasets_changed", {"removed": uid})
            if save:
                self.save_all()
        return removed

    # ------------------------------------------------------------------
    # Recipe & query helpers
    # ------------------------------------------------------------------
    def get_recipe(self, uid: str) -> ProcessingRecipe:
        if uid not in self.recipes:
            self.recipes[uid] = ProcessingRecipe(uid=uid)
        return self.recipes[uid]

    def set_excluded_indices(self, uid: str, indices: Iterable[int], *, save: bool = False) -> ProcessingRecipe:
        rec = self.get_recipe(uid)
        rec.excluded_indices = sorted(set(int(i) for i in indices))
        from state.session import log
        log(self,"处理配方",recipe=rec.to_dict())
        self.emit("recipe_changed", {"uid": uid, "field": "excluded_indices"})
        if save:
            self.save_recipes()
        return rec

    def toggle_excluded_index(self, uid: str, idx: int, *, save: bool = False) -> ProcessingRecipe:
        rec = self.get_recipe(uid)
        idx_int = int(idx)
        if idx_int in rec.excluded_indices:
            rec.excluded_indices = [i for i in rec.excluded_indices if i != idx_int]
        else:
            rec.excluded_indices = sorted(rec.excluded_indices + [idx_int])
        from state.session import log
        log(self,"处理配方",recipe=rec.to_dict())
        self.emit("recipe_changed", {"uid": uid, "field": "excluded_indices"})
        if save:
            self.save_recipes()
        return rec

    def set_joint_selected(self, uid: str, selected: bool, *, save: bool = False) -> ProcessingRecipe:
        rec = self.get_recipe(uid)
        rec.joint_selected = bool(selected)
        from state.session import log
        log(self,"处理配方",recipe=rec.to_dict())
        self.emit("recipe_changed", {"uid": uid, "field": "joint_selected"})
        if save:
            self.save_recipes()
        return rec

    def joint_pzm_datasets(self) -> List[U.PZMDatasetSI]:
        return [ds for uid, ds in self.pzm.items() if self.get_recipe(uid).joint_selected]

    def grouped_by_sample(self) -> Dict[str, Dict[str, List[Any]]]:
        """Return {sample_id: {'PZM': [...], 'PM': [...], 'LM': [...], 'CVM': [...]}}."""
        groups: Dict[str, Dict[str, List[Any]]] = {}

        def _put(sid: str, kind: str, item: Any) -> None:
            key = sid or "default"
            bucket = groups.setdefault(key, {"PZM": [], "PM": [], "LM": [], "CVM": []})
            bucket[kind].append(item)

        for ds in self.pzm.values():
            _put(ds.sample_id, "PZM", ds)
        for ds in self.pm.values():
            _put(ds.sample_id, "PM", ds)
        for ds in self.lm.values():
            _put(ds.sample_id, "LM", ds)
        for ds in self.cvm.values():
            _put(ds.sample_id, "CVM", ds)
        return groups

    # ------------------------------------------------------------------
    # Persistence (atomic writes, backward compatible with records.json)
    # ------------------------------------------------------------------
    def load_all(self) -> None:
        if self.data_dir is None:
            return
        self.data_dir.mkdir(parents=True, exist_ok=True)
        settings_path = self.data_dir / "settings.json"
        if settings_path.exists():
            try:
                loaded = json.loads(settings_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    self.settings.update(loaded)
            except Exception:
                pass
        records_path = self.data_dir / "open_records.json"
        if not self.cache_records:
            self.settings['active_uid'] = ''
        if self.cache_records and records_path.exists():
            try:
                raw_list = json.loads(records_path.read_text(encoding="utf-8"))
                if isinstance(raw_list, list):
                    for item in raw_list:
                        if not isinstance(item, dict):
                            continue
                        ds = _legacy_record_to_pzm(item)
                        if ds is not None and ds.uid:
                            self.pzm[ds.uid] = ds
                            if ds.uid not in self.recipes:
                                self.recipes[ds.uid] = ProcessingRecipe(uid=ds.uid)
            except Exception:
                pass
        recipes_path = self.data_dir / "recipes.json"
        if recipes_path.exists():
            try:
                payload = json.loads(recipes_path.read_text(encoding="utf-8"))
                if isinstance(payload, dict):
                    self.tags=payload.get("state_tags",{})
                    self.history=payload.get("history",[])
                    for uid, rdict in payload.get("recipes", {}).items():
                        if isinstance(rdict, dict):
                            self.recipes[str(uid)] = ProcessingRecipe.from_dict(rdict)
                    if "param_registry" in payload:
                        self.param_registry.load_dict(payload["param_registry"])
            except Exception:
                pass

    def save_settings(self) -> None:
        if self.data_dir is None:
            return
        self.data_dir.mkdir(parents=True, exist_ok=True)
        atomic_write_text(
            self.data_dir / "settings.json",
            json.dumps(self.settings, ensure_ascii=False, indent=2),
        )

    def save_records(self) -> None:
        if self.data_dir is None or not self.cache_records:
            return
        self.data_dir.mkdir(parents=True, exist_ok=True)
        payload = [_pzm_to_legacy_record(ds) for ds in self.pzm.values()]
        atomic_write_text(
            self.data_dir / "open_records.json",
            json.dumps(payload, ensure_ascii=False),
        )

    def save_recipes(self) -> None:
        if self.data_dir is None:
            return
        self.data_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "recipes": {uid: rec.to_dict() for uid, rec in self.recipes.items()},
            "param_registry": self.param_registry.to_dict(),
            "state_tags": self.tags, "history":self.history,
        }
        atomic_write_text(
            self.data_dir / "recipes.json",
            json.dumps(payload, ensure_ascii=False, indent=2),
        )

    def save_all(self) -> None:
        self.save_settings()
        self.save_records()
        self.save_recipes()
