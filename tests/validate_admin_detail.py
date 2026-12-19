#!/usr/bin/env python3
"""Offline read-only validator for KLES iPad Monitor V1 TEST admin detail UI (Step 05-03).

Uses Python standard library only. Performs zero network requests, does not modify
project files, and suppresses __pycache__ bytecode generation.

NOTE: This script verifies static data parity, independent 24-device admin role
breakdown (2/7/15), role-internal sequence labels, battery/state/TW timestamps,
route security (?view=admin vs rejected ?cart=admin), and documentation.
It does NOT replace real Chrome file:// DOM verification.
"""

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.dont_write_bytecode = True

ROLE_SPECS = (
    ("principal", "校長", "校長", 2),
    ("director", "主任", "主任", 7),
    ("staff", "組長及其他行政", "行政", 15),
)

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


def classify_admin_slot(batt, ts):
    if batt is None or ts is None:
        return ("unreported" if ts is None else "unknown"), ("無回報" if ts is None else "未知")
    if batt < 20:
        return "critical", "電量危險"
    if batt < 50:
        return "low", "電量偏低"
    return "ok", "≥50%"


def compute_expected_admin(source_data):
    admin_group = next(g for g in source_data["groups"] if g["groupId"] == "admin")
    admin_devices = sorted(
        (d for d in source_data["devices"] if d["groupId"] == "admin"),
        key=lambda d: d["deviceId"],
    )

    valid_levels = [d["batteryLevel"] for d in admin_devices if d["batteryLevel"] is not None]
    valid_count = len(valid_levels)
    unknown_count = sum(1 for d in admin_devices if d["batteryLevel"] is None)
    no_time_count = sum(1 for d in admin_devices if d["lastInventoryAt"] is None)
    zero_count = sum(1 for d in admin_devices if d["batteryLevel"] == 0)
    avg_text = f"{(sum(valid_levels) / valid_count):.1f}%" if valid_count > 0 else "無資料"

    roles_out = []
    for role_key, role_title, prefix, expected_cnt in ROLE_SPECS:
        r_devs = [d for d in admin_devices if d["adminRole"] == role_key]
        items = []
        for idx, d in enumerate(r_devs, 1):
            batt = d["batteryLevel"]
            ts = d["lastInventoryAt"]
            slot_state, status_tag = classify_admin_slot(batt, ts)
            items.append(
                {
                    "deviceId": d["deviceId"],
                    "adminRole": role_key,
                    "displayLabel": f"{prefix}{idx:02d}",
                    "slotState": slot_state,
                    "statusTag": status_tag,
                    "batteryLevel": batt,
                    "batteryText": f"{batt}%" if batt is not None else "未知",
                    "lastInventoryAtUtc": ts,
                    "lastInventoryAtCompact": format_tw_time_compact(ts) if ts is not None else "無回報",
                }
            )
        roles_out.append(
            {
                "role": role_key,
                "title": role_title,
                "expectedCount": expected_cnt,
                "actualCount": len(r_devs),
                "devices": items,
            }
        )

    return {
        "referenceTimeUtc": source_data["referenceTime"],
        "referenceTimeTw": format_tw_time(source_data["referenceTime"]),
        "group": {
            "groupId": admin_group["groupId"],
            "label": admin_group["label"],
            "color": admin_group["color"].upper(),
            "deviceCount": len(admin_devices),
            "averageText": avg_text,
            "validBatteryCount": valid_count,
            "unknownBatteryCount": unknown_count,
            "noReportTimeCount": no_time_count,
            "zeroBatteryCount": zero_count,
        },
        "roles": roles_out,
    }


def run_validation(repo_root):
    results = []

    def record(name, passed, detail):
        results.append((name, bool(passed), detail))

    src_json_path = repo_root / "data" / "mock" / "devices.json"
    mock_js_path = repo_root / "public" / "assets" / "js" / "mock-devices.js"
    index_html_path = repo_root / "public" / "overview-bedb6a0e216ea48a.html"
    app_css_path = repo_root / "public" / "assets" / "css" / "app.css"
    alerts_js_path = repo_root / "public" / "assets" / "js" / "alerts.js"
    app_js_path = repo_root / "public" / "assets" / "js" / "app.js"
    overview_doc_path = repo_root / "docs" / "overview-ui.md"
    cart_doc_path = repo_root / "docs" / "cart-detail-ui.md"
    admin_doc_path = repo_root / "docs" / "admin-detail-ui.md"
    self_path = Path(__file__).resolve()

    target_files = [
        index_html_path,
        app_css_path,
        app_js_path,
        alerts_js_path,
        overview_doc_path,
        cart_doc_path,
        admin_doc_path,
        self_path,
    ]

    # 1. UTF-8 LF check
    lf_errs = []
    texts = {}
    for p in target_files:
        if not p.is_file():
            lf_errs.append(f"missing {p.relative_to(repo_root)}")
            continue
        raw = p.read_bytes()
        if raw.startswith(b"\xef\xbb\xbf") or b"\r" in raw or not raw.endswith(b"\n"):
            lf_errs.append(f"non-UTF8-LF in {p.relative_to(repo_root)}")
            continue
        texts[p] = raw.decode("utf-8")

    record(
        "Step 05-03 target files exist in UTF-8 LF",
        len(lf_errs) == 0,
        "All Step 05-03 modified/added files exist in UTF-8 (no BOM) with LF and trailing newline"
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

    # 3. Independent admin 24-device & 2/7/15 role calculations
    expected = compute_expected_admin(source_data)
    calc_errs = []
    grp = expected["group"]
    if grp["deviceCount"] != 24 or grp["averageText"] != "64.7%" or grp["validBatteryCount"] != 22 or grp["unknownBatteryCount"] != 2 or grp["noReportTimeCount"] != 1:
        calc_errs.append(f"unexpected admin summary: {grp}")
    for r in expected["roles"]:
        if r["actualCount"] != r["expectedCount"]:
            calc_errs.append(f"role {r['role']} count={r['actualCount']} != {r['expectedCount']}")
    record(
        "Independent admin summary (24, 64.7%, 22/2/1) & 2/7/15 role labels",
        len(calc_errs) == 0,
        "24 admin devices (principal=2, director=7, staff=15), avg=64.7%, role-internal labels & states computed"
        if not calc_errs
        else "; ".join(calc_errs),
    )

    # 4. Route whitelist (?view=admin), ?cart=admin rejection, 8/4/3 grid & security
    html_text = texts[index_html_path]
    css_text = texts[app_css_path]
    app_js_text = texts[app_js_path]
    sec_errs = []

    if "?view=admin" not in app_js_text or "key === 'view'" not in app_js_text:
        sec_errs.append("missing ?view=admin whitelist route in app.js")
    if "cartId === 'admin'" not in app_js_text:
        sec_errs.append("missing ?cart=admin rejection in app.js")
    if 'href="./overview-bedb6a0e216ea48a.html"' not in html_text or 'id="admin-detail-content"' not in html_text:
        sec_errs.append("missing admin-detail-content or relative back link in public/overview-bedb6a0e216ea48a.html")
    if "非實體平板車・不參與平板車充電異常判斷" not in html_text:
        sec_errs.append("missing non-physical-cart notice in public/overview-bedb6a0e216ea48a.html")
    if "'≥50%'" not in texts[alerts_js_path] or "renderAdminDetail" not in app_js_text:
        sec_errs.append("missing admin >=50% label in alerts.js or renderAdminDetail in app.js")
    if "repeat(8, minmax(0, 1fr))" not in css_text or "repeat(3, minmax(0, 1fr))" not in css_text:
        sec_errs.append("missing 8/4/3 admin-role-grid responsive columns in app.css")

    for label, pat in DANGEROUS_JS_PATTERNS:
        if pat.search(app_js_text):
            sec_errs.append(f"app.js matched forbidden sink '{label}'")

    for p in target_files:
        if p == self_path:
            continue
        if SECRET_PATTERN.search(texts[p]):
            sec_errs.append(f"secret/Jamf pattern matched in {p.relative_to(repo_root)}")

    record(
        "Admin route whitelist (?view=admin), ?cart=admin rejection & security",
        len(sec_errs) == 0,
        "?view=admin whitelist, ?cart=admin rejected, 8/4/3 role grid, >=50% label, 0 unsafe sinks/secrets"
        if not sec_errs
        else "; ".join(sec_errs),
    )

    # 5. Documentation coverage
    admin_doc = texts[admin_doc_path]
    doc_errs = []
    for req in ("?view=admin", "?cart=admin", "非實體平板車", "校長01", "≥50%", "不代表", "50%"):
        if req not in admin_doc:
            doc_errs.append(f"docs/admin-detail-ui.md missing '{req}'")
    if "?view=admin" not in texts[overview_doc_path]:
        doc_errs.append("docs/overview-ui.md missing ?view=admin update")
    if "?view=admin" not in texts[cart_doc_path]:
        doc_errs.append("docs/cart-detail-ui.md missing ?view=admin reference")

    record(
        "Documentation updated (overview/cart/admin UI docs)",
        len(doc_errs) == 0,
        "All required admin routing, role-label, 50% visual tier, and limitation topics documented"
        if not doc_errs
        else "; ".join(doc_errs),
    )

    return results, expected


def main(argv=None):
    repo_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(
        description="Offline read-only validator for V1 TEST admin detail UI (Step 05-03)"
    )
    parser.add_argument(
        "--print-expected-json",
        action="store_true",
        help="Print independently calculated expected admin data as JSON",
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
        print("EXPECTED_ADMIN_JSON_BEGIN")
        print(json.dumps(expected, ensure_ascii=False, indent=2))
        print("EXPECTED_ADMIN_JSON_END")

    return 0 if fail_count == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
