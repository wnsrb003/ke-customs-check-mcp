"""합산과세 grouping logic."""

from __future__ import annotations

from kr_customs_check_mcp.combined import analyze


def order(label: str, usd: float, **kwargs):
    base = {
        "label": label,
        "supplier": "amazon",
        "purchase_date": "2026-12-01",
        "arrival_date": "2026-12-10",
        "waybill": None,
        "amount_usd": usd,
        "threshold_usd": 150.0,
    }
    base.update(kwargs)
    return base


class TestGrounds:
    def test_same_waybill_is_high(self):
        result = analyze(
            [
                order("A", 100, waybill="AWB-1"),
                order("B", 90, waybill="AWB-1", purchase_date="2026-12-02"),
            ]
        )
        assert result["verdict"] == "high"
        assert result["groups"][0]["ground"] == "same_waybill"

    def test_same_supplier_same_day_is_high(self):
        result = analyze(
            [
                order("A", 100, waybill="AWB-1"),
                order("B", 80, waybill="AWB-2"),
            ]
        )
        assert result["verdict"] == "high"
        assert result["groups"][0]["ground"] == "same_supplier_same_day"

    def test_same_arrival_day_only_is_not_combined(self):
        result = analyze(
            [
                order("A", 100, supplier="amazon", purchase_date="2026-12-01", arrival_date="2026-12-10"),
                order("B", 120, supplier="iherb", purchase_date="2026-12-03", arrival_date="2026-12-10"),
            ]
        )
        assert result["groups"] == []
        assert result["verdict"] == "low"
        assert result["informational"][0]["applies"] is False
        assert "2022-11-17" in result["current_rule_ko"]

    def test_different_dates_and_suppliers_are_safe(self):
        result = analyze(
            [
                order("A", 140, supplier="amazon", purchase_date="2026-12-01", waybill="A"),
                order("B", 140, supplier="amazon", purchase_date="2026-12-05", waybill="B"),
            ]
        )
        assert result["groups"] == []
        assert result["verdict"] == "low"

    def test_split_under_limit_still_combined(self):
        result = analyze(
            [
                order("A", 140, waybill="one"),
                order("B", 140, waybill="one", purchase_date="2026-12-02"),
                order("C", 140, waybill="one", purchase_date="2026-12-03"),
            ]
        )
        group = result["groups"][0]
        assert group["count"] == 3
        assert group["total_usd"] == 420
        assert group["risk"] == "high"

    def test_single_order_never_forms_a_group(self):
        result = analyze([order("A", 140)])
        assert result["groups"] == []
        assert result["order_count"] == 1

    def test_group_just_under_limit_is_medium(self):
        result = analyze([order("A", 70, waybill="w"), order("B", 70, waybill="w")])
        assert result["groups"][0]["risk"] == "medium"

    def test_group_over_limit_with_us_threshold(self):
        result = analyze(
            [
                order("A", 120, waybill="w", threshold_usd=200),
                order("B", 70, waybill="w", threshold_usd=200),
            ]
        )
        assert result["groups"][0]["threshold_usd"] == 200
        assert result["groups"][0]["risk"] == "medium"  # 190 of 200 = inside the 90% caution band


class TestRecommendations:
    def test_waybill_advice(self):
        result = analyze([order("A", 100, waybill="w"), order("B", 100, waybill="w")])
        actions = " ".join(rec["action_ko"] for rec in result["recommendations"])
        assert "운송장" in actions

    def test_supplier_day_advice(self):
        result = analyze([order("A", 100, waybill="a"), order("B", 100, waybill="b")])
        actions = " ".join(rec["action_ko"] for rec in result["recommendations"])
        assert "구매일" in actions

    def test_clean_case_says_no_ground(self):
        result = analyze(
            [
                order("A", 100, supplier="a", purchase_date="2026-12-01", waybill="1"),
                order("B", 100, supplier="b", purchase_date="2026-12-02", waybill="2"),
            ]
        )
        assert "해당하지 않습니다" in result["recommendations"][0]["action_ko"]

    def test_above_limit_order_is_called_out(self):
        result = analyze(
            [
                order("A", 260, supplier="a", purchase_date="2026-12-01", waybill="1"),
                order("B", 100, supplier="b", purchase_date="2026-12-02", waybill="2"),
            ]
        )
        actions = " ".join(rec["action_ko"] for rec in result["recommendations"])
        assert "한도를 넘은 주문" in actions
        assert result["orders"][0]["under_limit"] is False
