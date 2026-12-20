"""Coordinator refresh and stale-state behavior for Speiseplan."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import date, datetime, timedelta

from .kitafino.errors import (
    KitafinoCannotConnectError,
    KitafinoInvalidAuthError,
    error_code,
)
from .kitafino.parser import ParsedMealPlan
from .models import (
    WEEKDAYS,
    WEEK_KINDS,
    Child,
    HealthStatus,
    MealEntry,
    MealPlanSnapshot,
)
from .operational_logging import (
    DEFAULT_OPERATIONAL_LOGGER,
    RedactedOperationalLogger,
)
from .storage import SnapshotStore

FetchSource = Callable[[], Awaitable[str]]
ParseSource = Callable[..., ParsedMealPlan | list[MealEntry]]
Clock = Callable[[], str]
SnapshotUpdateCallback = Callable[[MealPlanSnapshot], Awaitable[None]]
SnapshotListener = Callable[[], None]


class SpeiseplanDataUpdateCoordinator:
    """Coordinator core for refresh, stale policy, and sanitized snapshot cache."""

    def __init__(
        self,
        *,
        fetch_source: FetchSource,
        parse_source: ParseSource,
        store: SnapshotStore | None = None,
        clock: Clock,
        children: list[Child] | None = None,
        parser_version: str | None = None,
        shared_source: bool = True,
        config_entry_id: str | None = None,
        child_slug: str | None = None,
        operational_logger: RedactedOperationalLogger | None = None,
        snapshot_update_callback: SnapshotUpdateCallback | None = None,
    ) -> None:
        """Create a coordinator core with injected I/O seams."""
        self.fetch_source = fetch_source
        self.parse_source = parse_source
        self.store = store or SnapshotStore()
        self.clock = clock
        self.children = list(children or [])
        self.parser_version = parser_version
        self.shared_source = shared_source
        self.config_entry_id = config_entry_id
        self.child_slug = child_slug
        self.operational_logger = operational_logger or DEFAULT_OPERATIONAL_LOGGER
        self.snapshot_update_callback = snapshot_update_callback
        self.snapshot: MealPlanSnapshot | None = None
        self._listeners: set[SnapshotListener] = set()
        self._refresh_lock = asyncio.Lock()
        self._stopped = False

    def async_add_listener(self, listener: SnapshotListener) -> Callable[[], None]:
        """Subscribe to snapshot replacements and return an unsubscribe callback."""
        self._listeners.add(listener)

        def unsubscribe() -> None:
            self._listeners.discard(listener)

        return unsubscribe

    async def async_load_cached_snapshot(self) -> MealPlanSnapshot | None:
        """Load the last successful sanitized snapshot into coordinator state."""
        self.snapshot = await self._async_load_owned_snapshot()
        return self.snapshot

    async def _async_load_owned_snapshot(self) -> MealPlanSnapshot | None:
        """Ignore unreadable snapshot data and verify the cached owner."""
        try:
            cached = await self.store.async_load()
        except (KeyError, TypeError, ValueError):
            return None
        return self._owned_cached_snapshot(cached)

    async def async_refresh(self, *, phase: str = "refresh") -> MealPlanSnapshot:
        """Refresh source data and apply stale policy on failure."""
        async with self._refresh_lock:
            if self._stopped:
                raise RuntimeError("Speiseplan entry is unloaded")
            return await self._async_refresh_locked(phase=phase)

    async def async_stop(self) -> None:
        """Close the coordinator after any in-flight refresh finishes writing."""
        self._stopped = True
        async with self._refresh_lock:
            self.snapshot_update_callback = None

    async def _async_refresh_locked(self, *, phase: str) -> MealPlanSnapshot:
        """Refresh once while the public refresh lock is held."""
        fetched_at = self.clock()
        try:
            source = await self.fetch_source()
            parsed = self.parse_source(source, fetched_at=fetched_at)
        except Exception as err:
            failure_code = error_code(err)
            diagnostics = (
                {
                    "request_stage": err.stage,
                    "failure_reason": err.reason,
                    "http_status": err.http_status,
                }
                if isinstance(
                    err,
                    (KitafinoCannotConnectError, KitafinoInvalidAuthError),
                )
                else {}
            )
            self.operational_logger.log_failure(
                entry_id=self.config_entry_id,
                phase=phase,
                failure_class=failure_code,
                **diagnostics,
            )
            snapshot = await self._snapshot_for_failure(err, fetched_at=fetched_at)
            self.snapshot = snapshot
            await self._async_notify_snapshot_update(snapshot)
            return snapshot

        plan = parsed if isinstance(parsed, ParsedMealPlan) else ParsedMealPlan(parsed)
        merged_entries = await self._merged_successful_entries(plan, fetched_at=fetched_at)
        snapshot = MealPlanSnapshot(
            health=HealthStatus(
                state="ok",
                last_error=None,
                last_successful_update=fetched_at,
                fetched_at=fetched_at,
            ),
            children=self.children,
            entries=merged_entries,
            fetched_at=fetched_at,
            last_successful_update=fetched_at,
            shared_source=self.shared_source,
            parser_version=self.parser_version,
        )
        await self.store.async_save(snapshot)
        self.snapshot = snapshot
        notifications_succeeded = await self._async_notify_snapshot_update(snapshot)
        if notifications_succeeded:
            try:
                self.operational_logger.log_success(
                    entry_id=self.config_entry_id,
                    phase=phase,
                    entry_count=len(snapshot.entries),
                )
            except Exception:
                # Operational telemetry must never fail a completed refresh.
                pass
        return snapshot

    async def _merged_successful_entries(
        self,
        plan: ParsedMealPlan,
        *,
        fetched_at: str,
    ) -> list[MealEntry]:
        """Restore past meals only before the first day still shown by Kitafino."""
        prior = self._owned_cached_snapshot(self.snapshot)
        if self.snapshot is None:
            prior = await self._async_load_owned_snapshot()
        plan_date = _plan_date_from_timestamp(fetched_at)
        allowed_scopes = self._week_scopes(plan_date)
        today = plan_date.weekday() if plan_date is not None else 0
        merged = {}
        listed_days = set(plan.unordered_weekdays)
        for entry in plan.entries:
            fresh = self._stamp_fresh_owner(entry)
            if _entry_scope(fresh) not in allowed_scopes:
                continue
            merged[_entry_identity(fresh)] = fresh
            if fresh.week_kind == "current":
                listed_days.add(fresh.weekday)

        # Kitafino can hide earlier days. Gaps within the displayed plan stay empty.
        if prior is not None:
            for weekday in WEEKDAYS[:today]:
                if weekday in listed_days:
                    break
                cached = prior.current_meal(weekday, child_slug=self.child_slug)
                if cached is not None and _entry_scope(cached) in allowed_scopes:
                    merged[_entry_identity(cached)] = _mark_entry_stale(cached)
        return sorted(merged.values(), key=_entry_sort_key)

    def _week_scopes(
        self,
        plan_date: date | None,
    ) -> set[tuple[str, bool, int, int, str]]:
        """Return this owner's current and next ISO-week scopes at refresh time."""
        if plan_date is None:
            return set()
        owner = self.child_slug or "shared"
        scopes = set()
        for week_kind, date_value in (
            ("current", plan_date),
            ("next", plan_date + timedelta(days=7)),
        ):
            iso_year, iso_week, _ = date_value.isocalendar()
            scopes.add((owner, self.shared_source, iso_year, iso_week, week_kind))
        return scopes

    async def _async_notify_snapshot_update(
        self,
        snapshot: MealPlanSnapshot,
    ) -> bool:
        """Notify native entities and the optional projection hook."""
        succeeded = True
        for listener in tuple(self._listeners):
            try:
                listener()
            except Exception:
                succeeded = False
                self.operational_logger.log_failure(
                    entry_id=self.config_entry_id,
                    phase="refresh",
                    failure_class="unknown_error",
                )
        if self.snapshot_update_callback is not None:
            await self.snapshot_update_callback(snapshot)
        return succeeded

    async def _snapshot_for_failure(
        self,
        error: BaseException,
        *,
        fetched_at: str,
    ) -> MealPlanSnapshot:
        """Build a failure snapshot using prior successful data when available."""
        failure_code = error_code(error)
        prior = self._owned_cached_snapshot(self.snapshot)
        if self.snapshot is None:
            prior = await self._async_load_owned_snapshot()
        if prior is None:
            return MealPlanSnapshot(
                health=HealthStatus(
                    state=failure_code,
                    last_error=failure_code,
                    fetched_at=fetched_at,
                ),
                children=self.children,
                fetched_at=fetched_at,
                shared_source=self.shared_source,
                parser_version=self.parser_version,
            )

        allowed_scopes = self._week_scopes(_plan_date_from_timestamp(fetched_at))
        return MealPlanSnapshot(
            health=HealthStatus(
                state="stale",
                last_error=failure_code,
                last_successful_update=prior.last_successful_update,
                fetched_at=fetched_at,
            ),
            children=prior.children,
            entries=[
                _mark_entry_stale(entry)
                for entry in prior.entries
                if _entry_scope(entry) in allowed_scopes
            ],
            fetched_at=fetched_at,
            last_successful_update=prior.last_successful_update,
            shared_source=prior.shared_source,
            parser_version=prior.parser_version,
        )

    def _stamp_fresh_owner(self, entry: MealEntry) -> MealEntry:
        """Stamp only freshly parsed output with this authenticated owner."""
        if self.child_slug is None:
            return replace(entry, stale=False)
        return replace(
            entry,
            child_key=self.child_slug,
            stale=False,
            shared_source=False,
        )

    def _owned_cached_snapshot(
        self,
        snapshot: MealPlanSnapshot | None,
    ) -> MealPlanSnapshot | None:
        """Reject shared or foreign cached data for child-owned coordinators."""
        if snapshot is None:
            return None
        if self.child_slug is None:
            if not snapshot.shared_source or any(
                not entry.shared_source for entry in snapshot.entries
            ):
                return None
            return snapshot
        if not snapshot.entries:
            if snapshot.shared_source or snapshot.children != self.children:
                return None
            return snapshot
        if (
            snapshot.shared_source
            or any(
                entry.shared_source or entry.child_key != self.child_slug
                for entry in snapshot.entries
            )
        ):
            return None
        return replace(
            snapshot,
            children=self.children,
            shared_source=False,
        )


def meal_plan_date(local_date: date) -> date:
    """Use the upcoming Monday once the Monday-to-Friday meal week has ended."""
    if local_date.weekday() >= len(WEEKDAYS):
        return local_date + timedelta(days=7 - local_date.weekday())
    return local_date


def _plan_date_from_timestamp(fetched_at: str) -> date | None:
    """Resolve the meal week using the refresh clock's local date."""
    try:
        return meal_plan_date(datetime.fromisoformat(fetched_at).date())
    except ValueError:
        return None


def _mark_entry_stale(entry: MealEntry) -> MealEntry:
    """Return a stale copy of a meal entry."""
    return replace(entry, stale=True)


def _entry_scope(entry: MealEntry) -> tuple[str, bool, int, int, str]:
    """Return the owner and week dimensions shared by merge candidates."""
    return (
        entry.child_key,
        entry.shared_source,
        entry.iso_year,
        entry.iso_week,
        entry.week_kind,
    )


def _entry_identity(entry: MealEntry) -> tuple[str, bool, int, int, str, str]:
    """Return the complete identity for one weekday meal."""
    return (*_entry_scope(entry), entry.weekday)


def _entry_sort_key(entry: MealEntry) -> tuple[int, int, int, str, bool, int]:
    """Sort entries deterministically by week kind and canonical weekday."""
    return (
        WEEK_KINDS.index(entry.week_kind),
        entry.iso_year,
        entry.iso_week,
        entry.child_key,
        entry.shared_source,
        WEEKDAYS.index(entry.weekday),
    )
