#!/usr/bin/env python3
"""Offline unit tests for server/ controlled backend skeleton.

Uses Python standard library only. Performs zero network requests.
"""

import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from server.config import JAMF_V2_FIELD_MAPPING, LiveConfig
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
    JamfProClient,
    JamfProClientStub,
    OfflineFixtureAdapter,
    SiteScopeViolationError,
)
from server.pipeline import extract_student_number, run_sync_pipeline
from server.run_sync import parse_exclude_ids, run_cli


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

        stub_no_creds = JamfProClientStub(
            LiveConfig(
                jamf_base_url="https://jamf.example.invalid",
                expected_site_name="KLES-Site",
                require_site_scope=True,
            )
        )
        with self.assertRaises(BackendConfigError):
            stub_no_creds.fetch_group_devices("any")

    def test_variable_fractional_seconds_utc_normalization(self) -> None:
        for raw_ts, expected in (
            ("2026-12-04T01:02:03Z", "2026-12-04T01:02:03Z"),
            ("2026-12-04T01:02:03.4Z", "2026-12-04T01:02:03Z"),
            ("2026-12-04T01:02:03.45Z", "2026-12-04T01:02:03Z"),
            ("2026-12-04T01:02:03.456Z", "2026-12-04T01:02:03Z"),
        ):
            bat, norm_ts = normalize_inventory_pair(77, raw_ts, REF_DT)
            self.assertEqual(bat, 77)
            self.assertEqual(norm_ts, expected)

    def test_jamf_client_oauth_and_basic_fallback_with_pagination(self) -> None:
        calls = []

        class FakeResponse:
            def __init__(self, payload: dict) -> None:
                self._body = json.dumps(payload).encode("utf-8")

            def read(self) -> bytes:
                return self._body

            def __enter__(self) -> "FakeResponse":
                return self

            def __exit__(self, *args: object) -> None:
                return None

        def make_transport(fail_oauth: bool = False):
            def transport(req, timeout=30):
                url = req.full_url
                method = req.get_method()
                calls.append((method, url))
                if url.endswith("/api/oauth/token"):
                    if fail_oauth:
                        raise urllib.error.HTTPError(url, 401, "Unauthorized", {}, io.BytesIO(b""))
                    return FakeResponse({"access_token": "SIM-OAUTH-TOK"})
                if url.endswith("/api/v1/auth/token"):
                    return FakeResponse({"token": "SIM-BASIC-TOK"})
                if url.endswith("/api/v1/auth/invalidate-token"):
                    return FakeResponse({})
                if url.endswith("/api/v1/jamf-pro-version"):
                    return FakeResponse({"version": "11.34.1-sim"})
                if "page=0" in url:
                    return FakeResponse(
                        {
                            "totalCount": 3,
                            "results": [
                                {
                                    "mobileDeviceId": "101",
                                    "general": {
                                        "displayName": "KLES-001",
                                        "lastInventoryUpdateDate": "2026-12-04T01:10:00.5Z",
                                        "site": {"id": 1, "name": "KLES-Site"},
                                    },
                                    "hardware": {"batteryLevel": 95},
                                },
                                {
                                    "mobileDeviceId": "102",
                                    "general": {
                                        "displayName": "KLES-002",
                                        "lastInventoryUpdateDate": "2026-12-04T01:11:00.12Z",
                                        "site": {"id": 1, "name": "KLES-Site"},
                                    },
                                    "hardware": {"batteryLevel": 0},
                                },
                            ],
                        }
                    )
                if "page=1" in url:
                    return FakeResponse(
                        {
                            "totalCount": 3,
                            "results": [
                                {
                                    "mobileDeviceId": "103",
                                    "general": {
                                        "displayName": "KLES-003",
                                        "lastInventoryUpdateDate": "2026-12-04T01:12:00.789Z",
                                        "site": {"id": 1, "name": "KLES-Site"},
                                    },
                                    "hardware": {"batteryLevel": 60},
                                }
                            ],
                        }
                    )
                if url.endswith("/JSSResource/mobiledevicegroups/id/10"):
                    return FakeResponse(
                        {"mobile_device_group": {"mobile_devices": [{"id": 101}, {"id": 102}]}}
                    )
                raise AssertionError(f"Unexpected HTTP call: {method} {url}")

            return transport

        cfg = LiveConfig(
            jamf_base_url="https://jamf.example.invalid",
            expected_site_name="KLES-Site",
            group_mapping={"cart-1": "10"},
            field_mapping=JAMF_V2_FIELD_MAPPING,
            require_site_scope=True,
        )

        # 1. OAuth succeeds -> does NOT call invalidate-token
        with JamfProClient(
            cfg,
            client_id="sim-cid",
            client_secret="sim-csec",
            username="sim-u",
            password="sim-p",
            transport=make_transport(fail_oauth=False),
        ) as client:
            self.assertEqual(client.get_jamf_version(), "11.34.1-sim")
            snapshot, report = run_sync_pipeline(client, cfg, reference_dt=REF_DT)
            self.assertEqual(report.output_device_count, 2)
            self.assertEqual(snapshot["devices"][0]["lastInventoryAt"], "2026-12-04T01:10:00Z")
            self.assertIs(snapshot["devices"][1]["batteryLevel"], 0)
            with self.assertRaises(PermissionError):
                client.get("/JSSResource/mobiledevicecommands/command/UpdateInventory")

        self.assertTrue(any(u.endswith("/api/oauth/token") for _, u in calls))
        self.assertFalse(any(u.endswith("/api/v1/auth/invalidate-token") for _, u in calls))

        # 2. OAuth fails -> falls back to Basic Auth -> MUST call invalidate-token on exit
        calls.clear()
        with JamfProClient(
            cfg,
            client_id="sim-cid",
            client_secret="sim-csec",
            username="sim-u",
            password="sim-p",
            transport=make_transport(fail_oauth=True),
        ) as client:
            devs = client.fetch_all_mobile_devices(page_size=2)
            self.assertEqual(len(devs), 3)

        self.assertTrue(any(u.endswith("/api/v1/auth/token") for _, u in calls))
        self.assertTrue(any(u.endswith("/api/v1/auth/invalidate-token") for _, u in calls))

    def test_jamf_client_multi_site_stop_loss(self) -> None:
        cfg = LiveConfig(
            jamf_base_url="https://jamf.example.invalid",
            expected_site_name="KLES-Site",
            require_site_scope=True,
        )
        client = JamfProClient(cfg)
        with self.assertRaises(SiteScopeViolationError):
            client.verify_site_scope(
                [
                    {"mobileDeviceId": "1", "general": {"site": {"id": 1, "name": "KLES-Site"}}},
                    {"mobileDeviceId": "2", "general": {"site": {"id": 2, "name": "KLES-Site"}}},
                ]
            )

        # Single-tenant instance with all general.site = None passes when expected_site_name is None
        cfg_default_site = LiveConfig(
            jamf_base_url="https://jamf.example.invalid",
            expected_site_name=None,
            require_site_scope=True,
        )
        client_default = JamfProClient(cfg_default_site)
        client_default.verify_site_scope(
            [
                {"mobileDeviceId": "1", "general": {"site": None}},
                {"mobileDeviceId": "2", "general": {"site": None}},
            ]
        )
        # Mixed None + non-None site IDs must still be rejected
        with self.assertRaises(SiteScopeViolationError):
            client_default.verify_site_scope(
                [
                    {"mobileDeviceId": "1", "general": {"site": None}},
                    {"mobileDeviceId": "2", "general": {"site": {"id": 2, "name": "Other"}}},
                ]
            )

    def test_run_sync_cli_dry_run_and_deidentified_output(self) -> None:
        self.assertEqual(parse_exclude_ids("101, 202 , "), frozenset(("101", "202")))
        with tempfile.TemporaryDirectory() as tmpdir:
            out_file = Path(tmpdir) / "live-snapshot.json"
            js_file = Path(tmpdir) / "live-snapshot.js"
            views_dir = Path(tmpdir) / "views"
            prev_exclude = os.environ.get("JAMF_EXCLUDE_IDS")
            prev_site = os.environ.get("JAMF_SITE_NAME")
            os.environ["JAMF_EXCLUDE_IDS"] = "SIM-SRC-CART3-RETIRED"
            os.environ["JAMF_SITE_NAME"] = "KLES-Site"
            try:
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = run_cli(
                        [
                            "--out",
                            str(out_file),
                            "--js-out",
                            str(js_file),
                            "--views-dir",
                            str(views_dir),
                            "--dry-run-fixture",
                            str(FIXTURE_PATH),
                            "--reference-time",
                            "2026-12-04T02:00:00Z",
                        ]
                    )
                self.assertEqual(rc, 0)
                summary = json.loads(buf.getvalue().strip())
                self.assertEqual(summary["schemaVersion"], LIVE_SCHEMA_VERSION)
                self.assertIs(summary["isMock"], False)
                self.assertEqual(summary["excludedRetired"], 1)
                self.assertEqual(summary["outputDevices"], 6)
                self.assertEqual(summary["viewFiles"], 8)
                # Ensure de-identified stdout log contains no device names or raw IDs
                self.assertNotIn("SIM-SRC-", buf.getvalue())
                self.assertNotIn("校長", buf.getvalue())

                written = json.loads(out_file.read_text(encoding="utf-8"))
                self.assertEqual(written["schemaVersion"], LIVE_SCHEMA_VERSION)
                self.assertIs(written["isMock"], False)
                self.assertEqual(len(written["devices"]), 6)

                from server.config import GROUP_VIEW_TOKENS

                for gid, token in GROUP_VIEW_TOKENS.items():
                    vfile = views_dir / f"{token}.json"
                    self.assertTrue(vfile.exists(), f"Missing view JSON for {gid}")
                    vdata = json.loads(vfile.read_text(encoding="utf-8"))
                    self.assertEqual(vdata["schemaVersion"], LIVE_SCHEMA_VERSION)
                    self.assertIs(vdata["isMock"], False)
                    self.assertEqual(len(vdata["groups"]), 1)
                    self.assertEqual(vdata["groups"][0]["groupId"], gid)
                    for dev in vdata["devices"]:
                        self.assertEqual(dev["groupId"], gid)

                js_text = js_file.read_text(encoding="utf-8")
                self.assertTrue(js_text.startswith("globalThis.KLES_LIVE_DEVICES_DATA = "))
                self.assertTrue(js_text.rstrip().endswith(";"))
            finally:
                if prev_exclude is None:
                    os.environ.pop("JAMF_EXCLUDE_IDS", None)
                else:
                    os.environ["JAMF_EXCLUDE_IDS"] = prev_exclude
                if prev_site is None:
                    os.environ.pop("JAMF_SITE_NAME", None)
                else:
                    os.environ["JAMF_SITE_NAME"] = prev_site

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
