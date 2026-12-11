"""Sanitized snapshot storage for Speiseplan."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from typing import Any

from .const import CONF_CHILD_SLUG, CONF_SOURCE_REVISION, DOMAIN
from .models import Child, MealPlanSnapshot

try:
    from homeassistant.helpers.storage import Store
except ModuleNotFoundError:  # pragma: no cover - local tests without HA installed
    Store = None  # type: ignore[assignment,misc]

STORAGE_VERSION = 1


class SnapshotStore:
    """Store sanitized last-successful meal-plan snapshots."""

    def __init__(
        self,
        raw_data: dict[str, Any] | None = None,
        *,
        backend: Store[dict[str, Any]] | None = None,
        source_revision: str | None = None,
        child_slug: str | None = None,
    ) -> None:
        """Create a snapshot store with an optional Home Assistant backend."""
        self.raw_data = deepcopy(raw_data) if raw_data is not None else None
        self._backend = backend
        self._source_revision = source_revision
        self._child_slug = child_slug

    @classmethod
    def for_entry(cls, hass: Any, entry: Any) -> SnapshotStore:
        """Use a separate storage file for each Home Assistant config entry."""
        if Store is None:
            return cls()
        return cls(
            backend=Store(
                hass,
                STORAGE_VERSION,
                f"{DOMAIN}.snapshot.{entry.entry_id}",
                private=True,
                atomic_writes=True,
            ),
            source_revision=entry.data.get(CONF_SOURCE_REVISION),
            child_slug=entry.data.get(CONF_CHILD_SLUG),
        )

    async def async_save(self, snapshot: MealPlanSnapshot) -> None:
        """Persist a sanitized snapshot dictionary."""
        data = replace(snapshot, children=[]).to_dict()
        if self._backend is None:
            self.raw_data = deepcopy(data)
        else:
            data[CONF_SOURCE_REVISION] = self._source_revision
            await self._backend.async_save(data)

    async def async_load(self) -> MealPlanSnapshot | None:
        """Load a sanitized snapshot, if present."""
        data = (
            deepcopy(self.raw_data)
            if self._backend is None
            else await self._backend.async_load()
        )
        if data is None:
            return None
        if not isinstance(data, dict):
            raise ValueError("Snapshot must be a dictionary")
        if (
            self._backend is not None
            and data.get(CONF_SOURCE_REVISION) != self._source_revision
        ):
            return None
        snapshot = MealPlanSnapshot.from_dict(data)
        if self._child_slug and not snapshot.entries and not snapshot.shared_source:
            child = Child(self._child_slug, self._child_slug, "child")
            return replace(snapshot, children=[child])
        return snapshot

    async def async_remove(self) -> None:
        """Delete the cached snapshot for a removed config entry."""
        if self._backend is not None:
            await self._backend.async_remove()
        self.raw_data = None
