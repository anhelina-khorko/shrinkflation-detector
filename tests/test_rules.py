import pytest

from shrinkflation.ai.prompt import describe
from shrinkflation.ai.rules import (
    CORRECTION,
    FORMATTING,
    NOISE,
    PACK_SIZE,
    REFORMULATION,
    baseline_label,
    rule_label,
)


def event(**kwargs):
    base = {
        "event_id": "e1",
        "field": "sugars_100g",
        "field_group": "nutrients",
        "old_value": "12.0",
        "new_value": "9.5",
        "pct_change": -20.8,
        "fields_changed_in_version": 3,
        "is_reverted": False,
        "is_unit_or_decimal_slip": False,
        "is_zero_filled": False,
        "is_formatting_only": False,
        "lang_changed": False,
        "is_reformulation_candidate": True,
        "editor_type": "producer",
        "editor": "org-brand",
    }
    base.update(kwargs)
    return base


@pytest.mark.parametrize(
    "kwargs, expected",
    [
        ({"is_reverted": True}, (CORRECTION, "reverted_within_7_days")),
        ({"is_unit_or_decimal_slip": True}, (CORRECTION, "unit_or_decimal_slip")),
        ({"is_zero_filled": True}, (CORRECTION, "zero_filled")),
        ({"field": "product_name", "field_group": "identity", "is_formatting_only": True}, (FORMATTING, "formatting_only")),
        ({"field": "ingredients_text", "field_group": "ingredients", "lang_changed": True}, (FORMATTING, "language_changed")),
        ({"field": "brands", "field_group": "identity"}, (CORRECTION, "identity_edit")),
        ({"field": "category", "field_group": "identity"}, (NOISE, "category_reassigned")),
        ({"field": "nutriscore_grade", "field_group": "nutriscore"}, (NOISE, "nutriscore_derived")),
        ({"is_reformulation_candidate": False}, (NOISE, "below_threshold")),
        ({"field": "quantity", "field_group": "pack_size", "pct_change": -1.5}, (NOISE, "below_threshold")),
        ({"field": "quantity", "field_group": "pack_size", "pct_change": -10.0, "fields_changed_in_version": 1}, (PACK_SIZE, "quantity_only_change")),
        ({"field": "quantity", "field_group": "pack_size", "pct_change": -75.0, "fields_changed_in_version": 1}, (None, None)),
        ({}, (None, None)),
    ],
)
def test_rule_label(kwargs, expected):
    assert rule_label(event(**kwargs)) == expected


def test_baseline_always_returns_a_label():
    assert baseline_label(event()) == REFORMULATION
    assert baseline_label(event(field="quantity", field_group="pack_size", pct_change=-75.0)) == PACK_SIZE
    assert baseline_label(event(field="additives", field_group="additives", is_reformulation_candidate=False)) == NOISE


def test_describe_contains_values_and_context():
    text = describe(event(product_name="Cocoa Pebbles", brands="Post", category="Breakfast cereals"),
                    ["energy, kcal per 100 g 390 -> 380"])
    assert "sugars, g per 100 g" in text
    assert "Old value: 12.0" in text and "New value: 9.5" in text
    assert "-20.8%" in text
    assert "energy, kcal per 100 g 390 -> 380" in text
    assert "producer (org-brand)" in text
