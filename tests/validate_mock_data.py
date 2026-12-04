#!/usr/bin/env python3
"""Offline read-only validator for KLES iPad Monitor V1 TEST mock data (Step 04-09).

Uses Python standard library only. Performs zero network requests and does not modify
any project files or write temporary files / __pycache__.
"""

import argparse
import copy
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True

EXPECTED_SCHEMA_VERSION = "1.0.0-mock"
EXPECTED_REFERENCE_TIME = "2026-12-04T02:00:00Z"

EXPECTED_GROUPS = [
    ("cart-1", "平板車1（三年級）", "#FFEBEB", 29, "cart", 1, 29),
    ("cart-2", "平板車2（四年級）", "#FFFAEB", 29, "cart", 30, 58),
    ("cart-3", "平板車3（五年級）", "#F0FFEB", 29, "cart", 59, 87),
    ("cart-4", "平板車4（六年級）", "#A1F7CB", 29, "cart", 88, 116),
    ("cart-5", "平板車5（英語B）", "#A1F7F3", 29, "cart", 117, 145),
    ("cart-6", "平板車6（英語A）", "#BAE1FF", 29, "cart", 146, 174),
    ("cart-7", "平板車7（六年級2）", "#C6BAFF", 28, "cart", 175, 202),
    ("admin", "行政專用", "#E0DCE0", 24, "admin", 0, 0),
]

GROUP_MAP = {
    gid: {
        "groupId": gid,
        "label": lbl,
        "color": col,
        "expectedCount": cnt,
        "kind": kind,
        "minNum": lo,
        "maxNum": hi,
    }
    for gid, lbl, col, cnt, kind, lo, hi in EXPECTED_GROUPS
}

REQUIRED_RECORD_KEYS = (
    "deviceId",
    "groupId",
    "displayName",
    "studentNumber",
    "adminRole",
    "batteryLevel",
    "lastInventoryAt",
)

FORBIDDEN_RECORD_KEYS = (
    "chargingStatus",
    "serialNumber",
    "udid",
    "macAddress",
    "ipAddress",
    "jamfId",
)

SECRET_PATTERN = re.compile(
    r"gh[pousr]_[A-Za-z0-9_]{20,}"
    r"|github_pat_[A-Za-z0-9_]{20,}"
    r"|BEGIN (RSA |EC |OPENSSH |DSA )?PRIVATE KEY"
    r"|AKIA[0-9A-Z]{16}"
    r"|Bearer\s+[A-Za-z0-9._-]{20,}"
    r"|\.jamfcloud\.com"
)

ISO_UTC_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
MOCK_ID_PATTERN = re.compile(r"^MOCK-[A-Z0-9-]+$")
ADMIN_ID_PATTERN = re.compile(r"^MOCK-ADMIN-(00[1-9]|01[0-9]|02[0-4])$")
EDGE_ID_PATTERN = re.compile(r"^MOCK-EDGE-[A-Z0-9-]+$")
THREE_DIGIT_PATTERN = re.compile(r"^\d{3}$")

REQUIRED_SAMPLE_TYPES = (
    "normal",
    "low",
    "zero",
    "hundred",
    "null_battery_reported",
    "older",
    "unreported_null",
)

EDGE_CATEGORY_SPECS = {
    "retired_exclusion_candidate": {"decision": "isolate_by_id", "record_count": 1},
    "same_display_name_different_id": {"decision": "allow_distinct_id", "record_count": 1},
    "duplicate_device_id": {"decision": "reject", "record_count": 2, "error_code": "DUPLICATE_DEVICE_ID"},
    "unknown_group_id": {"decision": "reject", "record_count": 1, "error_code": "UNKNOWN_GROUP"},
    "battery_out_of_range_negative": {"decision": "reject", "record_count": 1, "error_code": "BATTERY_NEGATIVE"},
    "battery_out_of_range_over_100": {"decision": "reject", "record_count": 1, "error_code": "BATTERY_OVER_100"},
    "invalid_timestamp": {"decision": "reject", "record_count": 1, "error_code": "INVALID_TIMESTAMP"},
    "future_timestamp": {"decision": "reject", "record_count": 1, "error_code": "FUTURE_TIMESTAMP"},
}


def parse_iso_utc(value):
    if not isinstance(value, str) or not ISO_UTC_PATTERN.match(value):
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def validate_record(record, ref_dt, allow_exclusion_candidate=False):
    """Return list of (error_code, detail) tuples for a single device record."""
    errors = []
    if not isinstance(record, dict):
        return [("INVALID_RECORD_TYPE", "record must be a JSON object")]

    for key in REQUIRED_RECORD_KEYS:
        if key not in record:
            errors.append(("MISSING_FIELD", f"missing required field '{key}'"))
    for key in FORBIDDEN_RECORD_KEYS:
        if key in record:
            errors.append(("FORBIDDEN_FIELD", f"forbidden field '{key}' present"))
    if errors:
        return errors

    dev_id = record["deviceId"]
    if not isinstance(dev_id, str) or not MOCK_ID_PATTERN.match(dev_id):
        errors.append(("INVALID_DEVICE_ID", f"invalid deviceId '{dev_id}'"))

    disp = record["displayName"]
    if not isinstance(disp, str) or not disp.strip() or "虛構" not in disp:
        errors.append(("INVALID_DISPLAY_NAME", "displayName must clearly indicate fictional data"))

    gid = record["groupId"]
    if not isinstance(gid, str) or gid not in GROUP_MAP:
        errors.append(("UNKNOWN_GROUP", f"unknown groupId '{gid}'"))
    else:
        gmeta = GROUP_MAP[gid]
        is_excl = allow_exclusion_candidate and (record.get("mockExclusionCandidate") is True)
        if not is_excl:
            if gmeta["kind"] == "cart":
                sn = record["studentNumber"]
                if not isinstance(sn, str) or not THREE_DIGIT_PATTERN.match(sn):
                    errors.append(("INVALID_STUDENT_NUMBER", "cart device must have 3-digit studentNumber"))
                else:
                    num = int(sn)
                    if num < gmeta["minNum"] or num > gmeta["maxNum"]:
                        errors.append(("STUDENT_NUMBER_RANGE", f"studentNumber '{sn}' out of range for {gid}"))
                if record["adminRole"] is not None:
                    errors.append(("INVALID_ADMIN_ROLE", "cart device must have null adminRole"))
            else:
                if record["studentNumber"] is not None:
                    errors.append(("INVALID_STUDENT_NUMBER", "admin device must have null studentNumber"))
                if record["adminRole"] not in ("principal", "director", "staff"):
                    errors.append(("INVALID_ADMIN_ROLE", f"invalid adminRole '{record['adminRole']}'"))

    batt = record["batteryLevel"]
    if batt is not None:
        if isinstance(batt, bool) or not isinstance(batt, int):
            errors.append(("BATTERY_TYPE", f"batteryLevel must be int or null, got {type(batt).__name__}"))
        elif batt < 0:
            errors.append(("BATTERY_NEGATIVE", f"batteryLevel {batt} < 0"))
        elif batt > 100:
            errors.append(("BATTERY_OVER_100", f"batteryLevel {batt} > 100"))

    ts = record["lastInventoryAt"]
    if ts is None:
        if batt is not None:
            errors.append(("UNREPORTED_WITH_BATTERY", "lastInventoryAt is null so batteryLevel must also be null"))
    else:
        parsed_dt = parse_iso_utc(ts)
        if parsed_dt is None:
            errors.append(("INVALID_TIMESTAMP", f"invalid ISO 8601 UTC timestamp '{ts}'"))
        elif parsed_dt > ref_dt:
            errors.append(("FUTURE_TIMESTAMP", f"timestamp '{ts}' is later than referenceTime"))

    return errors


def validate_datasets(devices_data, edge_data, devices_raw=None, edge_raw=None):
    """Validate parsed devices and edge-cases objects. Returns list of (name, passed, detail)."""
    results = []

    def record_check(name, passed, detail):
        results.append((name, bool(passed), detail))

    # 1. Raw secret/Jamf scan (if raw strings provided)
    if devices_raw is not None:
        clean = SECRET_PATTERN.search(devices_raw) is None
        record_check("devices.json secret/Jamf scan", clean, "0 forbidden patterns" if clean else "Matched forbidden pattern")
    if edge_raw is not None:
        clean = SECRET_PATTERN.search(edge_raw) is None
        record_check("edge-cases.json secret/Jamf scan", clean, "0 forbidden patterns" if clean else "Matched forbidden pattern")

    # 2. Cross-file root contract consistency
    root_errs = []
    if not isinstance(devices_data, dict):
        root_errs.append("devices.json root must be object")
    if not isinstance(edge_data, dict):
        root_errs.append("edge-cases.json root must be object")

    ref_dt = None
    if not root_errs:
        d_sv = devices_data.get("schemaVersion")
        e_sv = edge_data.get("schemaVersion")
        if d_sv != EXPECTED_SCHEMA_VERSION or e_sv != EXPECTED_SCHEMA_VERSION or d_sv != e_sv:
            root_errs.append(f"schemaVersion mismatch/unexpected: devices={d_sv!r}, edge={e_sv!r}")
        if devices_data.get("isMock") is not True or edge_data.get("isMock") is not True:
            root_errs.append("isMock must be boolean true in both files")
        d_rt = devices_data.get("referenceTime")
        e_rt = edge_data.get("referenceTime")
        if d_rt != EXPECTED_REFERENCE_TIME or e_rt != EXPECTED_REFERENCE_TIME or d_rt != e_rt:
            root_errs.append(f"referenceTime mismatch/unexpected: devices={d_rt!r}, edge={e_rt!r}")
        else:
            ref_dt = parse_iso_utc(d_rt)
            if ref_dt is None:
                root_errs.append("referenceTime failed ISO 8601 UTC parse")
        if not isinstance(devices_data.get("groups"), list) or not isinstance(devices_data.get("devices"), list):
            root_errs.append("devices.json must contain list fields 'groups' and 'devices'")
        if not isinstance(edge_data.get("cases"), list):
            root_errs.append("edge-cases.json must contain list field 'cases'")

    record_check(
        "Cross-file root contract",
        len(root_errs) == 0,
        f"schemaVersion={EXPECTED_SCHEMA_VERSION}, isMock=true, referenceTime={EXPECTED_REFERENCE_TIME}"
        if not root_errs
        else "; ".join(root_errs),
    )
    if ref_dt is None or root_errs:
        return results

    # 3. Fixed 8 groups configuration
    actual_groups = devices_data["groups"]
    group_errs = []
    if len(actual_groups) != 8:
        group_errs.append(f"expected 8 groups, got {len(actual_groups)}")
    else:
        for idx, (gid, lbl, col, cnt, kind, _, _) in enumerate(EXPECTED_GROUPS):
            ag = actual_groups[idx]
            if not isinstance(ag, dict):
                group_errs.append(f"groups[{idx}] is not an object")
                continue
            actual_tuple = (
                ag.get("groupId"),
                ag.get("label"),
                ag.get("color"),
                ag.get("expectedCount"),
                ag.get("kind"),
            )
            if actual_tuple != (gid, lbl, col, cnt, kind):
                group_errs.append(f"groups[{idx}] mismatch for {gid}")
    record_check(
        "Fixed 8 groups config",
        len(group_errs) == 0,
        "8 groups (7 carts=202 + admin=24 = 226) match labels, colors, counts, kinds"
        if not group_errs
        else "; ".join(group_errs),
    )

    # 4. Validate all devices
    devices = devices_data["devices"]
    dev_errs = []
    seen_ids = set()
    seen_stu_nums = set()
    group_counts = {g[0]: 0 for g in EXPECTED_GROUPS}
    admin_roles = {"principal": 0, "director": 0, "staff": 0}
    sample_hits = {g[0]: set() for g in EXPECTED_GROUPS}

    for idx, dev in enumerate(devices):
        errs = validate_record(dev, ref_dt)
        if errs:
            dev_label = dev.get("deviceId", f"index:{idx}") if isinstance(dev, dict) else f"index:{idx}"
            dev_errs.append(f"[{dev_label}] " + ", ".join(f"{c}:{m}" for c, m in errs))
            continue

        dev_id = dev["deviceId"]
        if dev_id in seen_ids:
            dev_errs.append(f"DUPLICATE_DEVICE_ID: '{dev_id}'")
            continue
        seen_ids.add(dev_id)

        gid = dev["groupId"]
        group_counts[gid] += 1

        if GROUP_MAP[gid]["kind"] == "cart":
            expected_id = f"MOCK-STU-{dev['studentNumber']}"
            if dev_id != expected_id:
                dev_errs.append(f"student deviceId '{dev_id}' != '{expected_id}'")
            num = int(dev["studentNumber"])
            if num in seen_stu_nums:
                dev_errs.append(f"duplicate studentNumber '{dev['studentNumber']}'")
            seen_stu_nums.add(num)
        else:
            if not ADMIN_ID_PATTERN.match(dev_id):
                dev_errs.append(f"admin deviceId '{dev_id}' outside MOCK-ADMIN-001..024")
            admin_roles[dev["adminRole"]] += 1

        batt = dev["batteryLevel"]
        ts = dev["lastInventoryAt"]
        if ts is None and batt is None:
            sample_hits[gid].add("unreported_null")
        elif ts is not None:
            dt = parse_iso_utc(ts)
            if (ref_dt - dt).total_seconds() >= 72 * 3600:
                sample_hits[gid].add("older")
            if batt is None:
                sample_hits[gid].add("null_battery_reported")
            elif batt == 0:
                sample_hits[gid].add("zero")
            elif batt == 100:
                sample_hits[gid].add("hundred")
            elif 1 <= batt <= 49:
                sample_hits[gid].add("low")
            elif 50 <= batt <= 99:
                sample_hits[gid].add("normal")

    record_check(
        "Devices schema, types & unique IDs",
        len(dev_errs) == 0,
        f"All {len(devices)} records valid with unique MOCK IDs"
        if not dev_errs
        else " | ".join(dev_errs[:5]),
    )

    # 5. Counts (202 student + 24 admin = 226; cart-3 = 29)
    count_errs = []
    if len(devices) != 226:
        count_errs.append(f"total={len(devices)}, expected 226")
    for gid, _, _, expected_cnt, _, _, _ in EXPECTED_GROUPS:
        if group_counts[gid] != expected_cnt:
            count_errs.append(f"{gid}={group_counts[gid]}, expected {expected_cnt}")
    record_check(
        "Device counts (202 student + 24 admin = 226)",
        len(count_errs) == 0,
        "All 8 group counts exact (cart-3 valid baseline = 29, total = 226)"
        if not count_errs
        else "; ".join(count_errs),
    )

    # 6. Contiguous studentNumber 001..202
    missing_stu = [f"{n:03d}" for n in range(1, 203) if n not in seen_stu_nums]
    stu_ok = len(seen_stu_nums) == 202 and len(missing_stu) == 0
    record_check(
        "Contiguous studentNumber 001-202",
        stu_ok,
        "Exact contiguous 001..202 mapped to cart-1..cart-7"
        if stu_ok
        else f"count={len(seen_stu_nums)}, missing={','.join(missing_stu[:10])}",
    )

    # 7. Admin role counts (2/7/15)
    role_ok = (
        admin_roles["principal"] == 2
        and admin_roles["director"] == 7
        and admin_roles["staff"] == 15
    )
    record_check(
        "Admin role breakdown (2/7/15)",
        role_ok,
        f"principal={admin_roles['principal']}, director={admin_roles['director']}, staff={admin_roles['staff']}",
    )

    # 8. Deterministic 7-category sample coverage across all 8 groups
    missing_samples = []
    for gid, _, _, _, _, _, _ in EXPECTED_GROUPS:
        for req_sample in REQUIRED_SAMPLE_TYPES:
            if req_sample not in sample_hits[gid]:
                missing_samples.append(f"{gid}:{req_sample}")
    record_check(
        "Per-group 7-category sample coverage",
        len(missing_samples) == 0,
        "All 8 groups include normal, low, 0, 100, null-battery-reported, older, unreported-null"
        if not missing_samples
        else "Missing: " + ", ".join(missing_samples[:8]),
    )

    # 9. Edge-cases contract & exact error-reason assertions
    cases = edge_data["cases"]
    edge_errs = []
    seen_case_ids = set()
    seen_categories = set()
    retired_name = None
    retired_id = None
    same_name_disp = None
    same_name_id = None

    if len(cases) != len(EDGE_CATEGORY_SPECS):
        edge_errs.append(f"expected exact {len(EDGE_CATEGORY_SPECS)} edge cases, got {len(cases)}")

    for idx, case in enumerate(cases):
        if not isinstance(case, dict):
            edge_errs.append(f"cases[{idx}] must be an object")
            continue

        cid = case.get("caseId")
        cat = case.get("category")
        exp_dec = case.get("expectedDecision")
        recs = case.get("records")

        if not isinstance(cid, str) or not cid.strip():
            edge_errs.append(f"cases[{idx}] missing valid caseId")
            continue
        if cid in seen_case_ids:
            edge_errs.append(f"duplicate caseId '{cid}'")
        seen_case_ids.add(cid)

        if cat not in EDGE_CATEGORY_SPECS:
            edge_errs.append(f"{cid}: unexpected category '{cat}'")
            continue
        if cat in seen_categories:
            edge_errs.append(f"{cid}: duplicate category '{cat}'")
        seen_categories.add(cat)

        spec = EDGE_CATEGORY_SPECS[cat]
        if exp_dec != spec["decision"]:
            edge_errs.append(f"{cid}: expectedDecision '{exp_dec}' != '{spec['decision']}'")
        if not isinstance(recs, list) or len(recs) != spec["record_count"]:
            edge_errs.append(f"{cid}: expected {spec['record_count']} record(s), got {len(recs) if isinstance(recs, list) else 'non-list'}")
            continue

        for r in recs:
            r_id = r.get("deviceId") if isinstance(r, dict) else None
            if not isinstance(r_id, str) or not EDGE_ID_PATTERN.match(r_id):
                edge_errs.append(f"{cid}: edge deviceId '{r_id}' must use MOCK-EDGE-* prefix")
            elif r_id in seen_ids:
                edge_errs.append(f"{cid}: edge deviceId '{r_id}' collided with 226 baseline")

        if cat == "retired_exclusion_candidate":
            r = recs[0]
            errs = validate_record(r, ref_dt, allow_exclusion_candidate=True)
            if errs:
                edge_errs.append(f"{cid}: retired candidate schema errors: {errs}")
            if r.get("groupId") != "cart-3" or r.get("mockExclusionCandidate") is not True:
                edge_errs.append(f"{cid}: must target cart-3 with mockExclusionCandidate=true")
            retired_name = r.get("displayName")
            retired_id = r.get("deviceId")
        elif cat == "same_display_name_different_id":
            r = recs[0]
            errs = validate_record(r, ref_dt)
            if errs:
                edge_errs.append(f"{cid}: valid same-name distinct-ID candidate failed: {errs}")
            same_name_disp = r.get("displayName")
            same_name_id = r.get("deviceId")
        elif cat == "duplicate_device_id":
            rec_ids = []
            for r in recs:
                errs = validate_record(r, ref_dt)
                if errs:
                    edge_errs.append(f"{cid}: individual record should be schema-valid before dup check: {errs}")
                rec_ids.append(r.get("deviceId"))
            if len(rec_ids) == len(set(rec_ids)):
                edge_errs.append(f"{cid}: did not trigger DUPLICATE_DEVICE_ID")
        else:
            r = recs[0]
            errs = validate_record(r, ref_dt)
            codes = [code for code, _ in errs]
            expected_code = spec["error_code"]
            if codes != [expected_code]:
                edge_errs.append(f"{cid} ({cat}): expected exact error [{expected_code}], got {codes}")

    missing_cats = sorted(set(EDGE_CATEGORY_SPECS.keys()) - seen_categories)
    if missing_cats:
        edge_errs.append("missing edge categories: " + ", ".join(missing_cats))

    if (
        retired_name is None
        or same_name_disp is None
        or retired_name != same_name_disp
        or retired_id == same_name_id
    ):
        edge_errs.append("same_display_name_different_id must share displayName with retired candidate while having distinct deviceId")

    record_check(
        "Edge cases contract & exact error-reason assertions",
        len(edge_errs) == 0,
        "Exact 8 unique edge categories isolated (MOCK-EDGE-*), exact error reasons verified, same-name distinct-ID allowed"
        if not edge_errs
        else " | ".join(edge_errs[:5]),
    )

    return results


def has_check_failure(results, check_name_substr=None):
    for name, passed, _ in results:
        if not passed and (check_name_substr is None or check_name_substr in name):
            return True
    return False


def run_self_tests(base_devices, base_edges):
    """Run in-memory positive and negative mutation tests without writing any files."""
    tests = []

    def add_test(name, condition, detail):
        tests.append((name, bool(condition), detail))

    # 1. Control baseline must pass completely
    ctrl = validate_datasets(copy.deepcopy(base_devices), copy.deepcopy(base_edges))
    add_test("self-test: clean baseline passes", not has_check_failure(ctrl), "0 failures on clean baseline")

    # 2. Same displayName with distinct deviceId in baseline must NOT fail
    d_same = copy.deepcopy(base_devices)
    d_same["devices"][1]["displayName"] = d_same["devices"][0]["displayName"]
    r_same = validate_datasets(d_same, copy.deepcopy(base_edges))
    add_test("self-test: same displayName + distinct ID allowed", not has_check_failure(r_same), "Allowed distinct IDs with same displayName")

    # 3. Wrong error category substitution in edge-cases must FAIL
    e_sub = copy.deepcopy(base_edges)
    for c in e_sub["cases"]:
        if c["category"] == "battery_out_of_range_negative":
            c["records"][0]["batteryLevel"] = 50
            c["records"][0]["groupId"] = "cart-99"
    r_sub = validate_datasets(copy.deepcopy(base_devices), e_sub)
    add_test("self-test: edge wrong error reason rejected", has_check_failure(r_sub, "Edge cases"), "Caught UNKNOWN_GROUP substituting for BATTERY_NEGATIVE")

    # 4. Duplicate edge category must FAIL
    e_dupcat = copy.deepcopy(base_edges)
    e_dupcat["cases"][-1]["category"] = e_dupcat["cases"][0]["category"]
    r_dupcat = validate_datasets(copy.deepcopy(base_devices), e_dupcat)
    add_test("self-test: duplicate edge category rejected", has_check_failure(r_dupcat, "Edge cases"), "Caught duplicate/missing edge category")

    # 5. Missing edge category (7 instead of 8) must FAIL
    e_miss = copy.deepcopy(base_edges)
    e_miss["cases"] = e_miss["cases"][:-1]
    r_miss = validate_datasets(copy.deepcopy(base_devices), e_miss)
    add_test("self-test: missing edge category rejected", has_check_failure(r_miss, "Edge cases"), "Caught 7/8 edge cases")

    # 6. Wrong battery types (bool, float, str) must FAIL
    for label, bad_val in (("bool", True), ("float", 50.5), ("str", "50")):
        d_bt = copy.deepcopy(base_devices)
        d_bt["devices"][0]["batteryLevel"] = bad_val
        r_bt = validate_datasets(d_bt, copy.deepcopy(base_edges))
        add_test(f"self-test: battery type {label} rejected", has_check_failure(r_bt, "Devices schema"), f"Rejected batteryLevel={bad_val!r}")

    # 7. Battery bounds (-1 and 101) in baseline must FAIL
    for bad_val in (-1, 101):
        d_bb = copy.deepcopy(base_devices)
        d_bb["devices"][0]["batteryLevel"] = bad_val
        r_bb = validate_datasets(d_bb, copy.deepcopy(base_edges))
        add_test(f"self-test: battery bound {bad_val} rejected", has_check_failure(r_bb, "Devices schema"), f"Rejected batteryLevel={bad_val}")

    # 8. Unreported device (null time) with non-null battery must FAIL
    d_unrep = copy.deepcopy(base_devices)
    d_unrep["devices"][5]["batteryLevel"] = 50
    r_unrep = validate_datasets(d_unrep, copy.deepcopy(base_edges))
    add_test("self-test: unreported with battery rejected", has_check_failure(r_unrep, "Devices schema"), "Rejected null lastInventoryAt with batteryLevel=50")

    # 9. Invalid timestamp and future timestamp in baseline must FAIL
    for label, bad_ts in (("invalid", "2026-13-40T99:00:00Z"), ("future", "2026-12-04T02:01:00Z")):
        d_ts = copy.deepcopy(base_devices)
        d_ts["devices"][0]["lastInventoryAt"] = bad_ts
        r_ts = validate_datasets(d_ts, copy.deepcopy(base_edges))
        add_test(f"self-test: {label} timestamp rejected", has_check_failure(r_ts, "Devices schema"), f"Rejected timestamp={bad_ts}")

    # 10. Unknown groupId and invalid deviceId in baseline must FAIL
    d_grp = copy.deepcopy(base_devices)
    d_grp["devices"][0]["groupId"] = "cart-99"
    r_grp = validate_datasets(d_grp, copy.deepcopy(base_edges))
    add_test("self-test: unknown groupId rejected", has_check_failure(r_grp, "Devices schema"), "Rejected groupId='cart-99'")

    d_id = copy.deepcopy(base_devices)
    d_id["devices"][0]["deviceId"] = "REAL-STU-001"
    r_id = validate_datasets(d_id, copy.deepcopy(base_edges))
    add_test("self-test: non-MOCK deviceId rejected", has_check_failure(r_id, "Devices schema"), "Rejected deviceId='REAL-STU-001'")

    # 11. Duplicate deviceId in baseline must FAIL
    d_dup = copy.deepcopy(base_devices)
    d_dup["devices"][1]["deviceId"] = d_dup["devices"][0]["deviceId"]
    r_dup = validate_datasets(d_dup, copy.deepcopy(base_edges))
    add_test("self-test: duplicate baseline deviceId rejected", has_check_failure(r_dup, "Devices schema"), "Rejected duplicate MOCK-STU-001")

    # 12. Admin role miscount (3/6/15) must FAIL
    d_role = copy.deepcopy(base_devices)
    for dev in d_role["devices"]:
        if dev["groupId"] == "admin" and dev["adminRole"] == "director":
            dev["adminRole"] = "principal"
            break
    r_role = validate_datasets(d_role, copy.deepcopy(base_edges))
    add_test("self-test: admin role miscount rejected", has_check_failure(r_role, "Admin role"), "Rejected principal=3/director=6/staff=15")

    # 13. Cross-file referenceTime mismatch must FAIL
    e_rt = copy.deepcopy(base_edges)
    e_rt["referenceTime"] = "2026-12-04T03:00:00Z"
    r_rt = validate_datasets(copy.deepcopy(base_devices), e_rt)
    add_test("self-test: cross-file referenceTime mismatch rejected", has_check_failure(r_rt, "Cross-file root"), "Rejected mismatched referenceTime")

    return tests


def load_utf8_json(path):
    raw = path.read_text(encoding="utf-8")
    return raw, json.loads(raw)


def main(argv=None):
    repo_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="Offline read-only mock data validator (V1 TEST Step 04-09)")
    parser.add_argument("--devices", type=Path, default=repo_root / "data" / "mock" / "devices.json")
    parser.add_argument("--edge-cases", type=Path, default=repo_root / "data" / "mock" / "edge-cases.json")
    parser.add_argument("--self-test", action="store_true", help="Also run in-memory negative mutation self-tests")
    args = parser.parse_args(argv)

    try:
        devices_raw, devices_data = load_utf8_json(args.devices)
    except Exception as exc:
        print(f"[FAIL] Load devices.json: {exc}")
        return 1

    try:
        edge_raw, edge_data = load_utf8_json(args.edge_cases)
    except Exception as exc:
        print(f"[FAIL] Load edge-cases.json: {exc}")
        return 1

    checks = validate_datasets(devices_data, edge_data, devices_raw=devices_raw, edge_raw=edge_raw)
    if args.self_test:
        checks.extend(run_self_tests(devices_data, edge_data))

    pass_count = 0
    fail_count = 0
    for name, passed, detail in checks:
        if passed:
            pass_count += 1
            print(f"[PASS] {name}: {detail}")
        else:
            fail_count += 1
            print(f"[FAIL] {name}: {detail}")

    print(f"SUMMARY: PASS={pass_count}, FAIL={fail_count}")
    return 0 if fail_count == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
