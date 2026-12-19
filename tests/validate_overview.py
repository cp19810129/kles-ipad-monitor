#!/usr/bin/env python3
"""Offline read-only validator for KLES iPad Monitor V1 TEST overview UI (Step 05-01).

Uses Python standard library only. Performs zero network requests, does not modify
project files, and suppresses __pycache__ bytecode generation.

NOTE: This script verifies static data parity, independent expected calculations,
asset references, and security boundaries. It does NOT replace real browser DOM
verification via Chrome file:// opening.
"""

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path

sys.dont_write_bytecode = True

BEGIN_MARKER = "/* BEGIN_DEVICES_JSON */\n"
END_MARKER = "\n  /* END_DEVICES_JSON */;"

EXPECTED_GROUP_ORDER = (
    "cart-1",
    "cart-2",
    "cart-3",
    "cart-4",
    "cart-5",
    "cart-6",
    "cart-7",
    "admin",
)

SECRET_PATTERN = re.compile(
    r"gh[pousr]_[A-Za-z0-9_]{20,}"
    r"|github_pat_[A-Za-z0-9_]{20,}"
    r"|BEGIN (RSA |EC |OPENSSH |DSA )?PRIVATE KEY"
    r"|AKIA[0-9A-Z]{16}"
    r"|Bearer\s+[A-Za-z0-9._-]{20,}"
    r"|\.jamfcloud\.com"
)

EXTERNAL_URL_PATTERN = re.compile(
    r"(?:https?:)?//[^\s\"'<>)]+",
    re.IGNORECASE,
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
    ("EventSource", re.compile(r"\bEventSource\b")),
    ("sendBeacon", re.compile(r"\bsendBeacon\s*\(")),
)

INLINE_EVENT_ATTR_PATTERN = re.compile(r"^on[a-z]+$", re.IGNORECASE)
CSS_IMPORT_OR_URL_PATTERN = re.compile(
    r"@import\s+[^;]+|url\(\s*['\"]?([^'\")\s]+)['\"]?\s*\)",
    re.IGNORECASE,
)


class IndexHtmlInspector(HTMLParser):
    """Parse public/overview-bedb6a0e216ea48a.html to inspect tags, resource references, and inline scripts/handlers."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stylesheets = []
        self.scripts = []
        self.inline_script_chunks = []
        self.inline_event_attrs = []
        self.ids = set()
        self.alert_ids = set()
        self._in_script = False
        self._current_script_has_src = False

    def handle_starttag(self, tag, attrs):
        attr_map = dict(attrs)
        if "id" in attr_map and attr_map["id"]:
            self.ids.add(attr_map["id"])
            if attr_map.get("role") == "alert":
                self.alert_ids.add(attr_map["id"])

        for key, _ in attrs:
            if INLINE_EVENT_ATTR_PATTERN.match(key):
                self.inline_event_attrs.append((tag, key))

        if tag == "link" and attr_map.get("rel") == "stylesheet":
            self.stylesheets.append(attr_map.get("href", ""))
        elif tag == "script":
            self._in_script = True
            src = attr_map.get("src")
            self._current_script_has_src = src is not None
            self.scripts.append(
                {
                    "src": src,
                    "defer": "defer" in attr_map,
                    "async": "async" in attr_map,
                }
            )

    def handle_endtag(self, tag):
        if tag == "script":
            self._in_script = False
            self._current_script_has_src = False

    def handle_data(self, data):
        if self._in_script and data.strip():
            self.inline_script_chunks.append(data.strip())


def sha256_bytes(data_bytes):
    return hashlib.sha256(data_bytes).hexdigest()


def format_tw_time(iso_utc):
    dt_utc = datetime.strptime(iso_utc, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    dt_tw = dt_utc.astimezone(timezone(timedelta(hours=8)))
    return dt_tw.strftime("%Y-%m-%d %H:%M:%S（UTC+8）")


def calc_battery_stats(devices):
    valid_levels = [d["batteryLevel"] for d in devices if d["batteryLevel"] is not None]
    valid_count = len(valid_levels)
    unknown_battery_count = sum(1 for d in devices if d["batteryLevel"] is None)
    no_report_time_count = sum(1 for d in devices if d["lastInventoryAt"] is None)
    overlap_count = sum(
        1 for d in devices if d["batteryLevel"] is None and d["lastInventoryAt"] is None
    )
    zero_count = sum(1 for d in devices if d["batteryLevel"] == 0)
    battery_sum = sum(valid_levels)
    avg_text = f"{(battery_sum / valid_count):.1f}%" if valid_count > 0 else "無資料"
    return {
        "deviceCount": len(devices),
        "validBatteryCount": valid_count,
        "batterySum": battery_sum,
        "averageText": avg_text,
        "unknownBatteryCount": unknown_battery_count,
        "noReportTimeCount": no_report_time_count,
        "overlapCount": overlap_count,
        "zeroBatteryCount": zero_count,
    }


def compute_expected_overview(source_data):
    groups = source_data["groups"]
    devices = source_data["devices"]
    group_kind_map = {g["groupId"]: g["kind"] for g in groups}

    cart_groups = [g for g in groups if g["kind"] == "cart"]
    student_devices = [d for d in devices if group_kind_map[d["groupId"]] == "cart"]
    admin_devices = [d for d in devices if group_kind_map[d["groupId"]] == "admin"]

    stu_nums = sorted(
        (d["studentNumber"] for d in student_devices),
        key=lambda x: int(x),
    )

    overall_stats = calc_battery_stats(devices)
    per_group = []
    for g in groups:
        gid = g["groupId"]
        g_devs = [d for d in devices if d["groupId"] == gid]
        st = calc_battery_stats(g_devs)
        entry = {
            "groupId": gid,
            "label": g["label"],
            "color": g["color"].upper(),
            "kind": g["kind"],
            **st,
        }
        if g["kind"] == "cart":
            nums = sorted((d["studentNumber"] for d in g_devs), key=lambda x: int(x))
            entry["scopeDetail"] = f"學生編號：{nums[0]}–{nums[-1]}"
        else:
            roles = {
                role: sum(1 for d in g_devs if d["adminRole"] == role)
                for role in ("principal", "director", "staff")
            }
            entry["adminRoles"] = roles
            entry["scopeDetail"] = (
                f"校長 {roles['principal']}、主任 {roles['director']}、組長及其他行政 {roles['staff']}"
            )
        per_group.append(entry)

    return {
        "referenceTimeUtc": source_data["referenceTime"],
        "referenceTimeTw": format_tw_time(source_data["referenceTime"]),
        "summary": {
            "physicalCartCount": len(cart_groups),
            "monitoringEntryCount": len(groups),
            "studentDeviceCount": len(student_devices),
            "studentRangeText": f"學生編號：{stu_nums[0]}–{stu_nums[-1]}",
            "adminDeviceCount": len(admin_devices),
            "totalDeviceCount": len(devices),
            **overall_stats,
        },
        "groups": per_group,
    }


def extract_embedded_json_from_js(js_text):
    start_idx = js_text.find(BEGIN_MARKER)
    if start_idx == -1:
        raise ValueError("Missing BEGIN_DEVICES_JSON marker in mock-devices.js")
    payload_start = start_idx + len(BEGIN_MARKER)
    end_idx = js_text.find(END_MARKER, payload_start)
    if end_idx == -1:
        raise ValueError("Missing END_DEVICES_JSON marker in mock-devices.js")
    return js_text[payload_start:end_idx]


def run_validation(repo_root):
    results = []

    def record(name, passed, detail):
        results.append((name, bool(passed), detail))

    src_json_path = repo_root / "data" / "mock" / "devices.json"
    mock_js_path = repo_root / "public" / "assets" / "js" / "mock-devices.js"
    index_html_path = repo_root / "public" / "overview-bedb6a0e216ea48a.html"
    app_css_path = repo_root / "public" / "assets" / "css" / "app.css"
    app_js_path = repo_root / "public" / "assets" / "js" / "app.js"
    doc_path = repo_root / "docs" / "overview-ui.md"
    self_path = Path(__file__).resolve()

    target_files = [
        index_html_path,
        app_css_path,
        app_js_path,
        mock_js_path,
        self_path,
        doc_path,
    ]

    # 1. File existence & UTF-8 LF check
    lf_errors = []
    file_texts = {}
    for path in target_files:
        if not path.is_file():
            lf_errors.append(f"missing {path.relative_to(repo_root)}")
            continue
        raw = path.read_bytes()
        if raw.startswith(b"\xef\xbb\xbf"):
            lf_errors.append(f"UTF-8 BOM present in {path.relative_to(repo_root)}")
        if b"\r" in raw:
            lf_errors.append(f"CRLF/CR found in {path.relative_to(repo_root)}")
        if not raw.endswith(b"\n"):
            lf_errors.append(f"missing trailing LF in {path.relative_to(repo_root)}")
        try:
            file_texts[path] = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            lf_errors.append(f"invalid UTF-8 in {path.relative_to(repo_root)}: {exc}")

    record(
        "Target files exist with UTF-8 LF encoding",
        len(lf_errors) == 0,
        "All 6 Step 05-01 files exist in UTF-8 (no BOM) with LF and trailing newline"
        if not lf_errors
        else "; ".join(lf_errors),
    )
    if lf_errors:
        return results, None

    # 2. Load source devices.json and compare against mock-devices.js
    src_json_bytes = src_json_path.read_bytes()
    src_json_sha256 = sha256_bytes(src_json_bytes)
    src_json_text = src_json_bytes.decode("utf-8")
    source_data = json.loads(src_json_text)

    mock_js_text = file_texts[mock_js_path]
    parity_errs = []
    try:
        embedded_raw = extract_embedded_json_from_js(mock_js_text)
        if embedded_raw + "\n" != src_json_text:
            parity_errs.append("embedded JSON bytes differ from data/mock/devices.json")
        embedded_data = json.loads(embedded_raw)
        if embedded_data != source_data:
            parity_errs.append("parsed JS dataset object does not deep-equal devices.json")
    except Exception as exc:
        parity_errs.append(str(exc))

    if "data/mock/devices.json" not in mock_js_text:
        parity_errs.append("missing source relative path declaration")
    if src_json_sha256 not in mock_js_text:
        parity_errs.append("missing or mismatched source JSON SHA-256 declaration")
    if "純虛構測試資料" not in mock_js_text:
        parity_errs.append("missing explicit fictional-data banner")
    if "Object.freeze" not in mock_js_text or "writable: false" not in mock_js_text:
        parity_errs.append("missing read-only deepFreeze / non-writable global exposure")

    edge_leaks = [
        d.get("deviceId")
        for d in source_data.get("devices", [])
        if str(d.get("deviceId", "")).startswith("MOCK-EDGE-")
        or d.get("mockExclusionCandidate") is True
    ]
    if edge_leaks or "MOCK-EDGE-" in mock_js_text or "mockExclusionCandidate" in mock_js_text:
        parity_errs.append("edge-case or retired exclusion candidate leaked into mock-devices.js")

    record(
        "mock-devices.js mechanical parity & read-only metadata",
        len(parity_errs) == 0,
        f"Exact byte & deep-object parity with data/mock/devices.json (SHA-256 {src_json_sha256[:12]}...), 0 edge-case leaks"
        if not parity_errs
        else "; ".join(parity_errs),
    )

    # 3. Independent calculation verification (including 0 vs null & all-null fallback)
    expected = compute_expected_overview(source_data)
    calc_errs = []
    actual_order = tuple(g["groupId"] for g in expected["groups"])
    if actual_order != EXPECTED_GROUP_ORDER:
        calc_errs.append(f"group order mismatch: {actual_order}")

    summary = expected["summary"]
    if (
        summary["physicalCartCount"] != 7
        or summary["monitoringEntryCount"] != 8
        or summary["studentDeviceCount"] != 202
        or summary["adminDeviceCount"] != 24
        or summary["totalDeviceCount"] != 226
    ):
        calc_errs.append("unexpected school-wide count breakdown")

    if summary["validBatteryCount"] + summary["unknownBatteryCount"] != summary["totalDeviceCount"]:
        calc_errs.append("valid + unknown battery counts do not sum to total")

    if summary["zeroBatteryCount"] != 8:
        calc_errs.append(f"expected 8 zero-battery samples across 8 groups, got {summary['zeroBatteryCount']}")

    # Unit check: 0% included in denominator vs null excluded; all-null yields '無資料'
    zero_vs_null = calc_battery_stats(
        [
            {"batteryLevel": 0, "lastInventoryAt": "2026-12-04T01:00:00Z"},
            {"batteryLevel": 100, "lastInventoryAt": "2026-12-04T01:00:00Z"},
            {"batteryLevel": None, "lastInventoryAt": "2026-12-04T01:00:00Z"},
            {"batteryLevel": None, "lastInventoryAt": None},
        ]
    )
    if zero_vs_null["validBatteryCount"] != 2 or zero_vs_null["averageText"] != "50.0%":
        calc_errs.append(f"0 vs null denominator check failed: {zero_vs_null}")

    all_null = calc_battery_stats(
        [
            {"batteryLevel": None, "lastInventoryAt": "2026-12-04T01:00:00Z"},
            {"batteryLevel": None, "lastInventoryAt": None},
        ]
    )
    if all_null["validBatteryCount"] != 0 or all_null["averageText"] != "無資料":
        calc_errs.append(f"all-null fallback check failed: {all_null}")

    cart3 = next(g for g in expected["groups"] if g["groupId"] == "cart-3")
    admin_grp = next(g for g in expected["groups"] if g["groupId"] == "admin")
    if cart3["deviceCount"] != 29:
        calc_errs.append(f"cart-3 expected 29 effective devices, got {cart3['deviceCount']}")
    if admin_grp["adminRoles"] != {"principal": 2, "director": 7, "staff": 15}:
        calc_errs.append(f"admin roles mismatch: {admin_grp['adminRoles']}")

    record(
        "Independent overview stats & 0/null semantics",
        len(calc_errs) == 0,
        f"Total=226 (7 carts=202 + admin=24), overall avg={summary['averageText']} "
        f"(valid={summary['validBatteryCount']}, zero={summary['zeroBatteryCount']}, "
        f"unknown={summary['unknownBatteryCount']}, noTime={summary['noReportTimeCount']}), "
        f"all-null='無資料'",
    )

    # 4. HTML structure, asset references, and public/ self-containment
    html_text = file_texts[index_html_path]
    inspector = IndexHtmlInspector()
    inspector.feed(html_text)
    html_errs = []

    if inspector.stylesheets != ["./assets/css/app.css"]:
        html_errs.append(f"unexpected stylesheets: {inspector.stylesheets}")
    expected_scripts = [
        {"src": "./assets/js/mock-devices.js", "defer": True, "async": False},
        {"src": "./assets/js/alerts.js", "defer": True, "async": False},
        {"src": "./assets/js/app.js", "defer": True, "async": False},
    ]
    if inspector.scripts != expected_scripts:
        html_errs.append(f"unexpected script order/attrs: {inspector.scripts}")
    if inspector.inline_script_chunks:
        html_errs.append("inline <script> content found in public/overview-bedb6a0e216ea48a.html")
    if inspector.inline_event_attrs:
        html_errs.append(f"inline event handler attributes found: {inspector.inline_event_attrs}")

    public_dir = (repo_root / "public").resolve()
    for rel_ref in inspector.stylesheets + [s["src"] for s in inspector.scripts if s["src"]]:
        if ".." in rel_ref or rel_ref.startswith("/"):
            html_errs.append(f"non-relative or parent-escaping asset ref: {rel_ref}")
            continue
        resolved = (public_dir / rel_ref).resolve()
        try:
            resolved.relative_to(public_dir)
        except ValueError:
            html_errs.append(f"asset escapes public/: {rel_ref}")
        if not resolved.is_file():
            html_errs.append(f"missing referenced asset: {rel_ref}")

    required_html_tokens = (
        "菓林國小平板車電量監控系統",
        "V1 TEST｜虛構測試資料｜尚未串接 Jamf",
        "固定測試資料基準時間（台灣時間 UTC+8）",
        "非即時更新",
    )
    for token in required_html_tokens:
        if token not in html_text:
            html_errs.append(f"missing required HTML text: {token}")
    if "error-panel" not in inspector.alert_ids:
        html_errs.append("missing role='alert' on #error-panel")

    record(
        "HTML asset order, self-contained public/ & required headers",
        len(html_errs) == 0,
        "Relative CSS & ordered deferred JS (mock-devices.js -> app.js) verified inside public/, 0 inline scripts/handlers"
        if not html_errs
        else "; ".join(html_errs),
    )

    # 5. Zero external URLs / CDN / fonts in public/ (except approved footer credit links in index.html)
    approved_footer_credit_urls = {
        "https://cagoooo.github.io/Akai/blog/ipad-battery-monitor-141-jamf-charging-cart",
        "https://hrhr.water64.tw/#pkg-pkg-0ee507f6612141a583b0ad814c4ecd25",
    }
    ext_errs = []
    for path in (index_html_path, app_css_path, app_js_path, mock_js_path):
        txt = file_texts[path]
        for match in EXTERNAL_URL_PATTERN.finditer(txt):
            # Ignore JS single-line comment markers like "// ..." that are not URLs
            start = match.start()
            matched_str = match.group(0)
            if path == index_html_path and matched_str in approved_footer_credit_urls:
                continue
            if matched_str.startswith("//"):
                line_start = txt.rfind("\n", 0, start) + 1
                prefix_on_line = txt[line_start:start]
                if path.suffix == ".js" and prefix_on_line.strip() == "":
                    continue
                if "://" not in matched_str and path.suffix == ".js":
                    continue
            ext_errs.append(f"{path.name}: {matched_str[:60]}")

    css_text = file_texts[app_css_path]
    for match in CSS_IMPORT_OR_URL_PATTERN.finditer(css_text):
        ext_errs.append(f"app.css unexpected import/url: {match.group(0)}")

    record(
        "Zero external requests/CDN/fonts in public/",
        len(ext_errs) == 0,
        "0 external URLs, 0 CSS @import/url() references across public/ assets"
        if not ext_errs
        else "; ".join(ext_errs[:5]),
    )

    # 6. Safe DOM APIs & security boundaries in JS
    app_js_text = file_texts[app_js_path]
    sec_errs = []
    for label, pat in DANGEROUS_JS_PATTERNS:
        if pat.search(app_js_text):
            sec_errs.append(f"app.js matched forbidden pattern '{label}'")
        if pat.search(mock_js_text):
            sec_errs.append(f"mock-devices.js matched forbidden pattern '{label}'")

    # Step 05-03: admin entry enabled via ?view=admin (replacing prior disabled placeholder button)
    if "detail-link" not in app_js_text or "?view=admin" not in app_js_text:
        sec_errs.append("app.js missing active detail-link / ?view=admin navigation")
    if "'無資料'" not in app_js_text:
        sec_errs.append("app.js missing '無資料' zero-valid-battery fallback")

    for path in target_files:
        if path == self_path:
            continue
        if SECRET_PATTERN.search(file_texts[path]):
            sec_errs.append(f"secret/Jamf pattern matched in {path.relative_to(repo_root)}")

    record(
        "Safe DOM APIs, detail-link navigation & secret/Jamf scan",
        len(sec_errs) == 0,
        "0 unsafe DOM/network sinks, 0 secret/Jamf patterns, active detail links & '無資料' fallback verified"
        if not sec_errs
        else "; ".join(sec_errs),
    )

    # 7. Documentation completeness check (docs/overview-ui.md)
    doc_text = file_texts[doc_path]
    doc_errs = []
    for req in (
        "臨時離線開發方式",
        "repo 根目錄",
        "file://",
        "無資料",
        "可重疊",
        "非即時",
        "尚未實作",
        "待使用者確認",
    ):
        if req not in doc_text:
            doc_errs.append(f"docs/overview-ui.md missing topic '{req}'")

    record(
        "docs/overview-ui.md required sections",
        len(doc_errs) == 0,
        "All required offline, semantics, scope, and visual-review topics documented"
        if not doc_errs
        else "; ".join(doc_errs),
    )

    return results, expected


def main(argv=None):
    repo_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(
        description="Offline read-only validator for V1 TEST overview UI (Step 05-01)"
    )
    parser.add_argument(
        "--print-expected-json",
        action="store_true",
        help="Print independently calculated expected overview statistics as JSON after checks",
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
        print("EXPECTED_JSON_BEGIN")
        print(json.dumps(expected, ensure_ascii=False, indent=2))
        print("EXPECTED_JSON_END")

    return 0 if fail_count == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
