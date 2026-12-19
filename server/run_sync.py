#!/usr/bin/env python3
"""Controlled CLI entrypoint to sync Jamf Pro read-only inventory to 1.0.0-live JSON.

Reads configuration and credentials strictly from environment variables (or an
offline fixture file for testing). Never logs URLs, tokens, credentials, serial
numbers, or device/user names.
"""

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Optional

sys.dont_write_bytecode = True

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from server.config import (
    GROUP_VIEW_TOKENS,
    JAMF_V2_FIELD_MAPPING,
    FieldMapping,
    LiveConfig,
)
from server.contract import (
    FORBIDDEN_PUBLIC_KEYS,
    IS_MOCK,
    LIVE_SCHEMA_VERSION,
    parse_iso_timestamp,
)
from server.jamf_adapter import JamfProClient, OfflineFixtureAdapter
from server.pipeline import run_sync_pipeline


def parse_exclude_ids(raw_value: Optional[str]) -> frozenset[str]:
    """Parse comma-separated excluded internal device IDs."""
    if not raw_value:
        return frozenset()
    return frozenset(part.strip() for part in raw_value.split(",") if part.strip())


def parse_group_map_json(raw_json: Optional[str]) -> Dict[str, str]:
    """Parse optional JAMF_GROUP_MAP_JSON env var into groupId -> jamfGroupRef."""
    if not raw_json or not raw_json.strip():
        return {}
    parsed = json.loads(raw_json)
    if not isinstance(parsed, dict):
        raise ValueError("JAMF_GROUP_MAP_JSON must be a JSON object")
    return {str(k).strip(): str(v).strip() for k, v in parsed.items() if str(v).strip()}


def resolve_groups_from_client(client: JamfProClient) -> Dict[str, str]:
    """Auto-resolve cart-1..cart-7 and admin Jamf group IDs without logging raw names."""
    groups = client.fetch_mobile_device_groups()
    resolved: Dict[str, str] = {}
    for grp in groups:
        gid = grp.get("id")
        name = str(grp.get("name") or "")
        if gid is None:
            continue
        if "行政" in name:
            resolved["admin"] = str(gid)
            continue
        match = re.search(r"平板車\s*([1-7])", name)
        if match:
            resolved[f"cart-{match.group(1)}"] = str(gid)
    return resolved


def validate_output_snapshot_file(path: Path) -> None:
    """Verify the written JSON file strictly obeys 1.0.0-live isolation rules."""
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    if data.get("schemaVersion") != LIVE_SCHEMA_VERSION:
        raise ValueError(f"Unexpected schemaVersion in output: {data.get('schemaVersion')!r}")
    if data.get("isMock") is not IS_MOCK:
        raise ValueError(f"Unexpected isMock in output: {data.get('isMock')!r}")
    for dev in data.get("devices", []):
        for key in FORBIDDEN_PUBLIC_KEYS:
            if key in dev:
                raise ValueError(f"Forbidden key {key!r} found in output snapshot")


def run_cli(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="KLES iPad Monitor live sync CLI")
    parser.add_argument(
        "--out",
        default="public/data/live-snapshot.json",
        help="Output path for de-identified 1.0.0-live JSON snapshot",
    )
    parser.add_argument(
        "--js-out",
        default="public/assets/js/live-snapshot.js",
        help="Optional output path for globalThis.KLES_LIVE_DEVICES_DATA JS wrapper (pass empty to skip)",
    )
    parser.add_argument(
        "--views-dir",
        default="public/data/views",
        help="Optional output directory for per-group 1.0.0-live JSON files (pass empty to skip)",
    )
    parser.add_argument(
        "--dry-run-fixture",
        default=None,
        help="Optional offline JSON fixture path (skips Jamf HTTP calls)",
    )
    parser.add_argument(
        "--reference-time",
        default=None,
        help="Optional ISO 8601 UTC reference time (defaults to current UTC time)",
    )
    args = parser.parse_args(argv)

    ref_dt = datetime.now(timezone.utc)
    if args.reference_time:
        parsed_ref = parse_iso_timestamp(args.reference_time)
        if parsed_ref is None:
            raise ValueError(f"Invalid --reference-time: {args.reference_time!r}")
        ref_dt = parsed_ref

    exclude_ids = parse_exclude_ids(os.environ.get("JAMF_EXCLUDE_IDS"))
    group_mapping = parse_group_map_json(os.environ.get("JAMF_GROUP_MAP_JSON"))
    site_name = (os.environ.get("JAMF_SITE_NAME") or "").strip() or None

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if args.dry_run_fixture:
        fixture_path = Path(args.dry_run_fixture)
        adapter = OfflineFixtureAdapter.from_json_file(fixture_path)
        if not group_mapping:
            group_mapping = {
                "cart-1": "SIM-GROUP-CART-1",
                "cart-3": "SIM-GROUP-CART-3",
                "admin": "SIM-GROUP-ADMIN",
            }
        cfg = LiveConfig(
            expected_site_name=site_name,
            group_mapping=group_mapping,
            retired_exclusion_ids=exclude_ids,
            field_mapping=FieldMapping(),
            require_site_scope=bool(site_name),
        )
        snapshot, report = run_sync_pipeline(adapter, cfg, reference_dt=ref_dt)
        auth_mode = "offline-fixture"
    else:
        jamf_url = (os.environ.get("JAMF_URL") or "").strip()
        client_id = (os.environ.get("JAMF_CLIENT_ID") or "").strip() or None
        client_secret = (os.environ.get("JAMF_CLIENT_SECRET") or "").strip() or None
        username = (os.environ.get("JAMF_USER") or "").strip() or None
        password = (os.environ.get("JAMF_PASSWORD") or "").strip() or None

        base_cfg = LiveConfig(
            jamf_base_url=jamf_url,
            expected_site_name=site_name,
            group_mapping=group_mapping,
            retired_exclusion_ids=exclude_ids,
            field_mapping=JAMF_V2_FIELD_MAPPING,
            require_site_scope=True,
        )

        with JamfProClient(
            base_cfg,
            client_id=client_id,
            client_secret=client_secret,
            username=username,
            password=password,
        ) as client:
            auth_mode = client._auth_mode or "unknown"
            # Fetch all mobile devices once (runs verify_site_scope stop-loss check).
            client.fetch_all_mobile_devices(page_size=200)
            if not group_mapping:
                group_mapping = resolve_groups_from_client(client)
            run_cfg = LiveConfig(
                jamf_base_url=jamf_url,
                expected_site_name=site_name,
                group_mapping=group_mapping,
                retired_exclusion_ids=exclude_ids,
                field_mapping=JAMF_V2_FIELD_MAPPING,
                require_site_scope=True,
            )
            snapshot, report = run_sync_pipeline(client, run_cfg, reference_dt=ref_dt)

    with out_path.open("w", encoding="utf-8") as fh:
        json.dump(snapshot, fh, ensure_ascii=False, separators=(",", ":"))

    validate_output_snapshot_file(out_path)

    if args.js_out:
        js_path = Path(args.js_out)
        js_path.parent.mkdir(parents=True, exist_ok=True)
        payload_js = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"))
        with js_path.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(f"globalThis.KLES_LIVE_DEVICES_DATA = {payload_js};\n")

    written_view_files = 0
    if args.views_dir:
        views_dir = Path(args.views_dir)
        views_dir.mkdir(parents=True, exist_ok=True)
        for group in snapshot["groups"]:
            gid = group["groupId"]
            token = GROUP_VIEW_TOKENS.get(gid)
            if not token:
                raise ValueError(f"Missing view token for groupId: {gid!r}")
            view_snapshot = {
                "schemaVersion": snapshot["schemaVersion"],
                "isMock": snapshot["isMock"],
                "referenceTime": snapshot["referenceTime"],
                "groups": [group],
                "devices": [d for d in snapshot["devices"] if d.get("groupId") == gid],
            }
            view_path = views_dir / f"{token}.json"
            with view_path.open("w", encoding="utf-8", newline="\n") as fh:
                json.dump(view_snapshot, fh, ensure_ascii=False, separators=(",", ":"))
            validate_output_snapshot_file(view_path)
            written_view_files += 1

    # Strictly de-identified summary log (zero URLs, tokens, IDs, or device names).
    summary = {
        "schemaVersion": snapshot["schemaVersion"],
        "isMock": snapshot["isMock"],
        "authMode": auth_mode,
        "mappedGroups": len(group_mapping),
        "rawRecords": report.total_raw_records,
        "excludedRetired": report.excluded_retired_count,
        "deduplicated": report.deduplicated_count,
        "rejected": report.rejected_count,
        "outputDevices": report.output_device_count,
        "viewFiles": written_view_files,
    }
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(run_cli())
