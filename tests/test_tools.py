"""Tool-level integration in snapshot mode: envelopes, verdicts, language."""

from __future__ import annotations

import pytest

from kr_customs_check_mcp.tools import (
    check_combined_taxation_risk,
    check_de_minimis_and_duty,
    check_import_restrictions_and_kc,
    get_customs_exchange_rate,
)

ENVELOPE_KEYS = {"tool", "query", "verdict", "risk_level", "summary", "summary_ko",
                 "next_steps", "warnings", "disclaimer", "fx", "sources", "as_of"}


def has_hangul(text: str) -> bool:
    return any("\uac00" <= char <= "\ud7a3" for char in text)


class TestEnvelopeShape:
    async def test_duty_envelope(self, runtime):
        result = await check_de_minimis_and_duty(goods_price=120, category="clothing", shipped_from="US")
        assert set(result) >= ENVELOPE_KEYS
        assert has_hangul(result["summary_ko"])
        assert result["disclaimer"]
        assert result["sources"]

    async def test_fx_block_reports_mode_and_period(self, runtime):
        result = await check_de_minimis_and_duty(goods_price=120, category="clothing")
        assert result["fx"]["data_mode"] == "snapshot"
        assert result["fx"]["aply_bgn_dt"] == "20261206"


class TestDutyTool:
    async def test_exempt_us_order(self, runtime):
        result = await check_de_minimis_and_duty(
            goods_price=180, category="clothing", shipped_from="US", origin_country="US"
        )
        assert result["verdict"] == "exempt"
        assert result["threshold_usd"] == 200
        assert result["total_tax_krw"] == 0
        assert result["landed_cost_krw"] == result["cif_krw"]

    async def test_taxable_korean_order(self, runtime):
        result = await check_de_minimis_and_duty(
            goods_price=250, currency="USD", category="electronics", shipped_from="CN"
        )
        assert result["verdict"] == "taxable"
        assert result["taxes"]["duty"] > 0
        assert result["taxes"]["vat"] > 0
        assert result["total_tax_krw"] == result["taxes"]["total"]

    async def test_korean_category_label(self, runtime):
        result = await check_de_minimis_and_duty(goods_price=50, category="건기식", shipped_from="US")
        assert result["category"]["key"] == "supplements"
        assert result["list_clearance"] is False
        assert result["clearance_type"].startswith("일반수입신고")

    async def test_eur_order_uses_eur_rate(self, runtime):
        result = await check_de_minimis_and_duty(goods_price=150, currency="EUR", category="clothing",
                                                 shipped_from="EU", origin_country="EU")
        # 150 EUR * 1444.72 = 216,708 KRW ≈ US$163 — above $150, below the $200 US allowance (not applicable)
        assert result["verdict"] == "taxable"
        assert result["fx"]["rates"]["EUR"]["krw_per_unit"] == pytest.approx(1444.72)

    async def test_krw_payment(self, runtime):
        result = await check_de_minimis_and_duty(goods_price=150_000, currency="KRW", category="clothing",
                                                 shipped_from="JP")
        assert result["verdict"] == "exempt"  # 150,000 / 1329.32 ≈ US$113

    async def test_unknown_currency_is_unavailable(self, runtime):
        result = await check_de_minimis_and_duty(goods_price=100, currency="XYZ")
        assert result["verdict"] == "unavailable"
        assert result["sources"]

    async def test_fta_zero_duty_path(self, runtime):
        result = await check_de_minimis_and_duty(
            goods_price=400, category="clothing", shipped_from="US", origin_country="US", fta="us"
        )
        assert result["duty_rate_percent"] == 0
        assert result["taxes"]["duty"] == 0

    async def test_wireless_device_loses_200(self, runtime):
        result = await check_de_minimis_and_duty(
            goods_price=180, category="electronics", shipped_from="US", origin_country="US", has_wireless=True
        )
        assert result["threshold_usd"] == 150
        assert result["verdict"] == "taxable"
        assert any(item["code"] == "radio_waves_act" for item in result["list_clearance_exclusions"])

    async def test_liquor_self_use_only_pays_liquor_tax(self, runtime):
        result = await check_de_minimis_and_duty(
            goods_price=90, category="alcohol", liquor_type="whisky", volume_liters=0.7, shipped_from="GB"
        )
        assert result["taxes"]["duty"] == 0
        assert result["taxes"]["vat"] == 0
        assert result["taxes"]["liquor_tax"] > 0
        assert result["liquor"]["type"] == "whisky"


class TestRestrictionTool:
    async def test_supplements_seven_bottles_is_restricted(self, runtime):
        result = await check_import_restrictions_and_kc(category="supplements", quantity=7)
        assert result["verdict"] == "restricted"
        assert result["quotas"][0]["within"] is False
        assert any("6병" in rule["title_ko"] for rule in result["restrictions"])

    async def test_wireless_one_unit_is_caution(self, runtime):
        result = await check_import_restrictions_and_kc(category="electronics", has_wireless=True)
        assert result["verdict"] == "caution"
        assert result["kc"]["applies"] is True
        assert result["kc"]["quantity_ok"] is True
        assert result["list_clearance"] is False

    async def test_wireless_two_units_is_restricted(self, runtime):
        result = await check_import_restrictions_and_kc(category="electronics", has_wireless=True, quantity=2)
        assert result["verdict"] == "restricted"
        assert result["kc"]["quantity_ok"] is False

    async def test_plain_clothing_is_clear(self, runtime):
        result = await check_import_restrictions_and_kc(category="의류", quantity=2)
        assert result["verdict"] == "clear"
        assert result["restriction_count"] == 0

    async def test_alcohol_bottle_limit(self, runtime):
        result = await check_import_restrictions_and_kc(category="alcohol", quantity=2, volume_liters=0.7)
        assert result["verdict"] == "restricted"


class TestCombinedTool:
    async def test_same_waybill_high(self, runtime):
        result = await check_combined_taxation_risk(
            orders=[
                {"label": "A", "supplier": "amazon", "purchase_date": "2026-12-05", "waybill": "AWB1",
                 "amount": 100},
                {"label": "B", "supplier": "amazon", "purchase_date": "2026-12-06", "waybill": "AWB1",
                 "amount": 100},
            ]
        )
        assert result["verdict"] == "high"
        assert result["groups"][0]["total_usd"] == pytest.approx(200)

    async def test_different_suppliers_low(self, runtime):
        result = await check_combined_taxation_risk(
            orders=[
                {"label": "A", "supplier": "amazon", "purchase_date": "2026-12-05", "waybill": "1", "amount": 100},
                {"label": "B", "supplier": "iherb", "purchase_date": "2026-12-06", "waybill": "2", "amount": 100},
            ]
        )
        assert result["verdict"] == "low"

    async def test_eur_order_converted_to_usd(self, runtime):
        result = await check_combined_taxation_risk(
            orders=[
                {"label": "A", "supplier": "a", "purchase_date": "2026-12-05", "waybill": "1",
                 "amount": 100, "currency": "EUR", "shipped_from": "EU"},
                {"label": "B", "supplier": "b", "purchase_date": "2026-12-06", "waybill": "2",
                 "amount": 100, "currency": "EUR", "shipped_from": "EU"},
            ]
        )
        # 100 EUR ≈ 108.7 USD
        assert result["orders"][0]["amount_usd"] == pytest.approx(108.68, rel=1e-3)

    async def test_informational_arrival_note(self, runtime):
        result = await check_combined_taxation_risk(
            orders=[
                {"label": "A", "supplier": "a", "purchase_date": "2026-12-01", "arrival_date": "2026-12-10",
                 "amount": 100},
                {"label": "B", "supplier": "b", "purchase_date": "2026-12-02", "arrival_date": "2026-12-10",
                 "amount": 100},
            ]
        )
        assert result["verdict"] == "low"
        assert result["informational"][0]["arrival_date"] == "2026-12-10"


class TestRateTool:
    async def test_default_majors(self, runtime):
        result = await get_customs_exchange_rate()
        assert result["verdict"] == "ok"
        assert set(result["rates"]) == {"USD", "EUR", "JPY", "CNY", "GBP"}
        assert result["usd_krw"] == pytest.approx(1329.32)

    async def test_single_currency_param(self, runtime):
        result = await get_customs_exchange_rate(currency="jpy")
        assert list(result["rates"]) == ["JPY"]
        assert result["rates"]["JPY"] == pytest.approx(8.2917)

    async def test_missing_currency_reported(self, runtime):
        result = await get_customs_exchange_rate(currencies=["USD", "XYZ"])
        assert result["missing"] == ["XYZ"]
        assert any("XYZ" in warning for warning in result["warnings"])

    async def test_snapshot_warning_present(self, runtime):
        result = await get_customs_exchange_rate()
        assert result["data_mode"] == "snapshot"
        assert any("고시환율" in warning for warning in result["warnings"])
