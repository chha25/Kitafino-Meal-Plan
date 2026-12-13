"""Exercise the bundled photo catalog and its matching rules."""

import csv
import logging
from pathlib import Path

import pytest

from custom_components.speiseplan import meal_images


@pytest.fixture(scope="module")
def catalog() -> meal_images.MealPictureCatalog:
    return meal_images.load_meal_pictures()


def test_every_bundled_photo_is_reachable_by_its_catalog_names(
    catalog: meal_images.MealPictureCatalog,
) -> None:
    directory = meal_images.MEAL_PICTURE_DIRECTORY
    referenced_pictures = set()
    catalog_file = directory.parent / "Gerichte.csv"
    with catalog_file.open(encoding="utf-8-sig", newline="") as source:
        for row in csv.DictReader(source, delimiter=";"):
            picture = directory.parent / row["Bilddatei"]
            names = [row["Gericht"]]
            for column in ("Varianten", "Ausweichvarianten"):
                names.extend(filter(None, row.get(column, "").split("|")))
            for name in names:
                assert catalog.find(name) == picture, name
            referenced_pictures.add(picture)

    bundled_pictures = set(directory.rglob("*.jpg")) - {directory / "standard.jpg"}
    assert bundled_pictures <= referenced_pictures


@pytest.mark.parametrize(
    ("meal", "picture_number"),
    [
        ("Geflügelfrikadellen mit Kartoffelstampf", "01"),
        ("Hühnerfrikassee", "02"),
        ("Hähnchenfrikassee mit Reis", "02"),
        ("Rigatoni mit Gemuesebolognese sowie geriebenem Käse", "03"),
        ("Champignongeschnetzeltes (Geflügel) mit Salzkartoffeln", "04"),
        ("Gefüllte Kartoffeltaschen (Frischkäse) mit Karottengemüse", "05"),
        ("Hähnchenschnitzel – Burger", "06"),
        ("Koettbullar (Rind) mit Sauce und Nudeln (Dessert: Obst).", "07"),
        ("Geflügelfrikadelle mit Kartoffelsalat", "01"),
        ("Kartoffelgnocchi mit Tomatensugo, geriebener Käse", "08"),
        ("Kartoffelgnocchis mit Tomatensoße und geriebenen Käse (Dessert: Obst)", "08"),
        ("Wurstgulasch (Geflügel) mit Salzkartoffeln", "09"),
        ("Kaiserschmarren mit Apfelmus", "10"),
        ("Kartoffelgnocchis mit Kürbissugo und geriebenem Käse", "11"),
        ("Geflügel – Cevapcici mit Gurkendip und Fladenbrot", "12"),
        ("Schupfnudel-Hähnchenpfanne mit Kürbissoße", "16"),
        ("Spaghetti mit Tomatensoße, Dessert: Vanillequark", "28"),
        ("Spaghetti mit Tomaten-Sugo und geriebenem Käse", "28"),
        ("Fusilli mit Schinken-Sahnesoße und geriebenen Käse", "35"),
        ("Putengeschnetzeltes mit Spiralnudeln", "36"),
        ("Gabelspaghetti mit Schinken-Sahnesauce (Geflügel) dazu Eisbergsalat", "40"),
        ("Gemüse-Nudeleintopf mit Backerbsen", "41"),
        ("Köttbullar mit Soße und Nudeln, Bunter Salat", "42"),
        ("Gefüllte Kartoffeltaschen (Frischkäse) mit Béchamelgemüse", "45"),
        ("Gemüseköttbullar mit Soße und Nudeln und Knabbergemüse", "46"),
        ("Schmetterlingsnudeln mit Gemüsebolognese und geriebenem Käse", "47"),
        ("Paniertes Fischfilet mit buntem Salat, Kartoffelpüree", "49"),
        ("Geflügelragout mit Spirelli", "50"),
        ("Köttbullar (Rind) mit Soße und Reis dazu Knabbergemüse", "53"),
        ("Rinderköttbullar mit Soße und Reis dazu Knabbergemüse", "15"),
        ("Farfalle mit Tomatensugo", "54"),
        ("Farfalle mit Tomatensauce und geriebenem Käse", "54"),
        ("Kloß mit vegetarischer Bratensoße", "56"),
        ("Klöße mit vegetarischer Bratensoße", "56"),
        ("Knödel mit veg. Bratensauce", "56"),
    ],
)
def test_common_menu_variations_find_the_right_picture(
    catalog: meal_images.MealPictureCatalog, meal: str, picture_number: str
) -> None:
    picture = catalog.find(meal)
    assert picture is not None
    assert picture.name.startswith(f"{picture_number}-")


@pytest.mark.parametrize(
    "meal",
    [
        "Köttbullar (Rind) mit Soße und Kartoffeln",
        "Köttbullar (Rind) mit Reis und Sauce dazu Knabbergemüse",
        "Köttbullar (Rind) mit Soße und Nudeln, Eisbergsalat",
        "Köttbullar (Geflügel) mit Soße und Nudeln",
        "Hähnchenschnitzelburger dazu Blattsalat",
        "Geflügelfrikadelle mit Kroketten",
        "Fischstäbchen mit Kartoffelpüree und Obst",
        "Rigatoni mit Rinderbolognese und geriebenem Käse",
        "Farfalle mit Kürbissugo und geriebenem Käse",
        "Gefüllte Kartoffeltaschen (Frischkäse)",
        "Fischstäbchen mit Kartoffelpüree oder Spaghetti mit Tomatensoße",
    ],
)
def test_unknown_dishes_and_ingredient_changes_use_the_standard_picture(
    catalog: meal_images.MealPictureCatalog, meal: str
) -> None:
    assert catalog.find(meal) == meal_images.MEAL_PICTURE_DIRECTORY / "standard.jpg"


def test_plate_matches_outrank_explicit_fallbacks_and_keep_relative_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory = tmp_path / "Bilder"
    plate = directory / "Teller" / "frikadelle.jpg"
    plate.parent.mkdir(parents=True)
    plate.touch()
    fallback = directory / "frikadelle.jpg"
    fallback.touch()
    (tmp_path / "Gerichte.csv").write_text(
        "Bilddatei;Gericht;Anzahl;Ausweichvarianten\n"
        "Bilder/frikadelle.jpg;Geflügelfrikadelle;1000;"
        "Geflügelfrikadelle mit Kartoffelsalat|Geflügelfrikadelle mit Kartoffelpüree\n"
        "Bilder/Teller/frikadelle.jpg;Geflügelfrikadelle mit Kartoffelsalat;1;\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(meal_images, "MEAL_PICTURE_DIRECTORY", directory)

    catalog = meal_images.load_meal_pictures()

    assert catalog.find("Geflügelfrikadelle mit Kartoffelsalat") == plate
    assert catalog.find("Geflügelfrikadellen mit Kartoffelsalat") == plate
    assert catalog.find("Geflügelfrikadelle mit Kartoffelbrei") == fallback
    assert catalog.find("Geflügelfrikadelle mit Kroketten") is None


def test_missing_and_ambiguous_matches_use_the_default_and_log_the_menu_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    directory = tmp_path / "Bilder"
    directory.mkdir()
    first_picture = directory / "one.jpg"
    second_picture = directory / "two.jpg"
    first_picture.touch()
    second_picture.touch()
    standard = directory / "standard.jpg"
    standard.touch()
    (tmp_path / "Gerichte.csv").write_text(
        "Bilddatei;Gericht;Varianten;Ausweichvarianten\n"
        "Bilder/one.jpg;Tomaten-Suppe;Eintopf mit Reis und Blattsalat|Suppe;Suppe\n"
        "Bilder/two.jpg;Tomatensuppe;Eintopf mit Reis und Eisbergsalat|Suppe;\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(meal_images, "MEAL_PICTURE_DIRECTORY", directory)

    catalog = meal_images.load_meal_pictures()

    assert catalog.find("Eintopf mit Reis und Blattsalat") == first_picture
    assert catalog.find("Eintopf mit Reis, Eisbergsalat") == second_picture
    assert catalog.find("Tomaten-Suppe") == first_picture
    assert catalog.find("Tomatensuppe") == second_picture
    original = "Eintopf mit Reis und Knabbergemüse (Dessert: Obst)"
    with caplog.at_level(logging.WARNING, logger=meal_images.__name__):
        assert catalog.find(original) == standard
        assert catalog.find(original) == standard
        assert catalog.find("Tomaten – Suppe") == standard
        assert catalog.find("Suppe") == standard
        assert catalog.find("<span>Gemüsesuppe</span>") == standard
        assert catalog.find("") is None

    assert sum(original in message for message in caplog.messages) == 1
    assert any("Tomaten – Suppe" in message for message in caplog.messages)
    assert all("<span>" not in message for message in caplog.messages)


@pytest.mark.parametrize("dessert", ["Obst", "Apfelquark"])
def test_known_unlabelled_dessert_is_a_comma_suffix(
    catalog: meal_images.MealPictureCatalog, dessert: str
) -> None:
    picture = catalog.find(f"Fischstäbchen mit Kartoffelpüree, {dessert} oder")
    assert picture == (
        meal_images.MEAL_PICTURE_DIRECTORY / "31-fischstabchen-mit-kartoffelpuree.jpg"
    )


def test_catalog_specific_sauces_take_priority_over_an_ambiguous_synonym() -> None:
    sugo_photo = Path("sugo.jpg")
    sosse_photo = Path("sosse.jpg")
    catalog = meal_images.MealPictureCatalog(
        [("Nudeln mit Tomatensugo", sugo_photo), ("Nudeln mit Tomatensoße", sosse_photo)]
    )

    assert catalog.find("Nudeln mit Tomatensugo") == sugo_photo
    assert catalog.find("Nudeln mit Tomatensoße") == sosse_photo
    assert catalog.find("Nudeln mit Tomatensauce") is None
