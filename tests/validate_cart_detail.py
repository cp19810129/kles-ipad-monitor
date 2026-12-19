#!/usr/bin/env python3
"""Offline read-only validator for KLES iPad Monitor V1 TEST 7-cart detail UI (Step 05-02).

Uses Python standard library only. Performs zero network requests, does not modify
project files, and suppresses __pycache__ bytecode generation.

NOTE: This script verifies static data parity, independent per-cart expected device
lists/slots/states/timestamps, asset & route-security boundaries, and file-scope integrity.
It does NOT replace real Chrome file:// DOM verification.
"""

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.dont_write_bytecode = True

ALLOWED_CART_IDS = (
    "cart-1",
    "cart-2",
    "cart-3",
    "cart-4",
    "cart-5",
    "cart-6",
    "cart-7",
)

EXPECTED_CART_COUNTS = {
    "cart-1": 29,
    "cart-2": 29,
    "cart-3": 29,
    "cart-4": 29,
    "cart-5": 29,
    "cart-6": 29,
    "cart-7": 28,
}

SHELF_SLOTS = 16

BEGIN_MARKER = "/* BEGIN_DEVICES_JSON */\n"
END_MARKER = "\n  /* END_DEVICES_JSON */;"

SECRET_PATTERN = re.compile(
    r"gh[pousr]_[A-Za-z0-9_]{20,}"
    r"|github_pat_[A-Za-z0-9_]{20,}"
    r"|BEGIN (RSA |EC |OPENSSH |DSA )?PRIVATE KEY"
    r"|AKIA[0-9A-Z]{16}"
    r"|Bearer\s+[A-Za-z0-9._-]{20,}"
    r"|\.jamfcloud\.com"
)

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
)


def format_tw_time(iso_utc):
    dt_utc = datetime.strptime(iso_utc, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    dt_tw = dt_utc.astimezone(timezone(timedelta(hours=8)))
    return dt_tw.strftime("%Y-%m-%d %H:%M:%S（UTC+8）")


def format_tw_time_compact(iso_utc):
    dt_utc = datetime.strptime(iso_utc, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    dt_tw = dt_utc.astimezone(timezone(timedelta(hours=8)))
    return dt_tw.strftime("%Y-%m-%d\n%H:%M:%S")


def classify_slot_state(batt, ts):
    if batt is None or ts is None:
        return ("unreported" if ts is None else "unknown"), ("無回報" if ts is None else "未知")
    if batt < 20:
        return "critical", "電量危險"
    if batt < 50:
        return "low", "電量偏低"
    return "ok", "≥50%"


def compute_expected_carts(source_data):
    groups_by_id = {g["groupId"]: g for g in source_data["groups"]}
    devices = source_data["devices"]
    ref_tw = format_tw_time(source_data["referenceTime"])

    carts = {}
    total_student_devices = 0
    for cid in ALLOWED_CART_IDS:
        grp = groups_by_id[cid]
        c_devs = sorted(
            (d for d in devices if d["groupId"] == cid),
            key=lambda d: int(d["studentNumber"]),
        )
        valid_levels = [d["batteryLevel"] for d in c_devs if d["batteryLevel"] is not None]
        valid_count = len(valid_levels)
        unknown_count = sum(1 for d in c_devs if d["batteryLevel"] is None)
        no_time_count = sum(1 for d in c_devs if d["lastInventoryAt"] is None)
        zero_count = sum(1 for d in c_devs if d["batteryLevel"] == 0)
        avg_text = f"{(sum(valid_levels) / valid_count):.1f}%" if valid_count > 0 else "無資料"

        expected_devices = []
        for d in c_devs:
            batt = d["batteryLevel"]
            ts = d["lastInventoryAt"]
            slot_state, status_tag = classify_slot_state(batt, ts)
            expected_devices.append(
                {
                    "studentNumber": d["studentNumber"],
                    "slotState": slot_state,
                    "statusTag": status_tag,
                    "batteryLevel": batt,
                    "batteryText": f"{batt}%" if batt is not None else "未知",
                    "lastInventoryAtUtc": ts,
                    "lastInventoryAtCompact": format_tw_time_compact(ts) if ts is not None else "無回報",
                }
            )

        total_student_devices += len(c_devs)
        upper_count = min(SHELF_SLOTS, len(c_devs))
        lower_count = max(0, len(c_devs) - SHELF_SLOTS)
        carts[cid] = {
            "groupId": cid,
            "label": grp["label"],
            "color": grp["color"].upper(),
            "deviceCount": len(c_devs),
            "upperDeviceCount": upper_count,
            "lowerDeviceCount": lower_count,
            "lowerEmptyCount": SHELF_SLOTS - lower_count,
            "studentRange": f"學生編號：{c_devs[0]['studentNumber']}–{c_devs[-1]['studentNumber']}",
            "averageText": avg_text,
            "validBatteryCount": valid_count,
            "unknownBatteryCount": unknown_count,
            "noReportTimeCount": no_time_count,
            "zeroBatteryCount": zero_count,
            "devices": expected_devices,
        }

    return {
        "referenceTimeUtc": source_data["referenceTime"],
        "referenceTimeTw": ref_tw,
        "shelfSlots": SHELF_SLOTS,
        "totalStudentDevices": total_student_devices,
        "carts": carts,
    }


def run_validation(repo_root):
    results = []

    def record(name, passed, detail):
        results.append((name, bool(passed), detail))

    src_json_path = repo_root / "data" / "mock" / "devices.json"
    mock_js_path = repo_root / "public" / "assets" / "js" / "mock-devices.js"
    index_html_path = repo_root / "public" / "overview-bedb6a0e216ea48a.html"
    app_css_path = repo_root / "public" / "assets" / "css" / "app.css"
    app_js_path = repo_root / "public" / "assets" / "js" / "app.js"
    overview_doc_path = repo_root / "docs" / "overview-ui.md"
    detail_doc_path = repo_root / "docs" / "cart-detail-ui.md"
    self_path = Path(__file__).resolve()

    target_files = [
        index_html_path,
        app_css_path,
        app_js_path,
        overview_doc_path,
        detail_doc_path,
        self_path,
    ]

    # 1. File existence & UTF-8 LF check
    lf_errs = []
    texts = {}
    for p in target_files:
        if not p.is_file():
            lf_errs.append(f"missing {p.relative_to(repo_root)}")
            continue
        raw = p.read_bytes()
        if raw.startswith(b"\xef\xbb\xbf") or b"\r" in raw or not raw.endswith(b"\n"):
            lf_errs.append(f"non-UTF8-LF formatting in {p.relative_to(repo_root)}")
            continue
        texts[p] = raw.decode("utf-8")

    record(
        "Step 05-02 target files exist in UTF-8 LF",
        len(lf_errs) == 0,
        "All 6 Step 05-02 modified/added files exist in UTF-8 (no BOM) with LF and trailing newline"
        if not lf_errs
        else "; ".join(lf_errs),
    )
    if lf_errs:
        return results, None

    # 2. Source JSON & mock-devices.js parity
    src_text = src_json_path.read_text(encoding="utf-8")
    source_data = json.loads(src_text)
    mock_js_text = mock_js_path.read_text(encoding="utf-8")
    s_idx = mock_js_text.find(BEGIN_MARKER)
    e_idx = mock_js_text.find(END_MARKER, s_idx + len(BEGIN_MARKER)) if s_idx != -1 else -1
    parity_ok = s_idx != -1 and e_idx != -1 and (mock_js_text[s_idx + len(BEGIN_MARKER):e_idx] + "\n") == src_text
    record(
        "mock-devices.js unchanged parity with devices.json",
        parity_ok,
        "mock-devices.js embedded payload matches data/mock/devices.json byte-for-byte"
        if parity_ok
        else "mock-devices.js parity mismatch",
    )

    # 3. Independent per-cart expected device calculations & 16-slot shelf breakdown
    expected = compute_expected_carts(source_data)
    calc_errs = []
    if expected["totalStudentDevices"] != 202:
        calc_errs.append(f"expected 202 student devices, got {expected['totalStudentDevices']}")
    seen_nums = []
    for cid in ALLOWED_CART_IDS:
        c = expected["carts"][cid]
        if c["deviceCount"] != EXPECTED_CART_COUNTS[cid]:
            calc_errs.append(f"{cid} count={c['deviceCount']} != {EXPECTED_CART_COUNTS[cid]}")
        if c["upperDeviceCount"] != 16 or c["lowerDeviceCount"] + c["lowerEmptyCount"] != 16:
            calc_errs.append(f"{cid} shelf slot count mismatch")
        nums = [d["studentNumber"] for d in c["devices"]]
        if nums != sorted(nums, key=lambda x: int(x)):
            calc_errs.append(f"{cid} not sorted ascending")
        seen_nums.extend(nums)
    if seen_nums != [f"{n:03d}" for n in range(1, 203)]:
        calc_errs.append("student numbers across 7 carts are not exact contiguous 001..202")
    record(
        "Independent 7-cart expected slots, states & Taiwan timestamps",
        len(calc_errs) == 0,
        "202 student devices across 7x32-slot shelves (16 upper + 16 lower w/ empty slots), 3-state classification computed"
        if not calc_errs
        else "; ".join(calc_errs),
    )

    # 4. Route whitelist, 16-slot shelf & battery SVG icon security boundaries
    html_text = texts[index_html_path]
    css_text = texts[app_css_path]
    app_js_text = texts[app_js_path]
    sec_errs = []

    for cid in ALLOWED_CART_IDS:
        if f"'{cid}'" not in app_js_text:
            sec_errs.append(f"missing whitelist cart '{cid}' in app.js")
    if "ALLOWED_CART_ROUTES" not in app_js_text or "resolveRoute" not in app_js_text:
        sec_errs.append("missing whitelist route resolver in app.js")
    if 'href="./overview-bedb6a0e216ea48a.html"' not in html_text:
        sec_errs.append("missing relative back link ./overview-bedb6a0e216ea48a.html in public/overview-bedb6a0e216ea48a.html")
    # Step 05-03: admin entry enabled via ?view=admin while ?cart=admin remains rejected
    if "?view=admin" not in app_js_text or "cartId === 'admin'" not in app_js_text:
        sec_errs.append("admin ?view=admin route or ?cart=admin rejection missing in app.js")
    if "repeat(16, minmax(0, 1fr))" not in css_text:
        sec_errs.append("missing 16-column shelf grid in app.css")
    if "createBatteryIconSvg" not in app_js_text or "createElementNS" not in app_js_text:
        sec_errs.append("missing safe createElementNS SVG battery icon in app.js")

    for label, pat in DANGEROUS_JS_PATTERNS:
        if pat.search(app_js_text):
            sec_errs.append(f"app.js matched forbidden sink '{label}'")

    for p in target_files:
        if p == self_path:
            continue
        if SECRET_PATTERN.search(texts[p]):
            sec_errs.append(f"secret/Jamf pattern matched in {p.relative_to(repo_root)}")

    record(
        "Route whitelist, 16-slot shelves, SVG icon & DOM/secret security",
        len(sec_errs) == 0,
        "Whitelist cart-1..cart-7, 16-col shelves, SVG battery icon via createElementNS, 0 unsafe sinks/secrets"
        if not sec_errs
        else "; ".join(sec_errs),
    )

    # 5. Documentation coverage
    detail_doc_text = texts[detail_doc_path]
    doc_errs = []
    for req in ("?cart=cart-1", "返回全校總覽", "16 格", "電池圖示", "未知", "無回報", "非即時", "不代表未來正式 QR Code"):
        if req not in detail_doc_text:
            doc_errs.append(f"docs/cart-detail-ui.md missing '{req}'")
    if "05-02" not in texts[overview_doc_path]:
        doc_errs.append("docs/overview-ui.md missing 05-02 navigation update")

    record(
        "Documentation updated (overview-ui.md & cart-detail-ui.md)",
        len(doc_errs) == 0,
        "All required 16-slot shelf, battery icon, state semantics, and visual-review topics documented"
        if not doc_errs
        else "; ".join(doc_errs),
    )

    return results, expected


def main(argv=None):
    repo_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(
        description="Offline read-only validator for V1 TEST 7-cart detail UI (Step 05-02)"
    )
    parser.add_argument(
        "--print-expected-json",
        action="store_true",
        help="Print independently calculated expected 7-cart data as JSON",
    )
    args = parser.parse_args(argv)

    results, expected = run_validation(repo_root)

    pass_count = 0
    fail_count = 0
    for name, passed, detail in results:
        if passed:
            pass_count += 1
            print(f"[PASS] {name}: {detail}")
        else:
            fail_count += 1
            print(f"[FAIL] {name}: {detail}")

    print(
        f"SUMMARY: PASS={pass_count}, FAIL={fail_count} "
        "(Note: static/data/calculation validator only; real Chrome file:// DOM verification is separate)"
    )

    if args.print_expected_json and expected is not None:
        print("EXPECTED_CARTS_JSON_BEGIN")
        print(json.dumps(expected, ensure_ascii=False, indent=2))
        print("EXPECTED_CARTS_JSON_END")

    return 0 if fail_count == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
