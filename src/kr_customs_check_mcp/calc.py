"""Duty / VAT / liquor-tax arithmetic for a single overseas direct-purchase order.

The order of operations follows the customs service's own explanation
(customs.go.kr 해외직구물품 예상세액 조회):

    관세        = 과세가격 × 관세율
    개별소비세  = (과세가격 + 관세 − 기준가격) × 개별소비세율
    주세        = (과세가격 + 관세) × 주세율   (맥주는 L당 종량)
    교육세      = 주세 × 10/30% 또는 개별소비세 × 30%
    농어촌특별세 = 개별소비세 × 10%
    부가세      = (과세가격 + 관세 + 개소세 + 주세 + 교육세 + 농특세) × 10%

Two figures matter and they are not the same:

    물품가격  goods + costs inside the sending country      → decides the $150/$200 exemption
    과세가격  물품가격 + international freight + insurance   → the tax base once it is taxable
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .rules import (
    DE_MINIMIS_DEFAULT_USD,
    DE_MINIMIS_US_SPECIAL_USD,
    THRESHOLD_BASIS_EN,
    THRESHOLD_BASIS_KO,
    Category,
    LiquorRule,
)

VAT_RATE = 0.10
EXCISE_EDUCATION_RATE = 0.30
EXCISE_RURAL_RATE = 0.10


def _won(value: float) -> int:
    """Round to whole won (customs rounds to the won)."""
    return int(round(value))


@dataclass
class DutyQuote:
    verdict: str
    risk_level: str
    threshold_usd: float
    goods_value_usd: float
    goods_value_krw: float
    cif_krw: float
    clearance_type: str
    list_clearance: bool
    list_clearance_exclusions: list[dict[str, Any]]
    tax_exempt: bool
    duty_rate: float
    duty_rate_basis_ko: str
    duty_rate_basis_en: str
    taxes: dict[str, int]
    total_tax_krw: int
    landed_cost_krw: int
    effective_tax_rate_percent: float
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    components: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict,
            "risk_level": self.risk_level,
            "threshold_usd": self.threshold_usd,
            "threshold_basis_ko": THRESHOLD_BASIS_KO,
            "threshold_basis_en": THRESHOLD_BASIS_EN,
            "goods_value_usd": round(self.goods_value_usd, 2),
            "goods_value_krw": _won(self.goods_value_krw),
            "cif_krw": _won(self.cif_krw),
            "clearance_type": self.clearance_type,
            "list_clearance": self.list_clearance,
            "list_clearance_exclusions": self.list_clearance_exclusions,
            "tax_exempt": self.tax_exempt,
            "duty_rate_percent": round(self.duty_rate * 100, 2),
            "duty_rate_basis_ko": self.duty_rate_basis_ko,
            "duty_rate_basis_en": self.duty_rate_basis_en,
            "taxes": self.taxes,
            "total_tax_krw": self.total_tax_krw,
            "landed_cost_krw": _won(self.landed_cost_krw),
            "total_cost_krw": _won(self.landed_cost_krw),
            "effective_tax_rate_percent": round(self.effective_tax_rate_percent, 2),
            "warnings": self.warnings,
            "notes": self.notes,
            "components": self.components,
        }


def compute_duty(
    *,
    category: Category,
    currency: str,
    goods_price: float,
    domestic_shipping: float = 0.0,
    domestic_tax: float = 0.0,
    intl_shipping: float = 0.0,
    insurance: float = 0.0,
    quantity: int = 1,
    volume_liters: float | None = None,
    liquor: LiquorRule | None = None,
    shipped_from: str | None = None,
    origin_country: str | None = None,
    fta_claim: str = "none",
    duty_rate_override: float | None = None,
    krw_per_unit: float,
    usd_krw: float,
    has_wireless: bool = False,
) -> DutyQuote:
    warnings: list[str] = []
    notes: list[str] = list(category.notes_ko)
    notes_en: list[str] = list(category.notes_en)

    # ---- amounts -----------------------------------------------------------
    # 물품가격: goods + costs incurred inside the sending country (sales tax, inland freight).
    goods_local = goods_price + domestic_shipping + domestic_tax
    goods_krw = goods_local * krw_per_unit
    goods_usd = goods_krw / usd_krw if usd_krw else 0.0
    # 국제운임·보험료: excluded from 물품가격, but part of 과세가격 once taxable.
    cargo_krw = (intl_shipping + insurance) * krw_per_unit
    cif_krw = goods_krw + cargo_krw

    # ---- 목록통관 -----------------------------------------------------------
    exclusions: list[dict[str, Any]] = []
    if not category.list_clearance and category.exclusion_ko:
        exclusions.append({"code": f"category_{category.key}", "reason_ko": category.exclusion_ko,
                           "reason_en": category.exclusion_en})
    if category.key == "electronics" and has_wireless:
        exclusions.append({
            "code": "radio_waves_act",
            "reason_ko": "전파법 대상 방송통신기자재는 목록통관 배제(특송물품 고시 별표1 제11호)",
            "reason_en": "Radio-Waves-Act devices are excluded from list clearance (express notice Annex 1 §11)",
        })
    if category.key == "cosmetics":
        # Functional cosmetics are excluded, but that is an item-level fact the caller must state;
        # the restrictions tool asks for it explicitly.
        pass
    list_clearance = not exclusions

    # ---- threshold ---------------------------------------------------------
    us_special = (shipped_from or "").upper() == "US" and (origin_country or shipped_from or "").upper() == "US"
    threshold = DE_MINIMIS_US_SPECIAL_USD if (list_clearance and us_special) else DE_MINIMIS_DEFAULT_USD
    if us_special and not list_clearance:
        warnings.append(
            "미국산 특송이라도 목록통관 배제 품목이면 200달러 특례가 아니라 150달러 기준입니다. "
            "/ The $200 KORUS express allowance does not apply once the item is excluded from list clearance."
        )
    if shipped_from and shipped_from.upper() == "US" and (origin_country or "US").upper() != "US":
        warnings.append(
            "미국에서 발송됐지만 원산지가 미국이 아니면(예: 중국산) 200달러가 아니라 150달러 기준입니다. "
            "/ Shipped from the US but not US-origin, so the $150 limit applies."
        )

    # 주류: 자가사용 기준(1병·1L 이하)을 넘으면 금액과 무관하게 과세된다.
    liquor_self_use = True
    if category.key == "alcohol" and liquor is not None:
        liquor_self_use = quantity <= 1 and (volume_liters is None or volume_liters <= 1.0)

    tax_exempt = goods_usd <= threshold + 1e-9
    if category.key == "alcohol" and liquor is not None and not liquor_self_use:
        tax_exempt = False
    clearance_type = "목록통관" if list_clearance else "일반수입신고"
    if tax_exempt and not list_clearance:
        clearance_type = "일반수입신고(면세)"

    # ---- duty rate ---------------------------------------------------------
    if liquor is not None and category.key == "alcohol":
        base_rate = liquor.duty_rate
        basis_ko = (
            f"{liquor.label_ko} 관세 {liquor.duty_rate * 100:.0f}%(WTO 협정세율 기준). "
            "관세청 예상세액 조회의 '기본관세'는 기본세율(위스키 30% 등)이라 값이 더 커질 수 있습니다."
        )
        basis_en = (
            f"{liquor.label_ko} duty {liquor.duty_rate * 100:.0f}% (WTO bound rate). The customs calculator's "
            "'기본관세' uses the higher basic rate (e.g. 30% for whisky)."
        )
    else:
        base_rate = category.duty_rate
        basis_ko = category.duty_rate_basis_ko
        basis_en = category.duty_rate_basis_en

    duty_rate = base_rate
    claim = (fta_claim or "none").strip().lower()
    if duty_rate_override is not None:
        duty_rate = max(0.0, min(2.0, float(duty_rate_override)))
        basis_ko = f"호출자가 지정한 관세율 {duty_rate * 100:.1f}%"
        basis_en = f"caller-supplied duty rate {duty_rate * 100:.1f}%"
    elif claim in {"us", "eu", "gb", "fta", "auto"}:
        origin = (origin_country or shipped_from or "").upper()
        eligible = {
            "us": origin == "US",
            "eu": origin == "EU",
            "gb": origin == "GB",
            "fta": origin in {"US", "EU", "GB"},
            "auto": origin in {"US", "EU", "GB"},
        }[claim]
        if eligible:
            duty_rate = 0.0
            basis_ko = "FTA 협정세율 0%(원산지증명 전제)"
            basis_en = "FTA preferential rate 0% (origin proof required)"
        else:
            warnings.append(
                f"FTA({claim})를 주장했지만 원산지({origin or '불명'})가 맞지 않아 기본세율을 적용했습니다. "
                "/ FTA was claimed but the origin does not match, so the MFN rate was used."
            )

    # ---- taxes -------------------------------------------------------------
    taxes = {
        "duty": 0,
        "individual_consumption_tax": 0,
        "liquor_tax": 0,
        "education_tax": 0,
        "rural_special_tax": 0,
        "vat": 0,
        "total": 0,
    }

    if not category.tax_supported:
        warnings.append(
            "담배는 종량세(개별소비세·담배소비세·지방교육세) 구조라 세액을 계산하지 않았습니다. "
            "/ Tobacco uses volume-based taxes; no amount was computed."
        )

    if category.tax_supported:
        if tax_exempt:
            if category.key == "alcohol" and liquor is not None:
                # 관세·부가세만 면세, 주세·교육세는 부과.
                liquor_tax = liquor_tax_amount(
                    cif_krw, 0.0, liquor, quantity=quantity, volume_liters=volume_liters
                )
                education = liquor_tax * liquor.education_rate
                taxes["liquor_tax"] = _won(liquor_tax)
                taxes["education_tax"] = _won(education)
                notes.append(
                    "주류는 150달러 이하 면세여도 주세·교육세가 부과됩니다. / Liquor tax and education tax "
                    "are charged even under the $150 exemption."
                )
            # 그 밖의 품목: 면세
        else:
            duty = cif_krw * duty_rate
            taxes["duty"] = _won(duty)

            excise = 0.0
            if category.excise_rate:
                excise_base = cif_krw + duty - category.excise_threshold_krw
                excise = max(0.0, excise_base) * category.excise_rate
                taxes["individual_consumption_tax"] = _won(excise)
                taxes["education_tax"] = _won(excise * EXCISE_EDUCATION_RATE)
                taxes["rural_special_tax"] = _won(excise * EXCISE_RURAL_RATE)
            elif category.key == "alcohol" and liquor is not None:
                liquor_tax = liquor_tax_amount(
                    cif_krw, duty, liquor, quantity=quantity, volume_liters=volume_liters
                )
                taxes["liquor_tax"] = _won(liquor_tax)
                taxes["education_tax"] = _won(liquor_tax * liquor.education_rate)

            vat_base = (
                cif_krw
                + taxes["duty"]
                + taxes["individual_consumption_tax"]
                + taxes["liquor_tax"]
                + taxes["education_tax"]
                + taxes["rural_special_tax"]
            )
            if not category.vat_exempt:
                taxes["vat"] = _won(vat_base * VAT_RATE)

        taxes["total"] = sum(v for k, v in taxes.items() if k != "total")

    # ---- warnings ----------------------------------------------------------
    if (
        category.key == "alcohol"
        and liquor is not None
        and (quantity > 1 or (volume_liters is not None and volume_liters > 1.0))
    ):
        warnings.append(
            "주류 자가사용 기준(1병·1L 이하)을 넘어 관세·부가세까지 과세했습니다. "
            "/ Duty and VAT were applied because the 1-bottle/1-L self-use limit is exceeded."
        )
    if category.key == "alcohol" and liquor is not None and liquor.key == "beer" and volume_liters is None:
        warnings.append(
            "맥주 주세는 L당 종량세입니다. volume_liters를 주지 않아 병당 0.5L로 가정했습니다. "
            "/ Beer tax is per litre; assumed 0.5 L per bottle because volume_liters was not given."
        )
    if not tax_exempt and cargo_krw > 0:
        warnings.append(
            f"면세 한도를 넘어 국제운임·보험료 {_won(cargo_krw):,}원까지 과세표준에 포함됐습니다. "
            "/ International freight and insurance are taxed once the limit is exceeded."
        )
    if 0 < (threshold - goods_usd) <= max(5.0, threshold * 0.05):
        warnings.append(
            f"물품가격이 한도(US${threshold:.0f})에 근접합니다(US${goods_usd:.2f}). 조금만 넘으면 면세가 아니라 "
            "전액 과세로 바뀝니다. / Very close to the US$"
            f"{threshold:.0f} limit; crossing it makes the whole shipment taxable."
        )
    if tax_exempt and list_clearance:
        warnings.append(
            "면세는 '물품가격' 기준입니다. 국제배송비를 더한 결제액이 150달러를 넘어도 물품가격이 이하면 면세입니다. "
            "/ The limit uses the goods price, not the total you pay including international shipping."
        )
    if claim in {"us", "eu", "gb"} and duty_rate == 0.0:
        notes.append(
            "FTA 0%는 판매자의 원산지증명(상업송장 문구)이 있어야 인정됩니다. 개인 직구에서는 드물게 적용됩니다. "
            "/ The FTA zero rate needs the seller's origin statement, which individual orders rarely carry."
        )
    notes.extend(notes_en)

    total_tax = taxes["total"]
    landed = cif_krw + total_tax
    effective = (total_tax / cif_krw * 100) if cif_krw else 0.0

    verdict = "exempt" if tax_exempt else "taxable"
    if not category.tax_supported:
        verdict = "partial"
    risk = "low" if tax_exempt and category.tax_supported else ("medium" if category.tax_supported else "unknown")
    if taxes["total"] and category.key == "alcohol":
        risk = "high"

    return DutyQuote(
        verdict=verdict,
        risk_level=risk,
        threshold_usd=threshold,
        goods_value_usd=goods_usd,
        goods_value_krw=goods_krw,
        cif_krw=cif_krw,
        clearance_type=clearance_type,
        list_clearance=list_clearance,
        list_clearance_exclusions=exclusions,
        tax_exempt=tax_exempt,
        duty_rate=duty_rate,
        duty_rate_basis_ko=basis_ko,
        duty_rate_basis_en=basis_en,
        taxes=taxes,
        total_tax_krw=total_tax,
        landed_cost_krw=landed,
        effective_tax_rate_percent=effective,
        warnings=warnings,
        notes=notes,
        components={
            "goods_price": goods_price,
            "domestic_shipping": domestic_shipping,
            "domestic_tax": domestic_tax,
            "intl_shipping": intl_shipping,
            "insurance": insurance,
            "goods_value_krw": _won(goods_krw),
            "international_costs_krw": _won(cargo_krw),
            "cif_krw": _won(cif_krw),
            "liquor_self_use": (liquor_self_use if category.key == "alcohol" else None),
            "volume_liters": volume_liters,
            "quantity": quantity,
        },
    )


def liquor_tax_amount(
    cif_krw: float,
    duty_krw: float,
    liquor: LiquorRule,
    *,
    quantity: int = 1,
    volume_liters: float | None = None,
) -> float:
    """주세 with the per-litre branch for beer."""
    if liquor.per_liter_krw:
        litres = volume_liters if volume_liters is not None else 0.5 * max(1, quantity)
        return litres * liquor.per_liter_krw
    return (cif_krw + duty_krw) * liquor.liquor_tax_rate
