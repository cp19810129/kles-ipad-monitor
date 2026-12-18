"""Jamf Pro data source abstraction, offline fixture adapter, and read-only HTTP client."""

import base64
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from server.config import LiveConfig

sys.dont_write_bytecode = True

# Strict read-only GET allowlist matching Step 06-02 verified endpoints.
ALLOWED_GET_PATTERNS = (
    re.compile(r"^/api/v1/jamf-pro-version$"),
    re.compile(r"^/api/v2/mobile-devices/detail(\?.*)?$"),
    re.compile(r"^/api/v1/mobile-device-groups(/\d+(/members)?)?(\?.*)?$"),
    re.compile(r"^/JSSResource/mobiledevicegroups(/id/\d+)?$"),
)


class BackendConfigError(RuntimeError):
    """Raised when live Jamf Pro client is invoked without required configuration."""


class SiteScopeViolationError(RuntimeError):
    """Raised when payload site scope violates single-site or expected-site guardrails."""


class JamfDataSource(ABC):
    """Abstract read-only source of Jamf Pro group device inventories."""

    @abstractmethod
    def fetch_group_devices(self, jamf_group_ref: str) -> List[Dict[str, Any]]:
        """Return raw device records for the given Jamf group identifier."""


class OfflineFixtureAdapter(JamfDataSource):
    """Offline read-only adapter backed by an in-memory dict or local JSON fixture."""

    def __init__(self, groups_payload: Dict[str, List[Dict[str, Any]]]) -> None:
        self._groups_payload = groups_payload

    @classmethod
    def from_json_file(cls, path: Path) -> "OfflineFixtureAdapter":
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        groups = data.get("groups", {})
        if not isinstance(groups, dict):
            raise ValueError("fixture JSON 'groups' must be an object mapping groupRef -> list")
        return cls(groups)

    def fetch_group_devices(self, jamf_group_ref: str) -> List[Dict[str, Any]]:
        records = self._groups_payload.get(jamf_group_ref, [])
        if not isinstance(records, list):
            raise ValueError(f"fixture group {jamf_group_ref!r} must be a list")
        return list(records)


class JamfProClient(JamfDataSource):
    """Controlled read-only Jamf Pro HTTP client (Python stdlib urllib only).

    - Auth: prefers OAuth 2.0 Client Credentials (POST /api/oauth/token),
      falls back to Basic Auth Bearer Token (POST /api/v1/auth/token).
    - Logout: calls POST /api/v1/auth/invalidate-token when auth_mode == 'basic'.
    - Read-only GET allowlist: version, v2 mobile-devices/detail, mobile-device-groups.
    - Stop-loss: raises SiteScopeViolationError if UNIQUE_SITE_ID_COUNT != 1 or site mismatches.
    """

    def __init__(
        self,
        config: LiveConfig,
        *,
        client_id: Optional[str] = None,
        client_secret: Optional[str] = None,
        username: Optional[str] = None,
        password: Optional[str] = None,
        transport: Optional[Callable[..., Any]] = None,
        timeout: int = 30,
    ) -> None:
        self._config = config
        self._client_id = client_id
        self._client_secret = client_secret
        self._username = username
        self._password = password
        self._transport = transport or urllib.request.urlopen
        self._timeout = timeout
        self._token: Optional[str] = None
        self._auth_mode: Optional[str] = None
        self._cached_devices: Optional[List[Dict[str, Any]]] = None

    def __enter__(self) -> "JamfProClient":
        self.login()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.logout()

    def validate_readiness(self) -> None:
        if not self._config.jamf_base_url:
            raise BackendConfigError(
                "Jamf Pro base URL is not configured; cannot perform live API requests."
            )

    def _base_url(self) -> str:
        return (self._config.jamf_base_url or "").strip().rstrip("/")

    def _request_json(
        self,
        method: str,
        path: str,
        headers: Optional[Dict[str, str]] = None,
        data: Optional[bytes] = None,
    ) -> Any:
        url = self._base_url() + path
        req = urllib.request.Request(url, method=method, headers=headers or {}, data=data)
        with self._transport(req, timeout=self._timeout) as resp:
            body = resp.read()
            return json.loads(body) if body else None

    @staticmethod
    def _is_allowed_get_path(path: str) -> bool:
        return any(pattern.match(path) for pattern in ALLOWED_GET_PATTERNS)

    def get(self, path: str) -> Any:
        """Execute an allowlisted read-only GET request."""
        if not self._is_allowed_get_path(path):
            raise PermissionError(f"GET path not in read-only allowlist: {path!r}")
        if not self._token:
            raise BackendConfigError("JamfProClient is not authenticated; call login() first.")
        return self._request_json(
            "GET",
            path,
            headers={"Authorization": f"Bearer {self._token}", "Accept": "application/json"},
        )

    def login(self, prefer_oauth: bool = True) -> str:
        """Authenticate using OAuth 2.0 Client Credentials first, falling back to Basic Auth."""
        self.validate_readiness()
        has_oauth = bool(self._client_id and self._client_secret)
        has_basic = bool(self._username and self._password)

        if not has_oauth and not has_basic:
            raise BackendConfigError("No Jamf credentials provided in memory.")

        if prefer_oauth and has_oauth:
            try:
                form_data = urllib.parse.urlencode(
                    {
                        "client_id": self._client_id,
                        "client_secret": self._client_secret,
                        "grant_type": "client_credentials",
                    }
                ).encode("utf-8")
                res = self._request_json(
                    "POST",
                    "/api/oauth/token",
                    headers={
                        "Content-Type": "application/x-www-form-urlencoded",
                        "Accept": "application/json",
                    },
                    data=form_data,
                )
                self._token = res["access_token"]
                self._auth_mode = "oauth"
                return self._auth_mode
            except urllib.error.HTTPError:
                if not has_basic:
                    raise

        if has_basic:
            raw_creds = f"{self._username}:{self._password}".encode("utf-8")
            basic_b64 = base64.b64encode(raw_creds).decode("ascii")
            res = self._request_json(
                "POST",
                "/api/v1/auth/token",
                headers={
                    "Authorization": f"Basic {basic_b64}",
                    "Accept": "application/json",
                },
                data=b"",
            )
            self._token = res["token"]
            self._auth_mode = "basic"
            return self._auth_mode

        raise BackendConfigError("Unable to authenticate with provided Jamf credentials.")

    def logout(self) -> None:
        """Invalidate Bearer token when using Basic Auth; clear in-memory token."""
        try:
            if self._token and self._auth_mode == "basic":
                self._request_json(
                    "POST",
                    "/api/v1/auth/invalidate-token",
                    headers={
                        "Authorization": f"Bearer {self._token}",
                        "Accept": "application/json",
                    },
                    data=b"",
                )
        finally:
            self._token = None
            self._auth_mode = None
            self._cached_devices = None

    def get_jamf_version(self) -> str:
        """Fetch Jamf Pro version from GET /api/v1/jamf-pro-version."""
        res = self.get("/api/v1/jamf-pro-version")
        return str((res or {}).get("version") or "")

    def verify_site_scope(self, devices: List[Dict[str, Any]]) -> None:
        """Enforce single-site (UNIQUE_SITE_ID_COUNT == 1) and expected_site_name stop-loss."""
        if not self._config.require_site_scope or not devices:
            return

        site_keys = set()
        for dev in devices:
            site = (dev.get("general") or {}).get("site")
            if site is None:
                site_id = None
                site_name = None
            elif isinstance(site, dict):
                site_id = site.get("id")
                site_name = site.get("name")
            else:
                raise SiteScopeViolationError(f"Unexpected general.site type: {type(site).__name__}")

            site_keys.add("__DEFAULT_NONE__" if site_id is None else str(site_id))
            if self._config.expected_site_name and site_name != self._config.expected_site_name:
                raise SiteScopeViolationError(
                    f"Site mismatch: expected {self._config.expected_site_name!r}, got {site_name!r}"
                )

        if len(site_keys) != 1:
            raise SiteScopeViolationError(
                f"UNIQUE_SITE_ID_COUNT={len(site_keys)} != 1; cross-site data rejected."
            )

    def fetch_all_mobile_devices(self, page_size: int = 200) -> List[Dict[str, Any]]:
        """Paginate GET /api/v2/mobile-devices/detail and verify site scope."""
        all_devices: List[Dict[str, Any]] = []
        page = 0
        while True:
            path = (
                f"/api/v2/mobile-devices/detail"
                f"?section=GENERAL&section=HARDWARE&section=USER_AND_LOCATION"
                f"&page={page}&page-size={page_size}&sort=displayName%3Aasc"
            )
            data = self.get(path) or {}
            batch = data.get("results") or []
            total_count = data.get("totalCount")
            all_devices.extend(batch)
            if not batch or (isinstance(total_count, int) and len(all_devices) >= total_count):
                break
            page += 1

        self.verify_site_scope(all_devices)
        self._cached_devices = all_devices
        return list(all_devices)

    def fetch_mobile_device_groups(self) -> List[Dict[str, Any]]:
        """Fetch group list from GET /api/v1/mobile-device-groups."""
        res = self.get("/api/v1/mobile-device-groups")
        if isinstance(res, list):
            return res
        if isinstance(res, dict):
            return res.get("results") or []
        return []

    def fetch_group_member_ids(self, group_id: str) -> set[str]:
        """Fetch member mobileDeviceIds for a Jamf group via read-only Classic GET."""
        clean_id = str(group_id).strip()
        if not clean_id.isdigit():
            raise ValueError(f"jamf_group_ref must be numeric group ID or 'ALL', got {group_id!r}")
        res = self.get(f"/JSSResource/mobiledevicegroups/id/{clean_id}") or {}
        group_obj = res.get("mobile_device_group") or {}
        members = group_obj.get("mobile_devices") or []
        return {str(m.get("id")) for m in members if isinstance(m, dict) and m.get("id") is not None}

    def fetch_group_devices(self, jamf_group_ref: str) -> List[Dict[str, Any]]:
        """Return v2 detail records belonging to jamf_group_ref (or all if 'ALL')."""
        if self._token is None:
            self.login()
        devices = self._cached_devices if self._cached_devices is not None else self.fetch_all_mobile_devices()
        if jamf_group_ref == "ALL":
            return list(devices)
        member_ids = self.fetch_group_member_ids(jamf_group_ref)
        return [d for d in devices if str(d.get("mobileDeviceId")) in member_ids]


# Backward-compatible alias for earlier Step 06-01 references.
JamfProClientStub = JamfProClient
