"""Jamf Pro data source abstraction, offline fixture adapter, and controlled client stub."""

import json
import sys
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Dict, List

from server.config import LiveConfig

sys.dont_write_bytecode = True


class BackendConfigError(RuntimeError):
    """Raised when live Jamf Pro client is invoked without required configuration."""


class SiteScopeViolationError(RuntimeError):
    """Raised when a payload does not match the authorized school Site scope."""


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


class JamfProClientStub(JamfDataSource):
    """Controlled Jamf Pro HTTP GET stub reserved for Step 06-02+ integration.

    Enforces stop-loss guardrails:
    - Refuses execution if jamf_base_url or expected_site_name is unconfigured.
    - Enforces read-only GET semantics and Site-scope verification.
    - Performs zero network calls in the offline skeleton stage.
    """

    def __init__(self, config: LiveConfig) -> None:
        self._config = config

    def validate_readiness(self) -> None:
        if not self._config.jamf_base_url:
            raise BackendConfigError(
                "Jamf Pro base URL is not configured; live API calls are disabled in offline skeleton."
            )
        if self._config.require_site_scope and not self._config.expected_site_name:
            raise SiteScopeViolationError(
                "Site scope enforcement is enabled but expected_site_name is not configured."
            )

    def fetch_group_devices(self, jamf_group_ref: str) -> List[Dict[str, Any]]:
        self.validate_readiness()
        raise NotImplementedError(
            "Live Jamf Pro HTTP GET transport is pending Step 06-02 environment confirmation."
        )
