"""Configuration and static group definitions for KLES iPad Monitor backend."""

import sys
from dataclasses import dataclass, field
from typing import Dict, FrozenSet, List, Optional, Tuple

sys.dont_write_bytecode = True

# Fixed 8 monitoring entry points aligned with V1 TEST and school cart layout.
GROUPS_SPEC: List[Tuple[str, str, str, int, str, int, int]] = [
    ("cart-1", "平板車1（三年級）", "#FFEBEB", 29, "cart", 1, 29),
    ("cart-2", "平板車2（四年級）", "#FFFAEB", 29, "cart", 30, 58),
    ("cart-3", "平板車3（五年級）", "#F0FFEB", 29, "cart", 59, 87),
    ("cart-4", "平板車4（六年級）", "#A1F7CB", 29, "cart", 88, 116),
    ("cart-5", "平板車5（英語B）", "#A1F7F3", 29, "cart", 117, 145),
    ("cart-6", "平板車6（英語A）", "#BAE1FF", 29, "cart", 146, 174),
    ("cart-7", "平板車7（六年級2）", "#C6BAFF", 28, "cart", 175, 202),
    ("admin", "行政專用", "#E0DCE0", 24, "admin", 0, 0),
]

GROUP_MAP: Dict[str, dict] = {
    gid: {
        "groupId": gid,
        "label": label,
        "color": color,
        "expectedCount": count,
        "kind": kind,
        "minNum": lo,
        "maxNum": hi,
    }
    for gid, label, color, count, kind, lo, hi in GROUPS_SPEC
}

# Hidden full-school overview filename and per-group random view tokens.
OVERVIEW_HTML_FILENAME = "overview-bedb6a0e216ea48a.html"

GROUP_VIEW_TOKENS: Dict[str, str] = {
    "cart-1": "d74dbab2dc74db06",
    "cart-2": "8b9cb3ab7ed1edfc",
    "cart-3": "d8a48697abcc2710",
    "cart-4": "868e6de74c566763",
    "cart-5": "05f3ab8481f33eb5",
    "cart-6": "ccdfb44d4918ab19",
    "cart-7": "03553eab2438d02b",
    "admin": "c8706ee298febd50",
}


@dataclass(frozen=True)
class FieldMapping:
    """Configurable field paths for Jamf Pro device payload extraction.

    Exact production field paths will be confirmed during Step 06-02.
    """

    source_id_key: str = "sourceId"
    display_name_key: str = "displayName"
    battery_level_key: str = "batteryLevel"
    last_inventory_key: str = "lastInventoryAt"
    site_name_key: str = "siteName"
    admin_role_key: str = "adminRole"


JAMF_V2_FIELD_MAPPING = FieldMapping(
    source_id_key="mobileDeviceId",
    display_name_key="general.displayName",
    battery_level_key="hardware.batteryLevel",
    last_inventory_key="general.lastInventoryUpdateDate",
    site_name_key="general.site.name",
    admin_role_key="userAndLocation.position",
)


@dataclass(frozen=True)
class LiveConfig:
    """Controlled backend configuration (no plaintext credentials stored here)."""

    jamf_base_url: Optional[str] = None
    expected_site_name: Optional[str] = None
    group_mapping: Dict[str, str] = field(default_factory=dict)
    retired_exclusion_ids: FrozenSet[str] = field(default_factory=frozenset)
    field_mapping: FieldMapping = field(default_factory=FieldMapping)
    require_site_scope: bool = True
