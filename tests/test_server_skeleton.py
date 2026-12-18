#!/usr/bin/env python3
"""Offline unit tests for server/ controlled backend skeleton.

Uses Python standard library only. Performs zero network requests.
"""

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from server.config import LiveConfig
from server.contract import (
    FORBIDDEN_PUBLIC_KEYS,
    LIVE_SCHEMA_VERSION,
    ContractViolationError,
    build_live_snapshot,
    normalize_battery_level,
    normalize_inventory_pair,
)
from server.jamf_adapter import (
    BackendConfigError,
    JamfProClientStub,
    OfflineFixtureAdapter,
    SiteScopeViolationError,
)
from server.pipeline import extract_student_number, run_sync_pipeline


REF_DT = datetime(2026, 12, 4, 2, 0, 0, tzinfo=timezone.utc)
FIXTURE_PATH = REPO_ROOT / "tests" / "fixtures" / "jamf-offline-sample.json"


class ServerSkeletonTests(unittest.TestCase):
    def setUp(self) -> None:
        self.config = LiveConfig(
            expected_site_name="KLES-Site",
            group_mapping={
                "cart-1": "SIM-GROUP-CART-1",
                "cart-3": "SIM-GROUP-CART-3",
                "admin": "SIM-GROUP-ADMIN",
            },
            retired_exclusion_ids=frozenset(("SIM-SRC-CART3-RETIRED",)),
            require_site_scope=True,
        )

    def test_pipeline_with_offline_fixture(self) -> None:
        adapter = OfflineFixtureAdapter.from_json_file(FIXTURE_PATH)
        snapshot, report = run_sync_pipeline(adapter, self.config, reference_dt=REF_DT)

        self.assertEqual(snapshot["schemaVersion"], LIVE_SCHEMA_VERSION)
        self.assertIs(snapshot["isMock"], False)
        self.assertEqual(snapshot["referenceTime"], "2026-12-04T02:00:00Z")
        self.assertEqual(len(snapshot["groups"]), 8)

        # Raw: 4 (cart-1) + 3 (cart-3) + 2 (admin) = 9
        # Excluded retired: 1 (SIM-SRC-CART3-RETIRED)
        # Deduplicated: 1 (SIM-SRC-CART3-ACTIVE duplicate)
        # Rejected: 1 (SIM-SRC-004-FUTURE)
        # Output: 3 (cart-1) + 1 (cart-3) + 2 (admin) = 6
        self.assertEqual(report.total_raw_records, 9)
        self.assertEqual(report.excluded_retired_count, 1)
        self.assertEqual(report.deduplicated_count, 1)
        self.assertEqual(report.rejected_count, 1)
        self.assertEqual(report.output_device_count, 6)

        devices = snapshot["devices"]
        for dev in devices:
            self.assertFalse(dev["deviceId"].startswith("MOCK-"))
            for forbidden in FORBIDDEN_PUBLIC_KEYS:
                self.assertNotIn(forbidden, dev)

        by_name = {(d["groupId"], d["displayName"]): d for d in devices}

        # Case/space tolerance & UTC+8 -> UTC normalization
        dev_001 = by_name[("cart-1", "kles 001")]
        self.assertEqual(dev_001["studentNumber"], "001")
        self.assertEqual(dev_001["batteryLevel"], 100)
        self.assertEqual(dev_001["lastInventoryAt"], "2026-12-04T01:30:00Z")

        # 0% vs null distinction
        dev_002 = by_name[("cart-1", "KLES-002")]
        self.assertIs(dev_002["batteryLevel"], 0)
        self.assertEqual(dev_002["lastInventoryAt"], "2026-12-04T01:00:00Z")

        # Null lastInventoryAt forces batteryLevel to None
        dev_003 = by_name[("cart-1", "KLES-003")]
        self.assertIsNone(dev_003["lastInventoryAt"])
        self.assertIsNone(dev_003["batteryLevel"])

        # Same displayName as retired device, different sourceId -> MUST be kept
        dev_059 = by_name[("cart-3", "KLES-059")]
        self.assertEqual(dev_059["studentNumber"], "059")
        self.assertEqual(dev_059["batteryLevel"], 88)

        # Admin role resolution
        admin_principal = by_name[("admin", "校長室備用")]
        self.assertEqual(admin_principal["adminRole"], "principal")
        self.assertIsNone(admin_principal["studentNumber"])
        self.assertIsNone(admin_principal["batteryLevel"])

        admin_director = by_name[("admin", "教務主任平板")]
        self.assertEqual(admin_director["adminRole"], "director")
        self.assertEqual(admin_director["batteryLevel"], 64)

    def test_site_scope_stop_loss(self) -> None:
        bad_adapter = OfflineFixtureAdapter(
            {
                "SIM-GROUP-CART-1": [
                    {
                        "sourceId": "SIM-OTHER-SITE",
                        "displayName": "KLES-001",
                        "batteryLevel": 90,
                        "lastInventoryAt": "2026-12-04T01:00:00Z",
                        "siteName": "OTHER-SCHOOL-SITE",
                    }
                ]
            }
        )
        with self.assertRaises(SiteScopeViolationError):
            run_sync_pipeline(bad_adapter, self.config, reference_dt=REF_DT)

    def test_client_stub_refuses_unconfigured_calls(self) -> None:
        stub_no_url = JamfProClientStub(LiveConfig())
        with self.assertRaises(BackendConfigError):
            stub_no_url.fetch_group_devices("any")

        stub_no_site = JamfProClientStub(
            LiveConfig(jamf_base_url="https://jamf.example.invalid", require_site_scope=True)
        )
        with self.assertRaises(SiteScopeViolationError):
            stub_no_site.fetch_group_devices("any")

        stub_ready = JamfProClientStub(
            LiveConfig(
                jamf_base_url="https://jamf.example.invalid",
                expected_site_name="KLES-Site",
                require_site_scope=True,
            )
        )
        with self.assertRaises(NotImplementedError):
            stub_ready.fetch_group_devices("any")

    def test_contract_rejects_forbidden_keys_and_bool_battery(self) -> None:
        with self.assertRaises(ContractViolationError):
            normalize_battery_level(True)
        with self.assertRaises(ContractViolationError):
            normalize_battery_level(-1)
        with self.assertRaises(ContractViolationError):
            normalize_battery_level(101)
        with self.assertRaises(ContractViolationError):
            normalize_inventory_pair(50, "2026-12-04T02:00:01Z", REF_DT)

        with self.assertRaises(ContractViolationError):
            build_live_snapshot(
                [
                    {
                        "deviceId": "KLES-CART-1-ABC",
                        "groupId": "cart-1",
                        "displayName": "KLES-001",
                        "studentNumber": "001",
                        "adminRole": None,
                        "batteryLevel": 50,
                        "lastInventoryAt": "2026-12-04T01:00:00Z",
                        "serialNumber": "SHOULD-NOT-EXIST",
                    }
                ],
                REF_DT,
            )

    def test_extract_student_number_tolerance(self) -> None:
        self.assertEqual(extract_student_number("  kles   001 ", 1, 29), "001")
        self.assertEqual(extract_student_number("Cart1-029", 1, 29), "029")
        self.assertIsNone(extract_student_number("Cart1-030", 1, 29))


if __name__ == "__main__":
    unittest.main(verbosity=2)
