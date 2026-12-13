"""Tests for Speiseplan shared current week meal sensors."""

from __future__ import annotations

import asyncio
import json
import runpy
import sys
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from custom_components import speiseplan
from custom_components.speiseplan import PLATFORMS
from custom_components.speiseplan import async_setup_entry as async_setup_integration_entry
from custom_components.speiseplan.const import (
    DOMAIN,
    FORBIDDEN_SECRET_MARKERS,
    SHARED_CURRENT_ENTITY_ID_TEMPLATE,
    WEEKDAYS,
)
from custom_components.speiseplan.models import (
    Child,
    HealthStatus,
    MealEntry,
    MealPlanSnapshot,
)
from custom_components.speiseplan.sensor import (
    HEALTH_ENTITY_ID,
    SpeiseplanChildCurrentMealSensor,
    SpeiseplanHealthSensor,
    SpeiseplanSharedCurrentMealSensor,
    async_setup_entry,
    build_shared_current_meal_sensors,
)
from custom_components.speiseplan.services import COORDINATOR_KEY


FETCHED_AT = "2026-07-12T06:00:00+02:00"


class FakeCoordinator:
    def __init__(
        self,
        snapshot: MealPlanSnapshot | None,
        *,
        child_slug: str | None = None,
    ) -> None:
        self.snapshot = snapshot
        self.child_slug = child_slug
        self.listeners: set[Any] = set()

    def async_add_listener(self, listener: Any) -> Any:
        self.listeners.add(listener)

        def unsubscribe() -> None:
            self.listeners.discard(listener)

        return unsubscribe

    def replace_snapshot(self, snapshot: MealPlanSnapshot) -> None:
        self.snapshot = snapshot
        for listener in tuple(self.listeners):
            listener()


class FakeEntry:
    entry_id = "entry-1"


class FakeHass:
    def __init__(self, coordinator: FakeCoordinator) -> None:
        self.data: dict[str, Any] = {
            DOMAIN: {
                "entry-1": {
                    COORDINATOR_KEY: coordinator,
                }
            }
        }


class FakeConfigEntries:
    def __init__(self) -> None:
        self.forwarded: list[tuple[Any, tuple[str, ...]]] = []

    async def async_forward_entry_setups(
        self,
        entry: Any,
        platforms: tuple[str, ...],
    ) -> None:
        self.forwarded.append((entry, platforms))


class FakeServices:
    def async_register(self, domain: str, service: str, handler: Any) -> None:
        return None


class FakeSetupHass(FakeHass):
    def __init__(self, coordinator: FakeCoordinator) -> None:
        super().__init__(coordinator)
        self.config_entries = FakeConfigEntries()
        self.services = FakeServices()


def _run(coro: object) -> object:
    return asyncio.run(coro)  # type: ignore[arg-type]


def _entry(weekday: str, meal_text: str, *, stale: bool = False) -> MealEntry:
    return MealEntry(
        child_key="shared",
        week_kind="current",
        iso_year=2026,
        iso_week=29,
        weekday=weekday,
        meal_text=meal_text,
        source_date="2026-07-13",
        fetched_at=FETCHED_AT,
        stale=stale,
        shared_source=True,
    )


def _next_week_entry(weekday: str, meal_text: str) -> MealEntry:
    return MealEntry(
        child_key="shared",
        week_kind="next",
        iso_year=2026,
        iso_week=30,
        weekday=weekday,
        meal_text=meal_text,
        source_date=None,
        fetched_at=FETCHED_AT,
        stale=False,
        shared_source=True,
    )


def _snapshot(
    *entries: MealEntry,
    children: list[Child] | None = None,
    health_state: str = "ok",
    last_error: str | None = None,
) -> MealPlanSnapshot:
    return MealPlanSnapshot(
        health=HealthStatus(
            state=health_state,
            last_error=last_error,
            fetched_at=FETCHED_AT,
            last_successful_update=FETCHED_AT,
        ),
        children=list(children or []),
        entries=list(entries),
        fetched_at=FETCHED_AT,
        last_successful_update=FETCHED_AT,
        shared_source=True,
        parser_version="kitafino-html-v1",
    )


def test_shared_current_entity_id_template_is_stable() -> None:
    assert "monday" in WEEKDAYS
    assert (
        SHARED_CURRENT_ENTITY_ID_TEMPLATE.format(weekday="monday")
        == "sensor.speiseplan_shared_current_monday"
    )


def test_builds_one_shared_current_sensor_per_weekday() -> None:
    coordinator = FakeCoordinator(_snapshot(_entry("monday", "Pasta")))

    sensors = build_shared_current_meal_sensors(coordinator)

    assert len(sensors) == 5
    assert [sensor.weekday for sensor in sensors] == list(WEEKDAYS)
    assert [sensor.entity_id for sensor in sensors] == [
        SHARED_CURRENT_ENTITY_ID_TEMPLATE.format(weekday=weekday)
        for weekday in WEEKDAYS
    ]
    assert all("Shared Current Week" in sensor.name for sensor in sensors)


def test_configured_child_labels_do_not_create_child_specific_sensors() -> None:
    coordinator = FakeCoordinator(
        _snapshot(
            _entry("monday", "Pasta"),
            children=[
                Child(child_key="kind_1", display_name="Kind 1"),
                Child(child_key="kind_2", display_name="Kind 2"),
            ],
        )
    )

    sensors = build_shared_current_meal_sensors(coordinator)

    assert len(sensors) == 5
    assert all("Shared Current Week" in sensor.name for sensor in sensors)
    assert all("Kind 1" not in sensor.name for sensor in sensors)
    assert all("Kind 2" not in sensor.name for sensor in sensors)


def test_next_week_entries_do_not_create_extra_sensors_or_replace_current_week() -> None:
    coordinator = FakeCoordinator(
        _snapshot(
            _entry("monday", "Current pasta"),
            _next_week_entry("monday", "Future soup"),
        )
    )

    sensors = build_shared_current_meal_sensors(coordinator)
    monday = sensors[0]

    assert len(sensors) == 5
    assert monday.entity_id == "sensor.speiseplan_shared_current_monday"
    assert monday.native_value == "Current pasta"
    assert monday.extra_state_attributes["week_kind"] == "current"


def test_shared_current_sensor_state_and_attributes_from_snapshot() -> None:
    sensor = SpeiseplanSharedCurrentMealSensor(
        coordinator=FakeCoordinator(_snapshot(_entry("monday", "Pasta", stale=True))),
        weekday="monday",
    )

    assert sensor.native_value == "Pasta"
    assert sensor.available is True
    assert sensor.extra_state_attributes == {
        "child_key": "shared",
        "week_kind": "current",
        "iso_year": 2026,
        "iso_week": 29,
        "weekday": "monday",
        "source_date": "2026-07-13",
        "last_successful_update": FETCHED_AT,
        "stale": True,
        "shared_source": True,
    }


def test_missing_weekday_entry_is_unavailable() -> None:
    sensor = SpeiseplanSharedCurrentMealSensor(
        coordinator=FakeCoordinator(_snapshot(_entry("monday", "Pasta"))),
        weekday="tuesday",
    )

    assert sensor.native_value is None
    assert sensor.available is False
    assert sensor.extra_state_attributes == {
        "weekday": "tuesday",
        "week_kind": "current",
        "shared_source": True,
        "stale": None,
        "last_successful_update": FETCHED_AT,
    }


def test_empty_child_sensor_remains_child_owned_and_non_shared() -> None:
    sensor = SpeiseplanChildCurrentMealSensor(
        coordinator=FakeCoordinator(None, child_slug="lena"),
        weekday="tuesday",
        child_slug="lena",
    )

    assert sensor.available is False
    assert sensor.native_value is None
    assert sensor.extra_state_attributes == {
        "weekday": "tuesday",
        "week_kind": "current",
        "shared_source": False,
        "stale": None,
        "last_successful_update": None,
        "child_key": "lena",
    }


def test_sensor_setup_uses_coordinator_from_hass_data() -> None:
    added: list[Any] = []
    coordinator = FakeCoordinator(_snapshot(_entry("monday", "Pasta")))
    hass = FakeHass(coordinator)

    _run(async_setup_entry(hass, FakeEntry(), added.extend))

    assert len(added) == 6
    assert isinstance(added[0], SpeiseplanHealthSensor)
    assert all(
        isinstance(sensor, SpeiseplanSharedCurrentMealSensor) for sensor in added[1:]
    )


@pytest.mark.parametrize("child_slug", [None, "lena"])
def test_current_week_images_follow_the_meal_sensors(
    monkeypatch: pytest.MonkeyPatch, child_slug: str | None
) -> None:
    class FakeImageEntity:
        def __init__(self, hass: Any) -> None:
            self.hass = hass
            self.on_remove: list[Any] = []
            self.state_writes = 0

        @property
        def image_last_updated(self) -> datetime | None:
            return getattr(self, "_attr_image_last_updated", None)

        async def async_added_to_hass(self) -> None:
            pass

        def async_on_remove(self, callback: Any) -> None:
            self.on_remove.append(callback)

        def async_write_ha_state(self) -> None:
            self.state_writes += 1

    def meal_entry(meal_text: str) -> MealEntry:
        entry = _entry("monday", meal_text)
        if child_slug is None:
            return entry
        return replace(entry, child_key=child_slug, shared_source=False)

    monkeypatch.setitem(
        sys.modules,
        "homeassistant.components.image",
        SimpleNamespace(ImageEntity=FakeImageEntity),
    )
    setup_images = runpy.run_module("custom_components.speiseplan.image")["async_setup_entry"]
    first_meal = "Cevapcici (Geflügel) mit Gurkendip und Fladenbrot (Dessert: Obst)"
    coordinator = FakeCoordinator(_snapshot(meal_entry(first_meal)), child_slug=child_slug)
    hass = SimpleNamespace(
        data={DOMAIN: {FakeEntry.entry_id: {COORDINATOR_KEY: coordinator}}},
        async_add_executor_job=asyncio.to_thread,
    )
    sensors: list[Any] = []
    images: list[Any] = []
    image_directory = Path(speiseplan.__file__).parent / "meal_pictures" / "Bilder"

    async def exercise_platforms() -> None:
        assert await speiseplan.async_setup(hass, {}) is True
        await async_setup_entry(hass, FakeEntry(), sensors.extend)
        await setup_images(hass, FakeEntry(), images.extend)
        source = child_slug or "shared"
        assert [image.entity_id for image in images] == [
            f"image.speiseplan_{source}_current_{weekday}" for weekday in WEEKDAYS
        ]
        assert sensors[1].entity_id == f"sensor.speiseplan_{source}_current_monday"
        monday, tuesday = images[:2]
        await monday.async_added_to_hass()
        await tuesday.async_added_to_hass()

        assert monday.available is True
        assert await monday.async_image() == (
            image_directory / "12-geflugel-cevapcici.jpg"
        ).read_bytes()
        assert sensors[1].native_value == first_meal
        assert tuesday.available is False
        assert await tuesday.async_image() is None
        initial_updated_at = monday.image_last_updated
        assert initial_updated_at is not None

        coordinator.replace_snapshot(_snapshot(meal_entry(first_meal)))
        assert monday.state_writes == 0
        assert monday.image_last_updated == initial_updated_at

        gnocchi = (
            "Kartoffelgnocchis mit Tomatensoße und geriebenen Käse "
            "oder (Dessert: Obst (saisonal))."
        )
        coordinator.replace_snapshot(_snapshot(meal_entry(gnocchi)))
        assert monday.state_writes == 1
        assert monday.image_last_updated != initial_updated_at
        assert await monday.async_image() == (
            image_directory / "08-kartoffelgnocchis-mit-tomatensugo-und-geriebenem-kase.jpg"
        ).read_bytes()
        assert sensors[1].native_value == gnocchi

        unknown = "Köttbullar (Rind) mit Soße und Kartoffeln"
        coordinator.replace_snapshot(
            _snapshot(
                replace(meal_entry(first_meal), week_kind="next"),
                replace(meal_entry(first_meal), child_key="other_child", shared_source=False),
                meal_entry(unknown),
            )
        )
        assert monday.state_writes == 2
        assert monday.available is True
        assert monday.image_last_updated is not None
        assert await monday.async_image() == (image_directory / "standard.jpg").read_bytes()
        assert sensors[1].native_value == unknown

        coordinator.replace_snapshot(_snapshot())
        assert monday.state_writes == 3
        assert monday.available is False
        assert monday.image_last_updated is None
        assert await monday.async_image() is None

        for remove in monday.on_remove + tuesday.on_remove:
            remove()
        coordinator.replace_snapshot(_snapshot(meal_entry(first_meal)))
        assert monday.state_writes == 3
        assert not coordinator.listeners

    _run(exercise_platforms())


def test_meal_and_health_entities_write_state_for_fresh_and_failure_snapshots() -> None:
    coordinator = FakeCoordinator(_snapshot(_entry("monday", "Pasta")))
    sensors = [
        SpeiseplanHealthSensor(coordinator=coordinator),
        SpeiseplanSharedCurrentMealSensor(coordinator=coordinator, weekday="monday"),
    ]
    writes = [0, 0]
    removals: list[Any] = []
    for index, sensor in enumerate(sensors):
        sensor.async_write_ha_state = lambda index=index: writes.__setitem__(  # type: ignore[attr-defined]
            index, writes[index] + 1
        )
        sensor.async_on_remove = removals.append  # type: ignore[attr-defined]
        _run(sensor.async_added_to_hass())

    coordinator.replace_snapshot(_snapshot(_entry("monday", "Soup")))
    coordinator.replace_snapshot(
        _snapshot(
            _entry("monday", "Soup", stale=True),
            health_state="stale",
            last_error="network_error",
        )
    )

    assert writes == [2, 2]
    assert sensors[0].native_value == "stale"
    assert sensors[1].native_value == "Soup"
    for remove in removals:
        remove()
    coordinator.replace_snapshot(_snapshot(_entry("monday", "Rice")))
    assert writes == [2, 2]
    assert coordinator.listeners == set()


def test_integration_setup_forwards_sensor_platform() -> None:
    hass = FakeSetupHass(FakeCoordinator(_snapshot(_entry("monday", "Pasta"))))
    entry = FakeEntry()

    result = _run(async_setup_integration_entry(hass, entry))

    assert result is True
    assert PLATFORMS == ("sensor", "image")
    assert hass.config_entries.forwarded == [(entry, ("sensor", "image"))]


def test_health_sensor_reports_snapshot_health_and_freshness_attributes() -> None:
    sensor = SpeiseplanHealthSensor(
        coordinator=FakeCoordinator(
            _snapshot(
                _entry("monday", "Pasta"),
                children=[Child(child_key="kind_1", display_name="Kind 1")],
            )
        )
    )

    assert sensor.entity_id == HEALTH_ENTITY_ID
    assert sensor.unique_id == "speiseplan_health"
    assert sensor.name == "Speiseplan Health"
    assert sensor.native_value == "ok"
    assert sensor.available is True
    assert sensor.extra_state_attributes == {
        "last_successful_update": FETCHED_AT,
        "last_error": None,
        "configured_child_count": 1,
        "shared_source": True,
        "parser_version": "kitafino-html-v1",
        "fetched_at": FETCHED_AT,
    }


def test_sensor_entity_ids_can_be_assigned_by_home_assistant() -> None:
    health = SpeiseplanHealthSensor(
        coordinator=FakeCoordinator(_snapshot(_entry("monday", "Pasta"))),
    )
    meal = SpeiseplanSharedCurrentMealSensor(
        coordinator=FakeCoordinator(_snapshot(_entry("monday", "Pasta"))),
        weekday="monday",
    )

    health.entity_id = "sensor.kitafino_health"
    meal.entity_id = "sensor.kitafino_monday"

    assert health.entity_id == "sensor.kitafino_health"
    assert meal.entity_id == "sensor.kitafino_monday"


def test_health_sensor_reports_stale_status_with_last_error() -> None:
    sensor = SpeiseplanHealthSensor(
        coordinator=FakeCoordinator(
            _snapshot(
                _entry("monday", "Pasta", stale=True),
                health_state="stale",
                last_error="network_error",
            )
        )
    )

    assert sensor.native_value == "stale"
    assert sensor.extra_state_attributes["last_error"] == "network_error"


def test_health_sensor_without_snapshot_is_unavailable() -> None:
    sensor = SpeiseplanHealthSensor(coordinator=FakeCoordinator(None))

    assert sensor.native_value is None
    assert sensor.available is False
    assert sensor.extra_state_attributes == {
        "last_successful_update": None,
        "last_error": None,
        "configured_child_count": 0,
        "shared_source": True,
        "parser_version": None,
        "fetched_at": None,
    }


def test_child_health_without_snapshot_remains_child_owned() -> None:
    sensor = SpeiseplanHealthSensor(
        coordinator=FakeCoordinator(None, child_slug="lena"),
        child_slug="lena",
    )

    assert sensor.available is False
    assert sensor.extra_state_attributes == {
        "last_successful_update": None,
        "last_error": None,
        "configured_child_count": 0,
        "shared_source": False,
        "parser_version": None,
        "fetched_at": None,
        "child_key": "lena",
    }


def test_health_sensor_public_data_contains_no_secret_markers() -> None:
    sensor = SpeiseplanHealthSensor(
        coordinator=FakeCoordinator(
            _snapshot(
                _entry("monday", "Pasta"),
                children=[Child(child_key="secret", display_name="Private Child")],
            )
        )
    )

    serialized = json.dumps(
        {
            "entity_id": sensor.entity_id,
            "name": sensor.name,
            "native_value": sensor.native_value,
            "attributes": sensor.extra_state_attributes,
        },
        sort_keys=True,
    )

    for marker in FORBIDDEN_SECRET_MARKERS:
        assert marker not in serialized
    assert "Private Child" not in serialized
    assert "username" not in serialized.lower()
    assert "password" not in serialized.lower()
    assert "cookie" not in serialized.lower()
    assert "raw_html" not in serialized.lower()
    assert "account_id" not in serialized.lower()


def test_sensor_public_data_contains_no_secret_markers() -> None:
    sensor = SpeiseplanSharedCurrentMealSensor(
        coordinator=FakeCoordinator(_snapshot(_entry("monday", "Pasta"))),
        weekday="monday",
    )

    serialized = json.dumps(
        {
            "entity_id": sensor.entity_id,
            "name": sensor.name,
            "native_value": sensor.native_value,
            "attributes": sensor.extra_state_attributes,
        },
        sort_keys=True,
    )

    for marker in FORBIDDEN_SECRET_MARKERS:
        assert marker not in serialized
    assert "username" not in serialized.lower()
    assert "password" not in serialized.lower()
    assert "cookie" not in serialized.lower()
    assert "raw_html" not in serialized.lower()
    assert "account_id" not in serialized.lower()
