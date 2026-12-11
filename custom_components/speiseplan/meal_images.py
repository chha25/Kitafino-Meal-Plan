"""Look up bundled photos by the names used in the meal plan."""

import csv
import logging
import re
from pathlib import Path
from unicodedata import normalize

from .const import DOMAIN

DATA_MEAL_PICTURES = f"{DOMAIN}_meal_pictures"
MEAL_PICTURE_DIRECTORY = Path(__file__).parent / "meal_pictures" / "Bilder"
_DESSERT_SUFFIX = re.compile(r"\s*\(\s*dessert\s*:[^)]*\)$")
_LOGGER = logging.getLogger(__name__)


def normalize_meal_name(meal: str) -> str:
    """Ignore formatting, a trailing dessert note, and a trailing 'oder'."""
    meal = " ".join(normalize("NFC", meal).casefold().split())
    return _DESSERT_SUFFIX.sub("", meal).removesuffix(" oder")


def load_meal_pictures() -> dict[str, Path]:
    """Read the photo catalog and its known menu variants from disk."""
    pictures: dict[str, Path] = {}
    try:
        catalog = MEAL_PICTURE_DIRECTORY.parent / "Gerichte.csv"
        with catalog.open(encoding="utf-8-sig", newline="") as catalog_file:
            for row in csv.DictReader(catalog_file, delimiter=";"):
                filename = Path(row.get("Bilddatei") or "").name
                picture = MEAL_PICTURE_DIRECTORY / filename
                if (
                    picture.suffix != ".jpg"
                    or picture.is_symlink()
                    or not picture.is_file()
                ):
                    continue

                variants = (row.get("Varianten") or "").split("|")
                names = [row.get("Gericht") or "", *variants]
                for name in names:
                    if key := normalize_meal_name(name):
                        pictures[key] = picture
    except OSError:
        _LOGGER.warning("Bundled meal pictures could not be loaded", exc_info=True)
    return pictures
