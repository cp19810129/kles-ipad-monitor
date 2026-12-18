"""Offline/live-ready synchronization pipeline for KLES iPad Monitor backend."""

import hashlib
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from server.config import GROUP_MAP, LiveConfig
from server.contract import (
    ALLOWED_ADMIN_ROLES,
    ContractViolationError,
    build_live_snapshot,
    normalize_inventory_pair,
)
from server.jamf_adapter import JamfDataSource, SiteScopeViolationError

sys.dont_write_bytecode = True

# Tolerates case and whitespace variations (e.g. "kles-001", "KLES 001", "Cart1-001").
STUDENT_NUMBER_EXTRACT_RE = re.compile(r"(?<!\d)(\d{3})(?!\d)")


@dataclass
class PipelineReport:
    """Non-sensitive execution summary for diagnostics and testing."""

    total_raw_records: int = 0
    excluded_retired_count: int = 0
    deduplicated_count: int = 0
    rejected_count: int = 0
    output_device_count: int = 0
    rejected_reasons: List[str] = field(default_factory=list)


def derive_public_device_id(group_id: str, raw_source_id: str) -> str:
    """Derive a stable, non-hardware public deviceId from internal source ID.

    Avoids exposing raw Jamf IDs, serial numbers, or UDIDs to the frontend.
    """
    digest = hashlib.sha256(f"{group_id}:{raw_source_id}".encode("utf-8")).hexdigest()[:12].upper()
    return f"KLES-{group_id.upper()}-{digest}"


def extract_student_number(display_name: str, min_num: int, max_num: int) -> Optional[str]:
    """Extract 3-digit student number from displayName, tolerating case/space differences."""
    normalized = " ".join(display_name.strip().split())
    matches = STUDENT_NUMBER_EXTRACT_RE.findall(normalized)
    for token in matches:
        num_val = int(token)
        if min_num <= num_val <= max_num:
            return token
    return None


def normalize_admin_role(raw_role: Any, display_name: str) -> str:
    """Resolve adminRole to one of principal, director, staff."""
    if isinstance(raw_role, str):
        candidate = raw_role.strip().lower()
        if candidate in ALLOWED_ADMIN_ROLES:
            return candidate
    lowered = display_name.lower()
    if "校長" in display_name or "principal" in lowered:
        return "principal"
    if "主任" in display_name or "director" in lowered:
        return "director"
    return "staff"


def extract_field(record: Dict[str, Any], key_path: str) -> Any:
    """Extract a field supporting both flat keys and dotted nested paths (e.g. 'hardware.batteryLevel')."""
    if key_path in record:
        return record[key_path]
    curr: Any = record
    for part in key_path.split("."):
        if not isinstance(curr, dict) or part not in curr:
            return None
        curr = curr[part]
    return curr


def run_sync_pipeline(
    data_source: JamfDataSource,
    config: LiveConfig,
    reference_dt: Optional[datetime] = None,
) -> tuple[Dict[str, Any], PipelineReport]:
    """Fetch, filter, deduplicate, normalize, and validate 1.0.0-live snapshot."""
    ref_dt = reference_dt or datetime.now(timezone.utc)
    if ref_dt.tzinfo is None:
        raise ValueError("reference_dt must be timezone-aware")

    fm = config.field_mapping
    report = PipelineReport()
    seen_source_ids: set[str] = set()
    normalized_devices: List[Dict[str, Any]] = []

    for group_id, group_meta in GROUP_MAP.items():
        jamf_group_ref = config.group_mapping.get(group_id)
        if not jamf_group_ref:
            continue

        raw_records = data_source.fetch_group_devices(jamf_group_ref)
        for raw in raw_records:
            report.total_raw_records += 1
            if not isinstance(raw, dict):
                report.rejected_count += 1
                report.rejected_reasons.append(f"{group_id}: non-dict record")
                continue

            # Site-scope stop-loss check when enabled and expected_site_name is set.
            if config.require_site_scope and config.expected_site_name:
                rec_site = extract_field(raw, fm.site_name_key)
                if rec_site != config.expected_site_name:
                    raise SiteScopeViolationError(
                        f"Site mismatch for group {group_id}: expected {config.expected_site_name!r}, got {rec_site!r}"
                    )

            raw_source_id = extract_field(raw, fm.source_id_key)
            if isinstance(raw_source_id, int) and not isinstance(raw_source_id, bool):
                raw_source_id = str(raw_source_id)
            if not isinstance(raw_source_id, str) or not raw_source_id.strip():
                report.rejected_count += 1
                report.rejected_reasons.append(f"{group_id}: missing {fm.source_id_key}")
                continue
            source_id = raw_source_id.strip()

            # 1. Retired exclusion by immutable internal ID ONLY (never by displayName).
            if source_id in config.retired_exclusion_ids:
                report.excluded_retired_count += 1
                continue

            # 2. Deduplication by immutable internal source ID (never by displayName).
            if source_id in seen_source_ids:
                report.deduplicated_count += 1
                continue
            seen_source_ids.add(source_id)

            raw_display = extract_field(raw, fm.display_name_key)
            display_name = " ".join(str(raw_display).strip().split()) if raw_display is not None else ""
            if not display_name:
                display_name = f"未命名設備 ({group_meta['label']})"

            try:
                battery, last_inv = normalize_inventory_pair(
                    extract_field(raw, fm.battery_level_key),
                    extract_field(raw, fm.last_inventory_key),
                    ref_dt,
                )
            except ContractViolationError as exc:
                report.rejected_count += 1
                report.rejected_reasons.append(f"{group_id}/{source_id}: {exc}")
                continue

            if group_meta["kind"] == "cart":
                student_number = extract_student_number(
                    display_name,
                    group_meta["minNum"],
                    group_meta["maxNum"],
                )
                admin_role = None
            else:
                student_number = None
                admin_role = normalize_admin_role(extract_field(raw, fm.admin_role_key), display_name)

            normalized_devices.append(
                {
                    "deviceId": derive_public_device_id(group_id, source_id),
                    "groupId": group_id,
                    "displayName": display_name,
                    "studentNumber": student_number,
                    "adminRole": admin_role,
                    "batteryLevel": battery,
                    "lastInventoryAt": last_inv,
                }
            )

    snapshot = build_live_snapshot(normalized_devices, ref_dt)
    report.output_device_count = len(normalized_devices)
    return snapshot, report
