import re
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..config import dataset_config, project_config
from ..data.audit import audit_all


_UNKNOWN = {"", "unknown", "not_available", "not available", "not specified", "not_specified", "none", "false", "n/a", "na", "null", "assumed", "local"}


def _known(value: Any) -> bool:
    return isinstance(value, str) and value.strip().lower() not in _UNKNOWN


def _timezone_known(value: Any) -> bool:
    if not _known(value):
        return False
    text = str(value).strip()
    offset = re.fullmatch(r"(?:UTC|GMT)?([+-])(\d{2}):(\d{2})", text, re.IGNORECASE)
    if offset:
        hour, minute = int(offset.group(2)), int(offset.group(3))
        return hour <= 14 and minute <= 59 and (hour < 14 or minute == 0)
    try:
        ZoneInfo(text)
        return True
    except (ValueError, ZoneInfoNotFoundError):
        return False


def _positive_horizon(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _sensor_verified(item: dict[str, Any]) -> bool:
    value = item.get("sensor_timestamp_semantics")
    if not _known(value):
        return False
    text = value.strip().lower()
    if any(token in text for token in ("unknown", "not_available", "not available", "not specified", "assumed")):
        return False
    return item.get("sensor_timestamp_semantics_verified") is True or text.startswith("verified_")


def _label_protocol(item: dict[str, Any]) -> bool:
    return item.get("label_release_time_available") is True or item.get("label_release_policy_approved") is True


def _conversion(item: dict[str, Any], flag: str, fields: tuple[str, ...]) -> bool:
    if item.get(flag) is not True:
        return False
    for key in fields:
        value = item.get(key)
        if isinstance(value, dict):
            if key == "unit_conversion":
                factor = value.get("factor")
                if (isinstance(factor, (int, float)) and not isinstance(factor, bool) and factor == factor and factor not in (float("inf"), float("-inf"))) or _known(value.get("formula")) or _known(value.get("protocol")):
                    return True
            elif value:
                return True
        elif isinstance(value, (list, tuple)):
            if value:
                return True
        elif _known(value):
            return True
    return False


def _feature_mapping(mapping: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if mapping is None:
        return [], []
    if isinstance(mapping, dict):
        mapping = [{**value, "source_feature": key} if isinstance(value, dict) else {"source_feature": key, "target_feature": value} for key, value in mapping.items()]
    if not isinstance(mapping, list):
        return [], [{"entry": mapping, "reasons": ["mapping_must_be_a_list_or_dictionary"]}]
    valid, invalid = [], []
    source_seen, target_seen = set(), set()
    for entry in mapping:
        if not isinstance(entry, dict):
            invalid.append({"entry": entry, "reasons": ["mapping_entry_must_describe_semantics_units_and_locations"]})
            continue
        reasons = []
        source, target = entry.get("source_feature"), entry.get("target_feature")
        if not _known(source) or not _known(target): reasons.append("missing_source_or_target_feature")
        semantic = entry.get("semantic_id")
        source_semantic, target_semantic = entry.get("source_semantic_id"), entry.get("target_semantic_id")
        if not (_known(semantic) or (_known(source_semantic) and _known(target_semantic) and source_semantic == target_semantic)):
            reasons.append("missing_or_mismatched_semantic_mapping")
        source_unit, target_unit = entry.get("source_unit"), entry.get("target_unit")
        if not _known(source_unit) or not _known(target_unit): reasons.append("missing_source_or_target_unit")
        elif source_unit != target_unit and not _conversion(entry, "unit_conversion_verified", ("unit_conversion", "unit_conversion_protocol", "unit_conversion_evidence")):
            reasons.append("unit_conversion_not_verified")
        source_location = entry.get("source_location", entry.get("source_sensor_location"))
        target_location = entry.get("target_location", entry.get("target_sensor_location"))
        if not _known(source_location) or not _known(target_location): reasons.append("missing_measurement_locations")
        elif not (_known(entry.get("location_semantic_id")) or entry.get("locations_verified") is True): reasons.append("measurement_location_equivalence_not_verified")
        if _known(source) and _known(target):
            if source in source_seen or target in target_seen: reasons.append("duplicate_source_or_target_feature")
            source_seen.add(source); target_seen.add(target)
        (invalid if reasons else valid).append({"entry": entry, "reasons": reasons} if reasons else entry)
    return valid, invalid


def external_gate(source: dict[str, Any], target: dict[str, Any], audit: dict[str, Any] | None = None, minimum_rows: int = 1000, minimum_shared_features: int = 3) -> dict[str, Any]:
    """Fail closed on semantic/time uncertainty. This function never authorizes data merging."""
    audit = audit or {}
    target_audit = audit.get(target.get("dataset_id", ""), {})
    source_audit = audit.get(source.get("dataset_id", ""), {})
    checks: list[dict[str, Any]] = []

    def add(key, passed, required, detail, evidence=None):
        checks.append({"check": key, "status": "pass" if passed else ("blocked" if required else "warning"), "required": required, "detail": detail, "evidence": evidence})

    distinct = bool(_known(source.get("asset_id")) and _known(target.get("asset_id")) and source["asset_id"] != target["asset_id"])
    add("distinct_assets", distinct, True, "Source and target must identify distinct assets; time blocks of one asset are not cross-device evidence.", {"source_asset": source.get("asset_id"), "target_asset": target.get("asset_id"), "target_identity_scope": target.get("asset_identity_scope")})
    source_process = source.get("process"); target_process = target.get("process")
    cross_process = bool(_known(source_process) and _known(target_process) and source_process != target_process)
    add("process_identity", bool(_known(source_process) and _known(target_process)), True, "Process identity is required to distinguish cross-device from cross-process claims.", {"source_process": source_process, "target_process": target_process, "cross_process": cross_process})
    source_semantic, target_semantic = source.get("target_semantic_id"), target.get("target_semantic_id")
    semantic_evidence = target.get("target_semantic_evidence", [])
    semantic = bool(_known(source_semantic) and _known(target_semantic) and source_semantic == target_semantic and target.get("target_mapping_verified") is True and (bool(semantic_evidence) if isinstance(semantic_evidence, (list, tuple, dict)) else _known(semantic_evidence)))
    add("target_semantics", semantic, True, "A verified target semantic mapping with explicit evidence is required; similar column names or unverified matching IDs alone are insufficient.", {"source_target": source.get("target_column"), "target_target": target.get("target_column"), "source_semantic_id": source_semantic, "target_semantic_id": target_semantic, "mapping_verified": target.get("target_mapping_verified", False), "scope": target.get("target_mapping_scope"), "evidence": semantic_evidence})
    source_unit = source.get("target_unit"); target_unit = target.get("target_unit")
    units = _known(source_unit) and _known(target_unit) and (source_unit == target_unit or _conversion(target, "unit_conversion_verified", ("unit_conversion", "unit_conversion_protocol", "unit_conversion_evidence")))
    add("target_units", units, True, "Both target units must be known and equal or explicitly converted and verified.", {"source_unit": source_unit, "target_unit": target_unit, "conversion_verified": target.get("unit_conversion_verified", False), "target_unit_evidence": target.get("target_unit_evidence", [])})
    mapping = target.get("verified_feature_mapping", [])
    valid, invalid = _feature_mapping(mapping)
    mapping_ok = target.get("feature_mapping_verified") is True and len(valid) >= minimum_shared_features
    add("feature_mapping", mapping_ok, True, "At least the configured number of shared features must have verified semantics, units and measurement locations; names alone do not qualify.", {"declared": len(mapping) if isinstance(mapping, (list, dict)) else 0, "verified_features": len(valid), "minimum": minimum_shared_features, "mapping_verified": target.get("feature_mapping_verified", False), "invalid_entries": invalid})
    source_sensor, target_sensor = _sensor_verified(source), _sensor_verified(target)
    add("sensor_timestamp_semantics", source_sensor and target_sensor, True, "Sensor timestamp meaning and availability must be verified for both assets; timestamp-as-availability or assumptions are not sufficient for external validation.", {"source": source.get("sensor_timestamp_semantics"), "source_verified": source_sensor, "target": target.get("sensor_timestamp_semantics"), "target_verified": target_sensor})
    source_release, target_release = _label_protocol(source), _label_protocol(target)
    add("label_release_protocol", source_release and target_release, True, "Both assets need actual lab release time or an explicitly approved causal availability protocol; an unapproved delay assumption is insufficient.", {"source": {"available": source.get("label_release_time_available", False), "approved_protocol": source.get("label_release_policy_approved", False)}, "target": {"available": target.get("label_release_time_available", False), "approved_protocol": target.get("label_release_policy_approved", False)}})
    source_tz, target_tz = source.get("timezone"), target.get("timezone")
    add("timezone", _timezone_known(source_tz) and _timezone_known(target_tz), True, "Both timezones must be known (IANA/UTC or explicit offset) to align source/target and prevent future information leakage.", {"source": source_tz, "target": target_tz, "source_known": _timezone_known(source_tz), "target_known": _timezone_known(target_tz)})
    source_horizon, target_horizon = source.get("forecast_horizon_minutes"), target.get("forecast_horizon_minutes")
    horizon = _positive_horizon(source_horizon) and _positive_horizon(target_horizon) and (source_horizon == target_horizon or _conversion(target, "horizon_conversion_verified", ("horizon_conversion_protocol", "horizon_conversion_evidence")))
    add("horizon_alignment", horizon, True, "Source and target forecast horizons must be positive and aligned, or an explicit conversion protocol supplied.", {"source": source_horizon, "target": target_horizon, "conversion_verified": target.get("horizon_conversion_verified", False)})
    rows = target_audit.get("workbook", {}).get("rows") or target_audit.get("rows") or target.get("rows") or 0
    add("minimum_rows", int(rows) >= minimum_rows, True, "External target data must meet the minimum row threshold before temporal splitting.", {"rows": int(rows), "minimum": minimum_rows})
    target_checks = target_audit.get("checks", {})
    chronology = bool(target_checks.get("time_unique", target.get("time_unique", False)) and target_checks.get("time_chronological", target.get("time_chronological", False)))
    add("chronology", chronology, True, "Unique and chronological timestamps are required for causal splitting.", target_checks)
    files = target_audit.get("files", {})
    source_files = source_audit.get("files", {})
    source_integrity = not source_audit or (bool(source_files) and all(item.get("matches_expected") is True for item in source_files.values()))
    integrity = bool(files) and all(item.get("matches_expected") is True for item in files.values()) and source_integrity
    add("file_integrity", integrity, True, "Raw target files must match recorded hashes; supplied source audit hashes must also match.", {"target": {key: item.get("matches_expected") for key, item in files.items()}, "source": {key: item.get("matches_expected") for key, item in source_files.items()}})
    license_value = target.get("license")
    license_ok = _known(license_value) and target.get("research_use_allowed") is True
    add("license", license_ok, True, "A known target license and explicit permission for research use are required; commercial use is not implied.", {"license": license_value, "research_use_allowed": target.get("research_use_allowed", False)})
    former = target_audit.get("former_si", {})
    former_known = bool(former.get("construction_known", False) is True and former.get("availability_known", False) is True)
    add("former_si_if_used", former_known, target.get("use_former_si", False) is True, "If a previous-label feature is selected, its construction and causal availability must be verified.", former)
    blockers = [item["check"] for item in checks if item["required"] and item["status"] != "pass"]
    warnings = [item["check"] for item in checks if not item["required"] and item["status"] != "pass"]
    return {"source_dataset": source.get("dataset_id"), "target_dataset": target.get("dataset_id"), "cross_device": distinct, "cross_process": cross_process, "status": "ready_for_external_protocol" if not blockers else "blocked", "execution_authorized": not blockers, "cross_device_run": False, "cross_process_run": False, "checks": checks, "blockers": blockers, "warnings": warnings, "note": "Readiness only; a ready gate is not itself an external experiment. No merge or training is performed by this gate."}


def current_external_readiness(data_root: Path, minimum_rows: int = 1000, minimum_shared_features: int = 3) -> dict[str, Any]:
    datasets = dataset_config()
    source = {"dataset_id": "mendeley_blast_furnace", "process": "blast_furnace", "forecast_horizon_minutes": project_config()["forecast"]["horizon_minutes"], **datasets["mendeley_blast_furnace"]}
    target = {"dataset_id": "zju_ironmaking", "process": "blast_furnace", **datasets["zju_ironmaking"]}
    try:
        audits = audit_all(data_root)
    except (FileNotFoundError, OSError, ValueError) as exc:
        return {"source_dataset": source["dataset_id"], "target_dataset": target["dataset_id"], "status": "unavailable", "execution_authorized": False, "cross_device_run": False, "cross_process_run": False, "blockers": ["data_unavailable" if isinstance(exc, (FileNotFoundError, OSError)) else "audit_failed"], "warnings": [], "checks": [], "reason": f"{type(exc).__name__}: {exc}"}
    result = external_gate(source, target, {"mendeley_blast_furnace": audits["mendeley"], "zju_ironmaking": audits["zju"]}, minimum_rows, minimum_shared_features)
    result["audit_summary"] = {"source_rows": audits["mendeley"]["labels"]["rows"], "target_rows": audits["zju"]["workbook"]["rows"], "former_si_exact_previous_target": audits["zju"]["former_si"]["exact_previous_target_count"], "former_si_exact_current_target": audits["zju"]["former_si"]["exact_current_target_count"]}
    return result
