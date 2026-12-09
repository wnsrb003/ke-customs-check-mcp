"""Duty arithmetic: threshold, CIF, duty/VAT/liquor/excise chains."""

from __future__ import annotations

import pytest

from kr_customs_check_mcp.calc import compute_duty, liquor_tax_amount
from kr_customs_check_mcp.rules import CATEGORIES, LIQUOR_TYPES

USD_KRW = 1329.32


def quote(category_key: str, price: float, **kwargs):
    return compute_duty(
        category=CATEGORIES[category_key],
        currency=kwargs.pop("currency", "USD"),
        goods_price=price,
        krw_per_unit=kwargs.pop("krw_per_unit", USD_KRW),
        usd_krw=kwargs.pop("usd_krw", USD_KRW),
        **kwargs,
    )


class TestThreshold:
    def test_us_origin_express_gets_200(self):
        result = quote("clothing", 180, shipped_from="US", origin_country="US")
        assert result.threshold_usd == 200
        assert result.tax_exempt is True
        assert result.list_clearance is True

    def test_other_origin_gets_150(self):
        result = quote("clothing", 180, shipped_from="CN", origin_country="CN")
        assert result.threshold_usd == 150
        assert result.tax_exempt is False

    def test_us_shipped_but_foreign_origin_stays_150(self):
        result = quote("clothing", 180, shipped_from="US", origin_country="CN")
        assert result.threshold_usd == 150
        assert result.tax_exempt is False
        assert any("원산지" in warning for warning in result.warnings)

    def test_list_clearance_excluded_item_cannot_use_200(self):
        result = quote("supplements", 180, shipped_from="US", origin_country="US")
        assert result.list_clearance is False
        assert result.threshold_usd == 150
        assert result.tax_exempt is False
        assert any("200달러" in warning for warning in result.warnings)

    def test_international_shipping_not_counted_for_threshold(self):
        result = quote("clothing", 145, shipped_from="CN", intl_shipping=60)
        assert result.goods_value_usd == pytest.approx(145.0)
        assert result.tax_exempt is True

    def test_exact_threshold_is_exempt(self):
        result = quote("clothing", 150, shipped_from="CN")
        assert result.tax_exempt is True

    def test_one_cent_over_is_taxable(self):
        result = quote("clothing", 150.01, shipped_from="CN")
        assert result.tax_exempt is False


class TestTaxChain:
    def test_clothing_duty_and_vat(self):
        result = quote("clothing", 160, shipped_from="CN", intl_shipping=20)
        cif = 180 * USD_KRW  # 239,277.60
        assert result.cif_krw == pytest.approx(cif)
        assert result.taxes["duty"] == round(cif * 0.13)  # 31,106
        assert result.taxes["vat"] == round((cif + result.taxes["duty"]) * 0.10)  # 27,038
        assert result.taxes["total"] == result.taxes["duty"] + result.taxes["vat"]
        assert result.landed_cost_krw == result.cif_krw + result.taxes["total"]

    def test_books_are_duty_free_and_vat_exempt(self):
        result = quote("books", 200, shipped_from="US", origin_country="US")
        assert result.tax_exempt is True
        assert result.taxes["total"] == 0

    def test_books_over_limit_have_no_vat(self):
        result = quote("books", 300, shipped_from="CN")
        assert result.taxes["duty"] == 0
        assert result.taxes["vat"] == 0

    def test_fta_zero_rate(self):
        result = quote("clothing", 300, shipped_from="US", origin_country="US", fta_claim="us")
        assert result.duty_rate == 0.0
        assert result.taxes["duty"] == 0
        assert result.taxes["vat"] > 0

    def test_fta_origin_mismatch_keeps_mfn_rate(self):
        result = quote("clothing", 300, shipped_from="US", origin_country="CN", fta_claim="us")
        assert result.duty_rate == 0.13
        assert any("FTA" in warning for warning in result.warnings)

    def test_duty_rate_override_in_percent(self):
        result = quote("electronics", 300, shipped_from="CN", duty_rate_override=0.0)
        assert result.taxes["duty"] == 0

    def test_luxury_bag_excise_subtracts_two_million(self):
        result = quote("bag", 3000, shipped_from="EU", origin_country="EU")
        cif = 3000 * USD_KRW
        duty = round(cif * 0.08)
        excise = (cif + duty - 2_000_000) * 0.20
        assert result.taxes["individual_consumption_tax"] == round(excise)
        assert result.taxes["rural_special_tax"] == round(excise * 0.10)
        assert result.taxes["education_tax"] == round(excise * 0.30)


class TestLiquor:
    def test_whisky_one_bottle_under_limit_pays_only_liquor_tax(self):
        result = quote("alcohol", 100, shipped_from="GB", origin_country="GB", liquor=LIQUOR_TYPES["whisky"],
                       quantity=1, volume_liters=0.7)
        cif = 100 * USD_KRW  # 132,932
        assert result.tax_exempt is True
        assert result.taxes["duty"] == 0
        assert result.taxes["vat"] == 0
        assert result.taxes["liquor_tax"] == round(cif * 0.72)  # 95,711
        assert result.taxes["education_tax"] == round(cif * 0.72 * 0.30)  # 28,713
        assert result.taxes["total"] > 100_000

    def test_whisky_two_bottles_are_fully_taxed(self):
        result = quote("alcohol", 100, shipped_from="GB", liquor=LIQUOR_TYPES["whisky"], quantity=2)
        cif = 100 * USD_KRW
        duty_unrounded = cif * 0.20
        assert result.tax_exempt is False
        assert result.taxes["duty"] == round(duty_unrounded)
        assert result.taxes["liquor_tax"] == round((cif + duty_unrounded) * 0.72)
        assert any("자가사용" in warning for warning in result.warnings)

    def test_beer_is_taxed_per_litre(self):
        result = quote("alcohol", 40, shipped_from="JP", liquor=LIQUOR_TYPES["beer"], quantity=1, volume_liters=0.5)
        assert result.taxes["liquor_tax"] == round(0.5 * 885.7)  # 443
        assert result.taxes["education_tax"] == round(0.5 * 885.7 * 0.30)  # 133

    def test_beer_without_volume_warns_and_assumes_half_litre(self):
        result = quote("alcohol", 40, shipped_from="JP", liquor=LIQUOR_TYPES["beer"], quantity=1)
        assert any("0.5" in warning for warning in result.warnings)

    def test_liquor_tax_amount_ad_valorem(self):
        assert liquor_tax_amount(100_000, 20_000, LIQUOR_TYPES["wine"]) == pytest.approx(36_000)


class TestKitchenSink:
    def test_krw_input(self):
        result = compute_duty(
            category=CATEGORIES["clothing"],
            currency="KRW",
            goods_price=200_000,
            krw_per_unit=1.0,
            usd_krw=USD_KRW,
        )
        assert result.goods_value_usd == pytest.approx(200_000 / USD_KRW, rel=1e-6)
        assert result.tax_exempt is False

    def test_tobacco_is_not_estimated(self):
        result = quote("tobacco", 50, shipped_from="US")
        assert result.verdict == "partial"
        assert result.taxes["total"] == 0
        assert any("담배" in warning for warning in result.warnings)

    def test_near_limit_warning(self):
        result = quote("clothing", 148, shipped_from="CN")
        assert any("근접" in warning for warning in result.warnings)


class TestAgainstCustomsCalculator:
    """Numbers reproduced from 관세청 '해외직구물품 예상세액 조회' on 2026-12-09.

    The service rounds to the won and applies 기본세율 for '기본관세'; these two cases
    were read off the actual result table, so they pin the whole tax chain.
    """

    def test_apparel_300000_matches_customs_result(self):
        result = compute_duty(
            category=CATEGORIES["clothing"],
            currency="KRW",
            goods_price=300_000,
            krw_per_unit=1.0,
            usd_krw=1329.32,
            shipped_from="CN",
        )
        assert result.taxes["duty"] == 39_000
        assert result.taxes["vat"] == 33_900
        assert result.taxes["total"] == 72_900

    def test_whisky_300000_at_basic_30_percent_matches_customs_result(self):
        result = compute_duty(
            category=CATEGORIES["alcohol"],
            currency="KRW",
            goods_price=300_000,
            krw_per_unit=1.0,
            usd_krw=1329.32,
            shipped_from="GB",
            liquor=LIQUOR_TYPES["whisky"],
            quantity=2,  # over the 1-bottle allowance → fully taxed, as in the calculator
            duty_rate_override=0.30,
        )
        assert result.taxes["duty"] == 90_000
        assert result.taxes["liquor_tax"] == 280_800
        assert result.taxes["education_tax"] == 84_240
        assert result.taxes["vat"] == 75_504
        assert result.taxes["total"] == 530_544
