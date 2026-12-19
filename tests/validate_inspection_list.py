#!/usr/bin/env python3
"""Offline read-only validator for KLES iPad Monitor V1 TEST inspection lists (Step 05-05A).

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
SHELF_SLOTS = 16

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
    ("localStorage", re.compile(r"\blocalStorage\b")),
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


def format_tw_time(ts_ms):
    dt = datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc).astimezone(TZ_TW)
    return dt.strftime("%Y-%m-%d %H:%M:%S（UTC+8）")


def compute_expected_inspection_lists(source_data, history_records=None):
    ref_ms = parse_iso_utc_ms(source_data["referenceTime"])
    cart_groups = [g for g in source_data["groups"] if g["kind"] == "cart"]
    devices_by_group = {g["groupId"]: [] for g in cart_groups}
    for d in source_data["devices"]:
        if d["groupId"] in devices_by_group:
            devices_by_group[d["groupId"]].append(d)

    # Optional independent history evaluation via validate_alerts helper if supplied
    hist_eval_map = {}
    if history_records is not None:
        import validate_alerts
        kind_by_group = {g["groupId"]: g["kind"] for g in source_data["groups"]}
        devices_by_id = {d["deviceId"]: d for d in source_data["devices"]}
        hmap = validate_alerts.sanitize_history(history_records, devices_by_id, kind_by_group, ref_ms)
        for d in source_data["devices"]:
            if kind_by_group[d["groupId"]] == "cart":
                hist_eval_map[d["deviceId"]] = validate_alerts.evaluate_device(
                    d, "cart", ref_ms, hmap.get(d["deviceId"])
                )

    needs_check = []
    data_confirm = []

    for g in cart_groups:
        sorted_devs = sorted(devices_by_group[g["groupId"]], key=lambda x: int(x["studentNumber"]))
        for idx, dev in enumerate(sorted_devs, 1):
            batt = dev["batteryLevel"]
            ts_str = dev["lastInventoryAt"]
            ts_ms = parse_iso_utc_ms(ts_str)
            is_no_report = ts_str is None or ts_ms is None
            is_unknown = not (type(batt) is int and 0 <= batt <= 100)
            is_stale = (not is_no_report) and ((ref_ms - ts_ms) > STALE_THRESHOLD_MS)
            is_confirm = is_no_report or is_unknown or is_stale

            he = hist_eval_map.get(dev["deviceId"])
            night_alert = bool(he and he["nightAlert"])
            cont_alert = bool(he and he["continuousLowAlert"])
            is_tier_check = (not is_confirm) and (batt <= 49)
            is_check = (not is_confirm) and (is_tier_check or night_alert or cont_alert)

            slot_label = f"上層第 {idx} 格" if idx <= SHELF_SLOTS else f"下層第 {idx} 格"
            batt_text = "未知" if is_unknown else f"{batt}%"
            time_text = "無回報" if is_no_report else format_tw_time(ts_ms)

            reasons = []
            if is_check:
                if batt <= 19:
                    reasons.append("電量危險（0–19%）")
                elif batt <= 49:
                    reasons.append("電量偏低（20–49%）")
                if night_alert:
                    reasons.append(f"半夜沒充飽（{he['nightDateTw']}）")
                if cont_alert:
                    reasons.append("連續低電量")
            elif is_confirm:
                if is_no_report:
                    reasons.append("無回報")
                elif is_unknown:
                    reasons.append("未知電量")
                if is_stale:
                    reasons.append("很久沒回報（舊資料）")

            item = {
                "groupId": g["groupId"],
                "groupLabel": g["label"],
                "studentNumber": dev["studentNumber"],
                "slotIndex": idx,
                "slotLabel": slot_label,
                "batteryText": batt_text,
                "timeText": time_text,
                "reasons": reasons,
            }
            if is_check:
                needs_check.append(item)
            elif is_confirm:
                data_confirm.append(item)

    return needs_check, data_confirm


def run_validation(repo_root: Path):
    results = []

    def record(name, passed, detail):
        results.append({"name": name, "passed": passed, "detail": detail})

    devices_path = repo_root / "data" / "mock" / "devices.json"
    history_path = repo_root / "tests" / "fixtures" / "alert-history.json"
    index_html_path = repo_root / "public" / "overview-bedb6a0e216ea48a.html"
    app_css_path = repo_root / "public" / "assets" / "css" / "app.css"
    app_js_path = repo_root / "public" / "assets" / "js" / "app.js"
    overview_doc_path = repo_root / "docs" / "overview-ui.md"
    cart_doc_path = repo_root / "docs" / "cart-detail-ui.md"
    insp_doc_path = repo_root / "docs" / "inspection-list-ui.md"

    source_data = json.loads(devices_path.read_text(encoding="utf-8"))
    history_data = json.loads(history_path.read_text(encoding="utf-8"))

    # 1. Independent baseline 21/21 & per-cart 3/3 exact parity
    needs_check, data_confirm = compute_expected_inspection_lists(source_data)
    expected_check_by_cart = {
        "cart-1": ["002", "003", "007"],
        "cart-2": ["031", "032", "036"],
        "cart-3": ["060", "061", "065"],
        "cart-4": ["089", "090", "094"],
        "cart-5": ["118", "119", "123"],
        "cart-6": ["147", "148", "152"],
        "cart-7": ["176", "177", "181"],
    }
    expected_confirm_by_cart = {
        "cart-1": ["004", "005", "006"],
        "cart-2": ["033", "034", "035"],
        "cart-3": ["062", "063", "064"],
        "cart-4": ["091", "092", "093"],
        "cart-5": ["120", "121", "122"],
        "cart-6": ["149", "150", "151"],
        "cart-7": ["178", "179", "180"],
    }

    calc_errs = []
    if len(needs_check) != 21 or len(data_confirm) != 21:
        calc_errs.append(f"counts=({len(needs_check)}, {len(data_confirm)}) != (21, 21)")
    for cid in expected_check_by_cart:
        c_nums = [x["studentNumber"] for x in needs_check if x["groupId"] == cid]
        c_slots = [x["slotIndex"] for x in needs_check if x["groupId"] == cid]
        d_nums = [x["studentNumber"] for x in data_confirm if x["groupId"] == cid]
        d_slots = [x["slotIndex"] for x in data_confirm if x["groupId"] == cid]
        if c_nums != expected_check_by_cart[cid] or c_slots != [2, 3, 7]:
            calc_errs.append(f"{cid} check mismatch: {c_nums} slots={c_slots}")
        if d_nums != expected_confirm_by_cart[cid] or d_slots != [4, 5, 6]:
            calc_errs.append(f"{cid} confirm mismatch: {d_nums} slots={d_slots}")
    if any(x["groupId"] == "admin" for x in needs_check + data_confirm):
        calc_errs.append("admin device leaked into inspection lists")
    # Check 0% preserved & null -> 未知/無回報
    if not all(x["batteryText"] == "0%" for x in needs_check if x["slotIndex"] == 2):
        calc_errs.append("0% battery not preserved on slot 2")
    if not all(x["batteryText"] == "未知" for x in data_confirm if x["slotIndex"] in (4, 6)):
        calc_errs.append("null battery not displayed as 未知 on slots 4/6")
    if not all(x["timeText"] == "無回報" for x in data_confirm if x["slotIndex"] == 6):
        calc_errs.append("null time not displayed as 無回報 on slot 6")

    record(
        "Independent 21/21 & per-cart 3/3 exact studentNumbers, slots, 0/null & admin exclusion",
        len(calc_errs) == 0,
        "All 7 carts check=[2,3,7] & confirm=[4,5,6], 0% preserved, null->未知/無回報, 0 admin"
        if not calc_errs
        else "; ".join(calc_errs),
    )

    # 2. Isolated history fixture expectation (cart-1 -> 4 needsCheck: 002,003,007,009)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    h_check, h_confirm = compute_expected_inspection_lists(
        source_data, history_data["isolatedHistoryScenarios"]["records"]
    )
    cart1_h_check = [x for x in h_check if x["groupId"] == "cart-1"]
    cart1_h_nums = [x["studentNumber"] for x in cart1_h_check]
    hist_errs = []
    if cart1_h_nums != ["002", "003", "007", "009"]:
        hist_errs.append(f"cart-1 history check={cart1_h_nums} != ['002','003','007','009']")
    if len(h_check) != 22:
        hist_errs.append(f"total history check={len(h_check)} != 22")
    if len([x for x in h_confirm if x["groupId"] == "cart-1"]) != 3:
        hist_errs.append("cart-1 confirm changed under history injection")
    record(
        "Isolated history fixture expectation (cart-1=002,003,007,009 deduplicated)",
        len(hist_errs) == 0,
        "cart-1 check=['002','003','007','009'] (002 single row w/ multi-flags), confirm=3"
        if not hist_errs
        else "; ".join(hist_errs),
    )

    # 3. HTML/CSS/JS security & structure checks
    html_text = index_html_path.read_text(encoding="utf-8")
    css_text = app_css_path.read_text(encoding="utf-8")
    js_text = app_js_path.read_text(encoding="utf-8")
    sec_errs = []
    if 'id="overview-inspection-details" class="inspection-details">' not in html_text:
        sec_errs.append("overview-inspection-details must default collapsed (no open attr)")
    if 'id="detail-inspection-details" class="inspection-details" open>' not in html_text:
        sec_errs.append("detail-inspection-details must default expanded (open attr)")
    for label, pat in DANGEROUS_JS_PATTERNS:
        if pat.search(js_text):
            sec_errs.append(f"app.js matched forbidden pattern '{label}'")
    if ".inspection-row" not in css_text or "repeat(2, minmax(0, 1fr))" not in css_text:
        sec_errs.append("missing responsive mobile inspection-row CSS")
    for p in (index_html_path, app_css_path, app_js_path, overview_doc_path, cart_doc_path, insp_doc_path):
        if SECRET_PATTERN.search(p.read_text(encoding="utf-8")):
            sec_errs.append(f"secret/Jamf pattern matched in {p.relative_to(repo_root)}")
    record(
        "HTML/CSS/JS structure, safe DOM APIs, zero localStorage & zero secrets",
        len(sec_errs) == 0,
        "Native <details> collapsed/open, 0 unsafe sinks/localStorage/secrets, mobile CSS verified"
        if not sec_errs
        else "; ".join(sec_errs),
    )

    # 4. Documentation completeness
    doc_text = insp_doc_path.read_text(encoding="utf-8")
    doc_errs = []
    for tok in ("互斥", "實體槽位", "歷史資料不足", "目前可判定資料無待檢查項目", "05-05B", "390px", "行政專用"):
        if tok not in doc_text:
            doc_errs.append(f"docs/inspection-list-ui.md missing '{tok}'")
    if "05-05A" not in overview_doc_path.read_text(encoding="utf-8"):
        doc_errs.append("docs/overview-ui.md missing 05-05A section")
    if "05-05A" not in cart_doc_path.read_text(encoding="utf-8"):
        doc_errs.append("docs/cart-detail-ui.md missing 05-05A section")
    record(
        "Documentation updated (inspection-list-ui.md, overview-ui.md, cart-detail-ui.md)",
        len(doc_errs) == 0,
        "All required 05-05A rules & future scope boundaries documented"
        if not doc_errs
        else "; ".join(doc_errs),
    )

    return results


def main():
    parser = argparse.ArgumentParser(description="Validate KLES iPad Monitor 05-05A inspection lists offline.")
    parser.parse_args()
    repo_root = Path(__file__).resolve().parent.parent
    results = run_validation(repo_root)
    passed = sum(1 for r in results if r["passed"])
    total = len(results)
    print(f"KLES iPad Monitor 05-05A Inspection List Validation ({passed}/{total} checks passed)")
    print("-" * 72)
    for r in results:
        status = "PASS" if r["passed"] else "FAIL"
        print(f"[{status}] {r['name']}: {r['detail']}")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
