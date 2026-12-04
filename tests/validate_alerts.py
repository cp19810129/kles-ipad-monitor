#!/usr/bin/env python3
"""Offline read-only validator for KLES iPad Monitor V1 TEST alerts engine (Step 05-04B).

Uses Python standard library only. Performs zero network requests, does not modify
project files, and suppresses __pycache__ bytecode generation.
"""

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.dont_write_bytecode = True

TZ_TW = timezone(timedelta(hours=8))
STALE_THRESHOLD_MS = 72 * 3600 * 1000
HISTORY_RETENTION_MS = 14 * 24 * 3600 * 1000
HISTORY_MAX_SAMPLES = 80
NIGHT_WINDOW_MAX_AGE_MS = 20 * 3600 * 1000
CONTINUOUS_LOW_MIN_GAP_MS = 2 * 3600 * 1000

SECRET_PATTERN = re.compile(
    r"gh[pousr]_[A-Za-z0-9_]{20,}"
    r"|github_pat_[A-Za-z0-9_]{20,}"
    r"|BEGIN (RSA |EC |OPENSSH |DSA )?PRIVATE KEY"
    r"|AKIA[0-9A-Z]{16}"
    r"|Bearer\s+[A-Za-z0-9._-]{20,}"
    r"|\.jamfcloud\.com"
)

EXTERNAL_URL_PATTERN = re.compile(r"(?:https?:)?//[^\s\"'<>)]+", re.IGNORECASE)

DANGEROUS_JS_PATTERNS = (
    ("innerHTML", re.compile(r"\.innerHTML\b")),
    ("outerHTML", re.compile(r"\.outerHTML\b")),
    ("insertAdjacentHTML", re.compile(r"\.insertAdjacentHTML\b")),
    ("document.write", re.compile(r"\bdocument\.write\s*\(")),
    ("eval", re.compile(r"\beval\s*\(")),
    ("new Function", re.compile(r"\bnew\s+Function\s*\(")),
    ("fetch", re.compile(r"\bfetch\s*\(")),
    ("XMLHttpRequest", re.compile(r"\bXMLHttpRequest\b")),
    ("WebSocket", re.compile(r"\bWebSocket\b")),
    ("EventSource", re.compile(r"\bEventSource\b")),
    ("sendBeacon", re.compile(r"\bsendBeacon\s*\(")),
)


def parse_iso_utc_ms(iso_str):
    if not isinstance(iso_str, str) or not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", iso_str
    ):
        return None
    try:
        dt = datetime.strptime(iso_str, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        return int(dt.timestamp() * 1000)
    except ValueError:
        return None


def format_tw_date(ts_ms):
    dt = datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc).astimezone(TZ_TW)
    return dt.strftime("%Y-%m-%d")


def is_tw_night_sample(ts_ms):
    dt = datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc).astimezone(TZ_TW)
    minutes = dt.hour * 60 + dt.minute
    return 0 <= minutes < (7 * 60 + 30)


def is_valid_battery(val):
    return type(val) is int and 0 <= val <= 100


def classify_battery_tier(battery_level, last_inventory_at):
    ts_ms = parse_iso_utc_ms(last_inventory_at)
    if last_inventory_at is None or ts_ms is None:
        return "unreported", "無回報", "未知" if not is_valid_battery(battery_level) else f"{battery_level}%"
    if not is_valid_battery(battery_level):
        return "unknown", "未知", "未知"
    if battery_level <= 19:
        return "critical", "電量危險", f"{battery_level}%"
    if battery_level <= 49:
        return "low", "電量偏低", f"{battery_level}%"
    return "ok", "≥50%", f"{battery_level}%"


def sanitize_history(records, devices_by_id, kind_by_group, ref_ms):
    out = {}
    if not isinstance(records, list):
        return out

    grouped = {}
    for item in records:
        if not isinstance(item, dict):
            continue
        dev_id = item.get("deviceId")
        if not isinstance(dev_id, str) or dev_id not in devices_by_id:
            if isinstance(dev_id, str):
                out[dev_id] = {"status": "unavailable", "samples": []}
            continue
        grouped.setdefault(dev_id, []).append(item)

    for dev_id, raw_list in grouped.items():
        dev = devices_by_id[dev_id]
        if kind_by_group.get(dev["groupId"]) != "cart":
            out[dev_id] = {"status": "excluded_admin", "samples": []}
            continue

        by_ts = {}
        invalid = False
        for entry in raw_list:
            ts_ms = parse_iso_utc_ms(entry.get("lastInventoryAt"))
            batt = entry.get("batteryLevel")
            if ts_ms is None or ts_ms > ref_ms or not is_valid_battery(batt):
                invalid = True
                break
            if ts_ms in by_ts and by_ts[ts_ms] != batt:
                invalid = True
                break
            by_ts[ts_ms] = batt

        if invalid:
            out[dev_id] = {"status": "unavailable", "samples": []}
            continue

        sorted_samples = sorted(
            ({"tsMs": ts, "batteryLevel": b} for ts, b in by_ts.items()),
            key=lambda s: s["tsMs"],
        )
        if not sorted_samples:
            out[dev_id] = {"status": "insufficient", "samples": []}
            continue

        cur_ts = parse_iso_utc_ms(dev["lastInventoryAt"])
        cur_batt = dev["batteryLevel"]
        latest = sorted_samples[-1]
        if (
            cur_ts is None
            or not is_valid_battery(cur_batt)
            or latest["tsMs"] != cur_ts
            or latest["batteryLevel"] != cur_batt
        ):
            out[dev_id] = {"status": "unavailable", "samples": []}
            continue

        retained = [
            s
            for s in sorted_samples
            if (ref_ms - s["tsMs"]) <= HISTORY_RETENTION_MS
        ][-HISTORY_MAX_SAMPLES:]

        out[dev_id] = {
            "status": "ready" if len(retained) >= 2 else "insufficient",
            "samples": retained,
        }
    return out


def evaluate_device(dev, kind, ref_ms, history_entry=None):
    tier, label, batt_text = classify_battery_tier(dev["batteryLevel"], dev["lastInventoryAt"])
    ts_ms = parse_iso_utc_ms(dev["lastInventoryAt"])
    is_no_report = dev["lastInventoryAt"] is None or ts_ms is None
    is_unknown = not is_valid_battery(dev["batteryLevel"])
    is_stale = (not is_no_report) and ((ref_ms - ts_ms) > STALE_THRESHOLD_MS)
    needs_data_confirm = is_no_report or is_unknown or is_stale

    night_alert = False
    night_date_tw = None
    continuous_low_alert = False
    history_status = "insufficient"

    if kind == "cart" and not needs_data_confirm and history_entry:
        history_status = history_entry["status"]
        if history_status == "ready":
            samples = history_entry["samples"]
            latest = samples[-1]

            night_idx = -1
            for i, s in enumerate(samples):
                age_ms = ref_ms - s["tsMs"]
                if 0 <= age_ms < NIGHT_WINDOW_MAX_AGE_MS and is_tw_night_sample(s["tsMs"]):
                    night_idx = i

            if night_idx != -1 and night_idx < len(samples) - 1:
                night_s = samples[night_idx]
                if night_s["batteryLevel"] < 80:
                    min_so_far = night_s["batteryLevel"]
                    cleared = False
                    for s in samples[night_idx + 1 :]:
                        b = s["batteryLevel"]
                        if b >= 80 or b >= min_so_far + 2:
                            cleared = True
                            break
                        if b < min_so_far:
                            min_so_far = b
                    if not cleared:
                        night_alert = True
                        night_date_tw = format_tw_date(night_s["tsMs"])

            if latest["batteryLevel"] < 50:
                prev_s = None
                for i in range(len(samples) - 2, -1, -1):
                    if (latest["tsMs"] - samples[i]["tsMs"]) >= CONTINUOUS_LOW_MIN_GAP_MS:
                        prev_s = samples[i]
                        break
                if (
                    prev_s is not None
                    and prev_s["batteryLevel"] < 50
                    and latest["batteryLevel"] <= prev_s["batteryLevel"] + 2
                ):
                    continuous_low_alert = True

    needs_check = (
        kind == "cart"
        and not needs_data_confirm
        and (tier in ("critical", "low") or night_alert or continuous_low_alert)
    )

    return {
        "deviceId": dev["deviceId"],
        "kind": kind,
        "batteryTier": tier,
        "batteryLabel": label,
        "batteryText": batt_text,
        "isNoReport": is_no_report,
        "isUnknownBattery": is_unknown,
        "isStale": is_stale,
        "needsDataConfirm": needs_data_confirm,
        "historyStatus": history_status,
        "nightAlert": night_alert,
        "nightDateTw": night_date_tw,
        "continuousLowAlert": continuous_low_alert,
        "needsCheck": needs_check,
    }


def summarize(evals):
    return {
        "totalCount": len(evals),
        "criticalCount": sum(1 for e in evals if e["batteryTier"] == "critical"),
        "lowCount": sum(1 for e in evals if e["batteryTier"] == "low"),
        "okCount": sum(1 for e in evals if e["batteryTier"] == "ok"),
        "unknownOrNoReportCount": sum(
            1 for e in evals if e["isNoReport"] or e["isUnknownBattery"]
        ),
        "staleCount": sum(1 for e in evals if e["isStale"]),
        "needsDataConfirmCount": sum(1 for e in evals if e["needsDataConfirm"]),
        "needsCheckCount": sum(1 for e in evals if e["needsCheck"]),
        "nightAlertCount": sum(1 for e in evals if e["nightAlert"]),
        "continuousLowCount": sum(1 for e in evals if e["continuousLowAlert"]),
        "unavailableHistoryCount": sum(
            1 for e in evals if e["historyStatus"] == "unavailable"
        ),
    }


def run_validation(repo_root: Path):
    results = []

    def record(name, passed, detail):
        results.append({"name": name, "passed": passed, "detail": detail})

    devices_path = repo_root / "data" / "mock" / "devices.json"
    history_fixture_path = repo_root / "tests" / "fixtures" / "alert-history.json"
    alerts_js_path = repo_root / "public" / "assets" / "js" / "alerts.js"
    app_js_path = repo_root / "public" / "assets" / "js" / "app.js"
    alerts_doc_path = repo_root / "docs" / "alerts-ui.md"

    for p in (devices_path, history_fixture_path, alerts_js_path, app_js_path, alerts_doc_path):
        if not p.is_file():
            record("Required files exist", False, f"Missing file: {p.relative_to(repo_root)}")
            return results, None

    source_data = json.loads(devices_path.read_text(encoding="utf-8"))
    history_fixture = json.loads(history_fixture_path.read_text(encoding="utf-8"))
    alerts_js_text = alerts_js_path.read_text(encoding="utf-8")
    alerts_doc_text = alerts_doc_path.read_text(encoding="utf-8")

    ref_ms = parse_iso_utc_ms(source_data["referenceTime"])
    kind_by_group = {g["groupId"]: g["kind"] for g in source_data["groups"]}
    devices_by_id = {d["deviceId"]: d for d in source_data["devices"]}

    # 1. Baseline 226-device independent evaluation (no history)
    base_evals = [
        evaluate_device(d, kind_by_group[d["groupId"]], ref_ms, None)
        for d in source_data["devices"]
    ]
    student_sum = summarize([e for e in base_evals if e["kind"] == "cart"])
    admin_sum = summarize([e for e in base_evals if e["kind"] == "admin"])

    base_errs = []
    expected_student = {
        "totalCount": 202,
        "criticalCount": 14,
        "lowCount": 7,
        "okCount": 167,
        "unknownOrNoReportCount": 14,
        "staleCount": 7,
        "needsDataConfirmCount": 21,
        "needsCheckCount": 21,
        "nightAlertCount": 0,
        "continuousLowCount": 0,
    }
    for k, v in expected_student.items():
        if student_sum[k] != v:
            base_errs.append(f"student {k}={student_sum[k]} != {v}")

    expected_admin = {
        "totalCount": 24,
        "criticalCount": 2,
        "lowCount": 1,
        "okCount": 19,
        "unknownOrNoReportCount": 2,
        "staleCount": 1,
        "needsDataConfirmCount": 3,
        "needsCheckCount": 0,
        "nightAlertCount": 0,
        "continuousLowCount": 0,
    }
    for k, v in expected_admin.items():
        if admin_sum[k] != v:
            base_errs.append(f"admin {k}={admin_sum[k]} != {v}")

    record(
        "Baseline 226-device 4-tier & >72h classification (no history)",
        len(base_errs) == 0,
        f"Student={student_sum}, Admin={admin_sum}" if not base_errs else "; ".join(base_errs),
    )

    # 2. Exact boundary & threshold unit checks (fixed expected assertions)
    bound_errs = []
    if classify_battery_tier(0, "2026-12-04T01:00:00Z")[0] != "critical":
        bound_errs.append("0% must be critical, not unknown")
    if classify_battery_tier(19, "2026-12-04T01:00:00Z")[0] != "critical":
        bound_errs.append("19% must be critical")
    if classify_battery_tier(20, "2026-12-04T01:00:00Z")[0] != "low":
        bound_errs.append("20% must be low")
    if classify_battery_tier(49, "2026-12-04T01:00:00Z")[0] != "low":
        bound_errs.append("49% must be low")
    if classify_battery_tier(50, "2026-12-04T01:00:00Z")[0] != "ok":
        bound_errs.append("50% must be ok")
    if classify_battery_tier(100, "2026-12-04T01:00:00Z")[0] != "ok":
        bound_errs.append("100% must be ok")
    if classify_battery_tier(None, "2026-12-04T01:00:00Z")[0] != "unknown":
        bound_errs.append("null battery must be unknown")
    if classify_battery_tier(None, None)[0] != "unreported":
        bound_errs.append("null time must be unreported")
    if parse_iso_utc_ms("2026-02-30T00:00:00Z") is not None or parse_iso_utc_ms("2026-12-04T10:00:00+08:00") is not None:
        bound_errs.append("invalid calendar date or non-UTC offset must fail parse")

    # 72h exact vs 72h+1s
    exact_72h = evaluate_device(
        {"deviceId": "T1", "batteryLevel": 60, "lastInventoryAt": "2026-12-01T02:00:00Z"},
        "cart",
        ref_ms,
    )
    over_72h = evaluate_device(
        {"deviceId": "T2", "batteryLevel": 60, "lastInventoryAt": "2026-12-01T01:59:59Z"},
        "cart",
        ref_ms,
    )
    if exact_72h["isStale"] is not False or over_72h["isStale"] is not True:
        bound_errs.append("72h strict > boundary failed")

    # Unit helper for synthetic single-device history boundaries
    def run_unit_hist(unit_ref_iso, recs):
        u_ref = parse_iso_utc_ms(unit_ref_iso)
        latest_r = sorted(recs, key=lambda r: parse_iso_utc_ms(r["lastInventoryAt"]))[-1]
        u_dev = {
            "deviceId": "U1",
            "groupId": "cart-1",
            "batteryLevel": latest_r["batteryLevel"],
            "lastInventoryAt": latest_r["lastInventoryAt"],
        }
        hm = sanitize_history(
            [{"deviceId": "U1", **r} for r in recs],
            {"U1": u_dev},
            {"cart-1": "cart"},
            u_ref,
        )
        return evaluate_device(u_dev, "cart", u_ref, hm.get("U1")), hm.get("U1")

    # 14d retention exact vs >14d, plus 80-cap & unordered dedup
    ev_14d, hm_14d = run_unit_hist("2026-12-04T02:00:00Z", [
        {"batteryLevel": 90, "lastInventoryAt": "2026-11-20T01:59:59Z"},  # >14d excluded
        {"batteryLevel": 91, "lastInventoryAt": "2026-11-20T02:00:00Z"},  # exact 14d kept
        {"batteryLevel": 92, "lastInventoryAt": "2026-12-04T01:00:00Z"},
        {"batteryLevel": 92, "lastInventoryAt": "2026-12-04T01:00:00Z"},  # dup
    ])
    if len(hm_14d["samples"]) != 2 or hm_14d["samples"][0]["batteryLevel"] != 91:
        bound_errs.append(f"14d exact boundary failed: {hm_14d}")

    # Nighttime boundaries: 00:00 TW (cross-day), 07:29:59 TW, 07:30:00 TW, <20h vs 20h, 79/80, +1/+2, rise-then-drop
    ev_n_0000, _ = run_unit_hist("2026-12-04T02:00:00Z", [
        {"batteryLevel": 79, "lastInventoryAt": "2026-12-03T16:00:00Z"},  # 2026-12-04 00:00:00 TW
        {"batteryLevel": 79, "lastInventoryAt": "2026-12-04T01:00:00Z"},
    ])
    if not ev_n_0000["nightAlert"] or ev_n_0000["nightDateTw"] != "2026-12-04":
        bound_errs.append(f"night 00:00 TW / 79% / cross-day failed: {ev_n_0000}")

    ev_n_0729, _ = run_unit_hist("2026-12-04T02:00:00Z", [
        {"batteryLevel": 70, "lastInventoryAt": "2026-12-03T23:29:59Z"},  # 07:29:59 TW
        {"batteryLevel": 70, "lastInventoryAt": "2026-12-04T01:00:00Z"},
    ])
    ev_n_0730, _ = run_unit_hist("2026-12-04T02:00:00Z", [
        {"batteryLevel": 70, "lastInventoryAt": "2026-12-03T23:30:00Z"},  # 07:30:00 TW excluded
        {"batteryLevel": 70, "lastInventoryAt": "2026-12-04T01:00:00Z"},
    ])
    if not ev_n_0729["nightAlert"] or ev_n_0730["nightAlert"]:
        bound_errs.append("night 07:29:59 vs 07:30:00 TW boundary failed")

    ev_n_1959, _ = run_unit_hist("2026-12-03T15:00:00Z", [
        {"batteryLevel": 60, "lastInventoryAt": "2026-12-02T19:00:01Z"},  # 03:00:01 TW, 19h59m59s before ref
        {"batteryLevel": 60, "lastInventoryAt": "2026-12-03T06:00:00Z"},  # 14:00:00 TW (daytime)
    ])
    ev_n_2000, _ = run_unit_hist("2026-12-03T15:00:00Z", [
        {"batteryLevel": 60, "lastInventoryAt": "2026-12-02T19:00:00Z"},  # 03:00:00 TW, exact 20h excluded
        {"batteryLevel": 60, "lastInventoryAt": "2026-12-03T06:00:00Z"},  # 14:00:00 TW (daytime)
    ])
    if not ev_n_1959["nightAlert"] or ev_n_2000["nightAlert"]:
        bound_errs.append("night strict <20h vs exact 20h boundary failed")

    # Rise then drop: 30->32->30 clears; 30->31->30 triggers; 35->30->32 clears
    ev_rtd_clear, _ = run_unit_hist("2026-12-04T02:00:00Z", [
        {"batteryLevel": 30, "lastInventoryAt": "2026-12-03T22:30:00Z"},
        {"batteryLevel": 32, "lastInventoryAt": "2026-12-04T00:00:00Z"},
        {"batteryLevel": 30, "lastInventoryAt": "2026-12-04T01:00:00Z"},
    ])
    ev_rtd_keep, _ = run_unit_hist("2026-12-04T02:00:00Z", [
        {"batteryLevel": 30, "lastInventoryAt": "2026-12-03T22:30:00Z"},
        {"batteryLevel": 31, "lastInventoryAt": "2026-12-04T00:00:00Z"},
        {"batteryLevel": 30, "lastInventoryAt": "2026-12-04T01:00:00Z"},
    ])
    ev_dtr_clear, _ = run_unit_hist("2026-12-04T02:00:00Z", [
        {"batteryLevel": 35, "lastInventoryAt": "2026-12-03T22:30:00Z"},
        {"batteryLevel": 30, "lastInventoryAt": "2026-12-04T00:00:00Z"},
        {"batteryLevel": 32, "lastInventoryAt": "2026-12-04T01:00:00Z"},
    ])
    if ev_rtd_clear["nightAlert"] or not ev_rtd_keep["nightAlert"] or ev_dtr_clear["nightAlert"]:
        bound_errs.append("night rise-then-drop / drop-then-rise boundary failed")

    # Continuous low: 1h59m59s vs 2h, most recent >=2h sample, +2 vs +3, 50 excluded
    ev_c_159, _ = run_unit_hist("2026-12-04T02:00:00Z", [
        {"batteryLevel": 40, "lastInventoryAt": "2026-12-04T00:00:01Z"},
        {"batteryLevel": 40, "lastInventoryAt": "2026-12-04T02:00:00Z"},
    ])
    ev_c_200, _ = run_unit_hist("2026-12-04T02:00:00Z", [
        {"batteryLevel": 40, "lastInventoryAt": "2026-12-04T00:00:00Z"},
        {"batteryLevel": 42, "lastInventoryAt": "2026-12-04T02:00:00Z"},
    ])
    ev_c_recent, _ = run_unit_hist("2026-12-04T02:00:00Z", [
        {"batteryLevel": 20, "lastInventoryAt": "2026-12-03T22:00:00Z"},
        {"batteryLevel": 42, "lastInventoryAt": "2026-12-03T23:30:00Z"},  # most recent >=2h earlier
        {"batteryLevel": 30, "lastInventoryAt": "2026-12-04T00:30:00Z"},  # <2h ignored
        {"batteryLevel": 45, "lastInventoryAt": "2026-12-04T02:00:00Z"},  # 45 > 42+2 -> clears!
    ])
    ev_c_50, _ = run_unit_hist("2026-12-04T02:00:00Z", [
        {"batteryLevel": 49, "lastInventoryAt": "2026-12-04T00:00:00Z"},
        {"batteryLevel": 50, "lastInventoryAt": "2026-12-04T02:00:00Z"},
    ])
    if ev_c_159["continuousLowAlert"] or not ev_c_200["continuousLowAlert"] or ev_c_recent["continuousLowAlert"] or ev_c_50["continuousLowAlert"]:
        bound_errs.append("continuous low 1h59m59s/2h/most-recent/+2/50 boundary failed")

    record(
        "Boundary checks (tiers, 72h, 14d/80, night 00:00/07:30/<20h/rise-drop, continuous 2h/recent/+2/50)",
        len(bound_errs) == 0,
        "All 20+ explicit fixed-expected boundary assertions passed" if not bound_errs else "; ".join(bound_errs),
    )

    # 3. Isolated history fixture positive & negative scenarios
    scen = history_fixture["isolatedHistoryScenarios"]
    hist_map = sanitize_history(scen["records"], devices_by_id, kind_by_group, ref_ms)
    scen_evals = {
        d["deviceId"]: evaluate_device(
            d, kind_by_group[d["groupId"]], ref_ms, hist_map.get(d["deviceId"])
        )
        for d in source_data["devices"]
        if d["groupId"] == "cart-1"
    }

    scen_errs = []
    # Check retention cap (MOCK-STU-001 had 82 total incl >14d and duplicate -> capped to <=80)
    stu001 = hist_map.get("MOCK-STU-001", {})
    if len(stu001.get("samples", [])) != 80:
        scen_errs.append(f"MOCK-STU-001 retained samples={len(stu001.get('samples', []))} != 80")

    # Verify each injected device evaluates cleanly without error and produces expected alerts
    # Check multi-flag coexistence (002/003/007) and ok/clearing cases (001/008/009/010)
    if scen_evals["MOCK-STU-001"]["nightAlert"] or scen_evals["MOCK-STU-001"]["continuousLowAlert"]:
        scen_errs.append("MOCK-STU-001 (100%) should have no night/continuous alerts")
    if not scen_evals["MOCK-STU-002"]["needsCheck"] or scen_evals["MOCK-STU-002"]["batteryTier"] != "critical":
        scen_errs.append(f"MOCK-STU-002 unexpected eval: {scen_evals['MOCK-STU-002']}")
    if not (scen_evals["MOCK-STU-002"]["nightAlert"] and scen_evals["MOCK-STU-002"]["continuousLowAlert"]):
        scen_errs.append(f"MOCK-STU-002 expected multi-flag night+continuous: {scen_evals['MOCK-STU-002']}")
    if not scen_evals["MOCK-STU-003"]["continuousLowAlert"]:
        scen_errs.append(f"MOCK-STU-003 expected continuousLowAlert: {scen_evals['MOCK-STU-003']}")
    if scen_evals["MOCK-STU-007"]["nightAlert"] or scen_evals["MOCK-STU-007"]["continuousLowAlert"] or not scen_evals["MOCK-STU-007"]["needsCheck"]:
        scen_errs.append(f"MOCK-STU-007 (80% clears night, +3% clears continuous, low=35% needsCheck) unexpected: {scen_evals['MOCK-STU-007']}")
    if scen_evals["MOCK-STU-008"]["nightAlert"] or scen_evals["MOCK-STU-008"]["continuousLowAlert"]:
        scen_errs.append(f"MOCK-STU-008 (+2% night recovery) should clear: {scen_evals['MOCK-STU-008']}")
    if not scen_evals["MOCK-STU-009"]["nightAlert"] or not scen_evals["MOCK-STU-009"]["needsCheck"]:
        scen_errs.append(f"MOCK-STU-009 (+1% night) should trigger nightAlert & needsCheck: {scen_evals['MOCK-STU-009']}")
    if scen_evals["MOCK-STU-010"]["nightAlert"]:
        scen_errs.append(f"MOCK-STU-010 (07:30 TW excluded) should not trigger nightAlert: {scen_evals['MOCK-STU-010']}")
    if scen_evals["MOCK-STU-012"]["historyStatus"] != "unavailable":
        scen_errs.append(f"MOCK-STU-012 (conflict inside isolatedHistoryScenarios) should be unavailable: {scen_evals['MOCK-STU-012']}")

    # Negative edge cases
    for neg_case in history_fixture["negativeEdgeCases"]:
        neg_map = sanitize_history(neg_case["records"], devices_by_id, kind_by_group, ref_ms)
        for rec in neg_case["records"]:
            did = rec["deviceId"]
            if neg_map.get(did, {}).get("status") != "unavailable":
                scen_errs.append(f"negative case {neg_case['caseId']} ({did}) status={neg_map.get(did)} != unavailable")

    record(
        "Isolated history fixture scenarios (positive + negative edge cases)",
        len(scen_errs) == 0,
        "14d/80-cap, 00:00-07:30/<20h/+2%/80% night, 2h/+2%/50% continuous, multi-flag & negative cases verified"
        if not scen_errs
        else "; ".join(scen_errs),
    )

    # 4. Security & doc checks
    sec_errs = []
    for label, pat in DANGEROUS_JS_PATTERNS:
        if pat.search(alerts_js_text):
            sec_errs.append(f"alerts.js matched '{label}'")
    if EXTERNAL_URL_PATTERN.search(alerts_js_text):
        sec_errs.append("alerts.js contains external URL")
    if SECRET_PATTERN.search(alerts_js_text) or SECRET_PATTERN.search(history_fixture_path.read_text(encoding="utf-8")):
        sec_errs.append("secret/Jamf pattern matched")
    if "Object.freeze" not in alerts_js_text:
        sec_errs.append("alerts.js must freeze exported KLES_ALERTS_ENGINE")
    for tok in ("電量危險", "電量偏低", "≥50%", "很久沒回報", "資料待確認", "半夜沒充飽", "連續低電量", "待檢查"):
        if tok not in alerts_doc_text:
            sec_errs.append(f"docs/alerts-ui.md missing '{tok}'")

    record(
        "Alerts module security, freeze & documentation checks",
        len(sec_errs) == 0,
        "0 unsafe sinks, 0 external URLs, 0 secrets, Object.freeze present, docs/alerts-ui.md complete"
        if not sec_errs
        else "; ".join(sec_errs),
    )

    return results, {"student": student_sum, "admin": admin_sum}


def main():
    parser = argparse.ArgumentParser(description="Validate KLES iPad Monitor 05-04B alerts logic offline.")
    parser.add_argument("--print-expected-json", action="store_true")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    results, summary = run_validation(repo_root)
    passed_count = sum(1 for r in results if r["passed"])
    total_count = len(results)

    print(f"KLES iPad Monitor 05-04B Alerts Validation ({passed_count}/{total_count} checks passed)")
    print("-" * 72)
    for r in results:
        status = "PASS" if r["passed"] else "FAIL"
        print(f"[{status}] {r['name']}: {r['detail']}")

    if args.print_expected_json and summary is not None:
        print("EXPECTED_ALERTS_JSON_BEGIN")
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        print("EXPECTED_ALERTS_JSON_END")

    return 0 if passed_count == total_count else 1


if __name__ == "__main__":
    raise SystemExit(main())
