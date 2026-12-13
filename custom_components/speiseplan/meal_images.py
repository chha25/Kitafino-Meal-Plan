"""Look up bundled photos by the names used in the meal plan."""

import csv
import logging
import re
from collections import deque
from collections.abc import Iterable
from pathlib import Path
from unicodedata import combining, normalize

from .const import DOMAIN, FORBIDDEN_SECRET_MARKERS

DATA_MEAL_PICTURES = f"{DOMAIN}_meal_pictures"
MEAL_PICTURE_DIRECTORY = Path(__file__).parent / "meal_pictures" / "Bilder"
_MENU_SUFFIX = re.compile(
    r"(?:\s*\(\s*dessert\s*:(?:[^()]|\([^()]*\))*\)"
    r"|(?:\s*[,;]\s*|\s+)dessert\s*:[^()]*"
    r"|\s*,\s*(?:obst|apfelquark)"
    r"|\s+oder)$"
)
_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue"})
_COMPONENT_SEPARATOR = re.compile(r"[,;+&]|\b(?:mit|und|dazu|sowie)\b")
_MENU_ALTERNATIVE = re.compile(r"\boder\b")
_PUNCTUATION = re.compile(r"[\W_]+")
_SAUCE_ENDING = re.compile(r"(?:sauce|sugo)\b")
_COMPONENT_VARIANTS = {
    "backererbsen": "backerbsen",
    "buntemsalat": "buntersalat",
    "buntensalat": "buntersalat",
    "fusilli": "spirellinudeln",
    "gefluegelfrikadellen": "gefluegelfrikadelle",
    "geriebenemkaese": "geriebenerkaese",
    "geriebenenkaese": "geriebenerkaese",
    "haehnchenfrikassee": "gefluegelfrikassee",
    "huehnerfrikassee": "gefluegelfrikassee",
    "kaiserschmarren": "kaiserschmarrn",
    "karottengemuese": "moehrengemuese",
    "kartoffelbrei": "kartoffelpueree",
    "kartoffelgnocchis": "kartoffelgnocchi",
    "kartoffelstampf": "kartoffelpueree",
    "kloesse": "kloss",
    "knoedel": "kloss",
    "koettbullarrind": "rinderkoettbullar",
    "laugenbreze": "laugenbrezel",
    "schmetterlingsnudeln": "farfalle",
    "spiralnudeln": "spirellinudeln",
    "spirelli": "spirellinudeln",
}
_LOGGER = logging.getLogger(__name__)


def normalize_meal_name(meal: str) -> str:
    """Remove presentation whitespace and trailing menu annotations."""
    meal = " ".join(normalize("NFKC", meal).casefold().split()).rstrip(" ,.;:!?")
    while suffix := _MENU_SUFFIX.search(meal):
        meal = meal[:suffix.start()].rstrip(" ,.;:!?")
    return meal


def _normalized_key(meal: str) -> str:
    """Build a comparison key with the main dish and every side."""
    meal = normalize_meal_name(meal)
    spelling = "".join(
        char
        for char in normalize("NFKD", meal.translate(_UMLAUTS))
        if not combining(char)
    )
    spelling = _SAUCE_ENDING.sub("sosse", spelling)
    components: list[str] = []
    for part in _COMPONENT_SEPARATOR.split(spelling):
        if component := _PUNCTUATION.sub("", part):
            components.append(_COMPONENT_VARIANTS.get(component, component))

    if not components:
        return ""
    main, *sides = components
    return "|".join([main, *sorted(sides)])


def _add_picture(index: dict[str, Path | None], key: str, picture: Path) -> None:
    """Mark a shared key ambiguous when it refers to different pictures."""
    if key and index.setdefault(key, picture) != picture:
        index[key] = None


class MealPictureCatalog:
    """Resolve full menu names and explicitly cataloged fallback pictures."""

    def __init__(
        self,
        names: Iterable[tuple[str, Path]],
        *,
        variants: Iterable[tuple[str, Path]] = (),
        fallbacks: Iterable[tuple[str, Path]] = (),
        main_dishes: Iterable[tuple[str, Path]] = (),
        default_picture: Path | None = None,
    ) -> None:
        self._exact: dict[str, Path | None] = {}
        self._normalized: dict[str, Path | None] = {}
        self._fallbacks: dict[str, Path | None] = {}
        self._main_dishes: dict[str, list[tuple[frozenset[str], Path]]] = {}
        self._default_picture = default_picture
        self._reported_misses: deque[str] = deque(maxlen=256)
        for name, picture in names:
            _add_picture(self._exact, name, picture)
            _add_picture(self._normalized, _normalized_key(name), picture)
        for name, picture in variants:
            _add_picture(self._normalized, _normalized_key(name), picture)
        for name, picture in fallbacks:
            _add_picture(self._fallbacks, _normalized_key(name), picture)
        for name, picture in main_dishes:
            main, *components = _normalized_key(name).split("|")
            if main:
                self._main_dishes.setdefault(main, []).append((frozenset(components), picture))

    def find(self, meal: str) -> Path | None:
        """Return the best match, using the default for misses and ties."""
        if meal in self._exact:
            picture = self._exact[meal]
        else:
            normalized = _normalized_key(meal)
            if not normalized:
                return None
            if normalized in self._normalized:
                picture = self._normalized[normalized]
            elif normalized in self._fallbacks:
                picture = self._fallbacks[normalized]
            else:
                return self._find_main_dish(meal, normalized)
        return picture if picture is not None else self._unmatched(meal, "ambiguous")

    def _find_main_dish(self, meal: str, normalized: str) -> Path | None:
        """Require every listed main dish component and allow additional sides."""
        if _MENU_ALTERNATIVE.search(normalize_meal_name(meal)):
            return self._unmatched(meal, "unknown")

        main, *components = normalized.split("|")
        served_components = set(components)
        pictures = {
            picture
            for required, picture in self._main_dishes.get(main, ())
            if required <= served_components
        }
        if len(pictures) == 1:
            return pictures.pop()
        return self._unmatched(meal, "ambiguous" if pictures else "unknown")

    def _unmatched(self, meal: str, reason: str) -> Path | None:
        """Record the original menu name locally for later catalog maintenance."""
        if (
            meal not in self._reported_misses
            and not any(marker in meal for marker in FORBIDDEN_SECRET_MARKERS)
            and not any(marker in meal for marker in ("<", ">", "@", "://"))
        ):
            self._reported_misses.append(meal)
            _LOGGER.warning("Meal picture match %s for %r", reason, meal)
        return self._default_picture


def _catalog_picture(directory: Path, relative: Path) -> Path | None:
    """Return a local JPEG resolved relative to the CSV directory."""
    if (
        relative.is_absolute()
        or ".." in relative.parts
        or relative.suffix.lower() not in (".jpg", ".jpeg")
    ):
        return None
    picture = directory / relative
    if (
        picture.is_symlink()
        or not picture.is_file()
        or not picture.resolve().is_relative_to(directory.resolve())
    ):
        return None
    return picture


def load_meal_pictures() -> MealPictureCatalog:
    """Read direct names, variants, and fallback rules from the photo catalog."""
    directory = MEAL_PICTURE_DIRECTORY.parent
    names: list[tuple[str, Path]] = []
    variants: list[tuple[str, Path]] = []
    fallbacks: list[tuple[str, Path]] = []
    main_dishes: list[tuple[str, Path]] = []
    try:
        catalog = directory / "Gerichte.csv"
        with catalog.open(encoding="utf-8-sig", newline="") as catalog_file:
            for row in csv.DictReader(catalog_file, delimiter=";"):
                picture = _catalog_picture(directory, Path(row.get("Bilddatei") or ""))
                if picture is None:
                    continue

                names.append((row.get("Gericht") or "", picture))
                for column, entries in (
                    ("Varianten", variants),
                    ("Ausweichvarianten", fallbacks),
                    ("Hauptgericht", main_dishes),
                ):
                    entry_names = (row.get(column) or "").split("|")
                    entries.extend((name, picture) for name in entry_names if name)
    except OSError:
        _LOGGER.warning("Bundled meal pictures could not be loaded", exc_info=True)
    return MealPictureCatalog(
        names,
        variants=variants,
        fallbacks=fallbacks,
        main_dishes=main_dishes,
        default_picture=_catalog_picture(
            directory, Path(MEAL_PICTURE_DIRECTORY.name) / "standard.jpg"
        ),
    )
