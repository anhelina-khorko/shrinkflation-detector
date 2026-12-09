import pytest

from shrinkflation.parsing import (
    compact_text,
    editor_type,
    format_quantity,
    ingredient_words,
    is_valid_ean,
    normalize_text,
    parse_quantity,
    pct_change,
    text_similarity,
)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("1 kg", (1000.0, "g")),
        ("500g", (500.0, "g")),
        ("2 x 250 ml", (500.0, "ml")),
        ("6x33cl", (1980.0, "ml")),
        ("4 × 125 g", (500.0, "g")),
        ("1,5 l", (1500.0, "ml")),
        ("0.75L", (750.0, "ml")),
        ("500 g (10 x 50 g)", (500.0, "g")),
        ("12 fl oz (355 ml)", (355.0, "ml")),
        ("16 oz", (453.592, "g")),
        ("250 ml x 2", (500.0, "ml")),
        ("1 000 g", (1000.0, "g")),
        ("400 г", (400.0, "g")),
        ("1 л", (1000.0, "ml")),
        ("330 mL e", (330.0, "ml")),
        ("Net wt. 200 grams", (200.0, "g")),
        ("25 cl", (250.0, "ml")),
    ],
)
def test_parse_quantity(text, expected):
    value, unit = parse_quantity(text)
    assert unit == expected[1]
    assert value == pytest.approx(expected[0], rel=1e-4)


@pytest.mark.parametrize("text", [None, "", "1pcs", "150", "6 pieces", "0 g", "family pack"])
def test_parse_quantity_returns_none(text):
    assert parse_quantity(text) is None


def test_format_quantity():
    assert format_quantity(1500.0, "g") == "1.5 kg"
    assert format_quantity(330.0, "ml") == "330 ml"
    assert format_quantity(None, "g") is None


@pytest.mark.parametrize(
    "code, valid",
    [
        ("5449000000996", True),
        ("3017620422003", True),
        ("96385074", True),
        ("036000291452", True),
        ("5449000000997", False),
        ("123", False),
        ("12345678901234", False),
        ("abcdefghijklm", False),
        (None, False),
    ],
)
def test_is_valid_ean(code, valid):
    assert is_valid_ean(code) is valid


def test_normalize_and_compact_text():
    assert normalize_text("Sucre, LAIT entier (12,5%).") == "sucre lait entier 12 5%"
    assert normalize_text("Lait <span class=\"allergen\">écrémé</span>") == "lait ecreme"
    assert compact_text("Lait écrémé, sucre.") == compact_text("lait ecreme sucre")


def test_text_similarity():
    assert text_similarity("milk, sugar, cocoa", "Milk; sugar; cocoa.") == 1.0
    assert text_similarity("milk, sugar, cocoa", "milk, sweetener, cocoa butter, emulsifier") < 0.9
    assert text_similarity(None, None) == 1.0


def test_ingredient_words_ignores_numbers():
    assert ingredient_words("Sugar 45%, cocoa 30 %") == {"sugar", "cocoa"}


def test_pct_change():
    assert pct_change(500, 450) == -10.0
    assert pct_change(0, 5) is None
    assert pct_change(None, 5) is None


@pytest.mark.parametrize(
    "editor, kind",
    [
        ("org-database-usda", "producer"),
        ("new-nutrition-bot", "bot"),
        ("packbot", "bot"),
        ("roboto-app", "bot"),
        ("kiliweb", "app"),
        ("smoothie-app", "app"),
        ("teolemon", "contributor"),
        ("abbott", "contributor"),
        (None, "unknown"),
    ],
)
def test_editor_type(editor, kind):
    assert editor_type(editor) == kind
