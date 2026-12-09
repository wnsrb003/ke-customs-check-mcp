"""Restriction / quota / KC rules."""

from __future__ import annotations

from kr_customs_check_mcp.rules import CATEGORIES, resolve_category, resolve_liquor, restrictions_for


def rules_for(category_key: str, **kwargs):
    defaults = {
        "category": CATEGORIES[category_key],
        "item_name": None,
        "quantity": 1,
        "has_wireless": False,
        "has_battery": False,
        "is_functional_cosmetic": False,
        "contains_cites_material": False,
        "is_plant_or_animal": False,
        "volume_liters": None,
        "origin_country": None,
    }
    defaults.update(kwargs)
    return restrictions_for(**defaults)


def codes(rules):
    return {rule["code"] for rule in rules}


class TestCategories:
    def test_korean_alias(self):
        assert resolve_category("전자제품").key == "electronics"
        assert resolve_category("건기식").key == "supplements"
        assert resolve_category("화장품").key == "cosmetics"
        assert resolve_category("주류").key == "alcohol"
        assert resolve_category("서적").key == "books"

    def test_unknown_falls_back_to_other(self):
        assert resolve_category("ufo-parts").key == "other"

    def test_liquor_alias(self):
        assert resolve_liquor("위스키").key == "whisky"
        assert resolve_liquor(None, item_name="글렌피딕 위스키").key == "whisky"
        assert resolve_liquor("beer").key == "beer"


class TestKC:
    def test_single_wireless_device_is_medium(self):
        rules = rules_for("electronics", has_wireless=True, quantity=1)
        assert "kc_self_use_exemption" in codes(rules)
        assert all(rule["severity"] != "high" for rule in rules)

    def test_two_wireless_devices_are_restricted(self):
        rules = rules_for("electronics", has_wireless=True, quantity=2)
        assert "kc_quantity_exceeded" in codes(rules)
        assert rules[0]["severity"] == "high"

    def test_wired_electronics_have_no_kc_rule(self):
        rules = rules_for("electronics", has_wireless=False)
        assert rules == []

    def test_battery_only_gets_low_severity_note(self):
        rules = rules_for("electronics", has_battery=True)
        assert "battery_device_check" in codes(rules)
        assert rules[0]["severity"] == "low"


class TestQuotas:
    def test_supplements_six_is_medium(self):
        rules = rules_for("supplements", quantity=6)
        assert "supplement_six_bottles" in codes(rules)

    def test_supplements_seven_is_high(self):
        rules = rules_for("supplements", quantity=7)
        assert "supplement_six_bottles_exceeded" in codes(rules)
        assert rules[0]["severity"] == "high"

    def test_supplements_are_list_clearance_excluded(self):
        rules = rules_for("supplements", quantity=1)
        assert "list_clearance_excluded_supplements" in codes(rules)

    def test_two_alcohol_bottles_is_high(self):
        rules = rules_for("alcohol", quantity=2, volume_liters=0.7)
        assert rules[0]["severity"] == "high"

    def test_one_litre_bottle_is_fine(self):
        rules = rules_for("alcohol", quantity=1, volume_liters=1.0)
        assert rules[0]["severity"] == "medium"

    def test_over_one_litre_triggers_high(self):
        rules = rules_for("alcohol", quantity=1, volume_liters=1.5)
        assert rules[0]["severity"] == "high"

    def test_tobacco_limit(self):
        assert "tobacco_limit" in codes(rules_for("tobacco", quantity=200))


class TestOtherRules:
    def test_functional_cosmetic_is_excluded(self):
        rules = rules_for("cosmetics", is_functional_cosmetic=True)
        assert "functional_cosmetic_excluded" in codes(rules)

    def test_plain_cosmetic_has_no_rule(self):
        assert rules_for("cosmetics") == []

    def test_clothing_and_books_are_clean(self):
        assert rules_for("clothing") == []
        assert rules_for("books") == []

    def test_cites_material_is_high(self):
        rules = rules_for("other", contains_cites_material=True)
        assert rules[0]["severity"] == "high"

    def test_fresh_produce_raises_quarantine_severity(self):
        rules = rules_for("food", is_plant_or_animal=True)
        assert rules[0]["severity"] == "high"

    def test_resale_flag_for_bulk_cosmetics(self):
        assert "resale_intent_flag" in codes(rules_for("cosmetics", quantity=12))

    def test_rules_sorted_by_severity(self):
        rules = rules_for("supplements", quantity=9)
        severities = [rule["severity"] for rule in rules]
        order = {"high": 0, "medium": 1, "low": 2}
        assert severities == sorted(severities, key=lambda s: order[s])

    def test_every_rule_has_both_languages_and_basis(self):
        for rule in rules_for("supplements", quantity=9):
            assert rule["title_ko"] and rule["title_en"]
            assert rule["detail_ko"] and rule["detail_en"]
            assert rule["action_ko"] and rule["action_en"]
            assert rule["basis"]
