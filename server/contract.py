"""Live data contract (schemaVersion 1.0.0-live) and strict isolation validators."""

import re
import sys
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from server.config import GROUPS_SPEC, GROUP_MAP

sys.dont_write_bytecode = True

LIVE_SCHEMA_VERSION = "1.0.0-live"
IS_MOCK = False

REQUIRED_RECORD_KEYS = (
    "deviceId",
    "groupId",
    "displayName",
    "studentNumber",
    "adminRole",
    "batteryLevel",
    "lastInventoryAt",
)

FORBIDDEN_PUBLIC_KEYS = (
    "chargingStatus",
    "serialNumber",
    "udid",
    "macAddress",
    "ipAddress",
    "jamfId",
)

ALLOWED_ADMIN_ROLES = frozenset(("principal", "director", "staff"))
ISO_UTC_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
THREE_DIGIT_PATTERN = re.compile(r"^\d{3}$")
FRACTIONAL_ISO_PATTERN = re.compile(r"^(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2})\.(\d+)(Z|[+-]\d{2}:?\d{2})$")


class ContractViolationError(ValueError):
    """Raised when normalized live output violates the 1.0.0-live contract."""


def format_iso_utc(dt: datetime) -> str:
    """Format a timezone-aware datetime as YYYY-MM-DDTHH:MM:SSZ."""
    utc_dt = dt.astimezone(timezone.utc)
    return utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso_timestamp(value: Any) -> Optional[datetime]:
    """Parse an ISO 8601 string (UTC 'Z' or offset, variable fractional seconds) into UTC datetime."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    frac_match = FRACTIONAL_ISO_PATTERN.match(text)
    if frac_match:
        base_dt, frac_digits, tz_part = frac_match.groups()
        # Normalize fractional seconds to 6 digits (microseconds) for cross-version compatibility.
        micros = (frac_digits + "000000")[:6]
        text = f"{base_dt}.{micros}{tz_part}"
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def normalize_battery_level(raw_value: Any) -> Optional[int]:
    """Normalize battery level to int 0..100 or None (distinguishing 0 from None)."""
    if raw_value is None:
        return None
    if isinstance(raw_value, bool):
        raise ContractViolationError("batteryLevel cannot be a boolean")
    if isinstance(raw_value, int):
        val = raw_value
    elif isinstance(raw_value, float) and raw_value.is_integer():
        val = int(raw_value)
    else:
        raise ContractViolationError(f"invalid batteryLevel type: {type(raw_value).__name__}")
    if val < 0 or val > 100:
        raise ContractViolationError(f"batteryLevel out of range 0..100: {val}")
    return val


def normalize_inventory_pair(
    raw_battery: Any,
    raw_timestamp: Any,
    reference_dt: datetime,
) -> Tuple[Optional[int], Optional[str]]:
    """Normalize (batteryLevel, lastInventoryAt) pair under 1.0.0-live rules.

    - If lastInventoryAt is None, batteryLevel is forced to None.
    - Future timestamps (> reference_dt) raise ContractViolationError.
    - batteryLevel 0 is preserved distinctly from None.
    """
    if raw_timestamp is None:
        return None, None

    parsed_dt = parse_iso_timestamp(raw_timestamp)
    if parsed_dt is None:
        raise ContractViolationError(f"invalid lastInventoryAt timestamp: {raw_timestamp!r}")
    if parsed_dt > reference_dt:
        raise ContractViolationError(
            f"lastInventoryAt {format_iso_utc(parsed_dt)} exceeds referenceTime {format_iso_utc(reference_dt)}"
        )

    battery = normalize_battery_level(raw_battery)
    return battery, format_iso_utc(parsed_dt)


def build_public_groups() -> List[Dict[str, Any]]:
    """Return the fixed 8-group metadata list for the public snapshot."""
    return [
        {
            "groupId": gid,
            "label": label,
            "color": color,
            "expectedCount": count,
            "kind": kind,
        }
        for gid, label, color, count, kind, _, _ in GROUPS_SPEC
    ]


def validate_live_record(record: Dict[str, Any], reference_dt: datetime) -> None:
    """Validate a single sanitized public device record."""
    if not isinstance(record, dict):
        raise ContractViolationError("device record must be a dict")

    for key in REQUIRED_RECORD_KEYS:
        if key not in record:
            raise ContractViolationError(f"missing required key: {key}")

    for key in FORBIDDEN_PUBLIC_KEYS:
        if key in record:
            raise ContractViolationError(f"forbidden public key present: {key}")

    device_id = record["deviceId"]
    if not isinstance(device_id, str) or not device_id.strip():
        raise ContractViolationError("deviceId must be a non-empty string")
    if device_id.startswith("MOCK-"):
        raise ContractViolationError("1.0.0-live record must not use MOCK- deviceId prefix")

    group_id = record["groupId"]
    if group_id not in GROUP_MAP:
        raise ContractViolationError(f"unknown groupId: {group_id!r}")

    group_meta = GROUP_MAP[group_id]
    student_num = record["studentNumber"]
    admin_role = record["adminRole"]

    if group_meta["kind"] == "cart":
        if admin_role is not None:
            raise ContractViolationError("cart device must have adminRole=None")
        if student_num is not None:
            if not isinstance(student_num, str) or not THREE_DIGIT_PATTERN.match(student_num):
                raise ContractViolationError(f"invalid studentNumber: {student_num!r}")
    else:
        if student_num is not None:
            raise ContractViolationError("admin device must have studentNumber=None")
        if admin_role not in ALLOWED_ADMIN_ROLES:
            raise ContractViolationError(f"invalid adminRole: {admin_role!r}")

    battery = record["batteryLevel"]
    last_inv = record["lastInventoryAt"]

    if battery is not None:
        if isinstance(battery, bool) or not isinstance(battery, int) or not (0 <= battery <= 100):
            raise ContractViolationError(f"invalid batteryLevel: {battery!r}")

    if last_inv is None:
        if battery is not None:
            raise ContractViolationError("batteryLevel must be None when lastInventoryAt is None")
    else:
        if not isinstance(last_inv, str) or not ISO_UTC_PATTERN.match(last_inv):
            raise ContractViolationError(f"invalid lastInventoryAt format: {last_inv!r}")
        inv_dt = parse_iso_timestamp(last_inv)
        if inv_dt is None or inv_dt > reference_dt:
            raise ContractViolationError("lastInventoryAt invalid or exceeds referenceTime")


def build_live_snapshot(
    devices: List[Dict[str, Any]],
    reference_dt: datetime,
) -> Dict[str, Any]:
    """Assemble and validate a complete 1.0.0-live JSON snapshot."""
    if reference_dt.tzinfo is None:
        raise ContractViolationError("reference_dt must be timezone-aware")

    seen_ids = set()
    for rec in devices:
        validate_live_record(rec, reference_dt)
        did = rec["deviceId"]
        if did in seen_ids:
            raise ContractViolationError(f"duplicate deviceId in snapshot: {did}")
        seen_ids.add(did)

    snapshot = {
        "schemaVersion": LIVE_SCHEMA_VERSION,
        "isMock": IS_MOCK,
        "referenceTime": format_iso_utc(reference_dt),
        "groups": build_public_groups(),
        "devices": devices,
    }
    return snapshot
