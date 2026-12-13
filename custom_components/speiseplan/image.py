"""Home Assistant image entities for bundled Speiseplan meal pictures."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from homeassistant.components.image import ImageEntity

from .const import DOMAIN, WEEKDAYS
from .coordinator import SpeiseplanDataUpdateCoordinator
from .meal_images import DATA_MEAL_PICTURES, MealPictureCatalog
from .services import COORDINATOR_KEY


class SpeiseplanMealImage(ImageEntity):
    """Show the matched photo for one owner's current-week meal."""

    _attr_content_type = "image/jpeg"

    def __init__(
        self,
        hass: Any,
        coordinator: SpeiseplanDataUpdateCoordinator,
        weekday: str,
        pictures: MealPictureCatalog | None,
    ) -> None:
        super().__init__(hass)
        self.coordinator = coordinator
        self.weekday = weekday
        self._pictures = pictures
        self._picture: Path | None = None

        source = coordinator.child_slug or "shared"
        object_id = f"speiseplan_{source}_current_{weekday}"
        self.entity_id = f"image.{object_id}"
        self._attr_unique_id = object_id
        self._attr_name = f"Speiseplan {source} {weekday.title()} Meal Picture"

    @property
    def available(self) -> bool:
        """Return whether the current meal has a picture."""
        return self._picture is not None

    async def async_added_to_hass(self) -> None:
        """Select the initial image and listen for coordinator updates."""
        await super().async_added_to_hass()
        self._update_picture()
        self.async_on_remove(self.coordinator.async_add_listener(self._handle_snapshot))

    def _handle_snapshot(self) -> None:
        """Publish the new image state when its source changes."""
        if self._update_picture():
            self.async_write_ha_state()

    def _update_picture(self) -> bool:
        """Select the catalog entry for the current snapshot."""
        snapshot = self.coordinator.snapshot
        picture = None
        if snapshot is not None and self._pictures is not None:
            meal = snapshot.current_meal(
                self.weekday, child_slug=self.coordinator.child_slug
            )
            if meal is not None:
                picture = self._pictures.find(meal.meal_text)

        if picture == self._picture:
            return False
        self._picture = picture
        self._attr_image_last_updated = datetime.now(UTC) if picture is not None else None
        return True

    async def async_image(self) -> bytes | None:
        """Return the selected JPEG through the Home Assistant image proxy."""
        picture = self._picture
        if picture is None:
            return None
        try:
            return await self.hass.async_add_executor_job(picture.read_bytes)
        except OSError:
            return None


async def async_setup_entry(hass: Any, entry: Any, async_add_entities: Any) -> None:
    """Add the five current-week images for a Speiseplan config entry."""
    entry_data = hass.data.get(DOMAIN, {}).get(entry.entry_id, {})
    coordinator = entry_data.get(COORDINATOR_KEY)
    if coordinator is None:
        return

    pictures = hass.data.get(DATA_MEAL_PICTURES)
    async_add_entities(
        [
            SpeiseplanMealImage(hass, coordinator, weekday, pictures)
            for weekday in WEEKDAYS
        ]
    )
