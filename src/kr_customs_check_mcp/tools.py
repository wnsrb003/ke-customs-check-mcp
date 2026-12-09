"""The four MCP tools.

Every tool answers with the same envelope so an agent can branch on
``verdict``/``risk_level`` without parsing prose:

    tool, query, verdict, risk_level, summary, summary_ko,
    next_steps, warnings, disclaimer, fx, sources, as_of  (+ tool-specific payload)

Verdict vocabulary
    check_de_minimis_and_duty        exempt | taxable | partial | unavailable
    check_import_restrictions_and_kc clear | caution | restricted | unavailable
    check_combined_taxation_risk     low | medium | high | unavailable
    get_customs_exchange_rate        ok | unavailable
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Any

from pydantic import BaseModel, Field

from . import combined
from .calc import compute_duty
from .deps import get_runtime
from .fx import COUNTRY_CURRENCY, FxRate, FxTable, normalize_country, normalize_currency
from .http import UpstreamError
from .rules import (
    DE_MINIMIS_DEFAULT_USD,
    DE_MINIMIS_US_SPECIAL_USD,
    resolve_category,
    resolve_liquor,
    restrictions_for,
)

KST = timezone(timedelta(hours=9))

DISCLAIMER = (
    "This is an estimate for planning, not a customs ruling. The final amount depends on the HS code, the "
    "exchange rate on the declaration date, the customs officer's judgement and any requirement checks. "
    "Korean rules quoted here were reviewed on 2026-12-09 (관세법 시행규칙 제45조, 특송물품 수입통관 고시, "
    "수입통관 고시 제68조, 전파법 시행령 별표6의2); verify the current text on law.go.kr or with 관세청 ☎125 "
    "before relying on it for money. / 세관의 품목분류·환율·요건확인에 따라 달라지는 추정치입니다."
)

SOURCE_FX = "공공데이터포털 관세청_관세환율정보 (15101230) / 관세청 UNI-PASS 주간환율(수입/과세)"
SOURCE_RULES = "관세법 시행규칙 제45조 · 특송물품 수입통관 고시 · 수입통관 고시 제67·68조 · 전파법 시행령 별표6의2"
SOURCE_KC = "국립전파연구원(RRA) 적합성평가 면제 안내 · 전파법 제58조의3"

Currency = Annotated[
    str,
    Field(
        description=(
            "Currency of `goods_price`, ISO code: USD, EUR, JPY, CNY, GBP, KRW, ... "
            "/ 결제 통화 ISO 코드(예: USD, EUR, JPY, CNY, GBP, KRW)"
        )
    ),
]
Country = Annotated[
    str | None,
    Field(
        description=(
            "Country/region the parcel ships FROM (US, CN, JP, EU, GB, ...). US + US origin unlocks the $200 "
            "express allowance. / 발송국(US, CN, JP, EU, GB …). 미국 발송·미국 원산이면 200달러 특례"
        )
    ),
]
Category = Annotated[
    str,
    Field(
        description=(
            "Goods category: electronics | supplements | medicine | food | clothing | cosmetics | alcohol | "
            "tobacco | books | jewelry | watch | bag | other. Korean labels (전자제품, 건기식, 의류, 화장품, "
            "주류, 서적, 기타) are accepted. / 품목 카테고리"
        )
    ),
]


# --------------------------------------------------------------------------- helpers
def _now() -> str:
    return datetime.now(KST).isoformat(timespec="seconds")


def _fx_block(table: FxTable, currencies: list[str]) -> dict[str, Any]:
    block = table.to_dict([c for c in currencies if c])
    return block


def _usd_rate(table: FxTable, override: float | None) -> float | None:
    if override is not None and override > 0:
        return float(override)
    rate = table.get("USD")
    return rate.krw_per_unit if rate else None


def _currency_rate(table: FxTable, currency: str) -> FxRate | float | None:
    if currency == "KRW":
        return 1.0
    return table.get(currency)


def _amount_usd(amount: float, currency: str, table: FxTable, usd_krw: float) -> float | None:
    if currency == "KRW":
        return amount / usd_krw
    rate = table.get(currency)
    if rate is None:
        return None
    return amount * rate.krw_per_unit / usd_krw


def _parse_date(value: str | None) -> date | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%Y.%m.%d", "%Y/%m/%d", "%Y%m%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"date must be YYYY-MM-DD, got {value!r} / 날짜는 YYYY-MM-DD 형식이어야 합니다")


def _base_envelope(
    *,
    tool: str,
    query: dict[str, Any],
    verdict: str,
    risk_level: str,
    summary: str,
    summary_ko: str,
    next_steps: list[str],
    warnings: list[str],
    fx: dict[str, Any] | None,
    sources: list[str],
    payload: dict[str, Any],
) -> dict[str, Any]:
    return {
        "tool": tool,
        "query": query,
        "verdict": verdict,
        "risk_level": risk_level,
        "summary": summary,
        "summary_ko": summary_ko,
        "next_steps": next_steps,
        "warnings": warnings,
        "disclaimer": DISCLAIMER,
        "fx": fx,
        "sources": sources,
        "as_of": _now(),
        **payload,
    }


def _next_steps_duty(exempt: bool, list_clearance: bool, category_key: str) -> list[str]:
    steps: list[str] = []
    if exempt:
        steps.append("Keep the receipt and the order page showing the goods price separately from shipping.")
        steps.append("면세여도 결제액과 물품가격이 다르다는 점을 판매자 인보이스로 확인해 두세요.")
    else:
        steps.append("Add the estimated tax to the budget before paying — it is collected by the courier at delivery.")
        steps.append("예상 세액을 결제 전에 예산에 넣으세요. 세액은 배송 시 특송사가 고지합니다.")
    if not list_clearance:
        steps.append(
            "Ask the seller/courier whether they file a formal import declaration (일반수입신고) for this item."
        )
        steps.append("목록통관이 배제되는 품목이라 일반통관 대행 가능 여부와 요건 서류를 미리 확인하세요.")
    if category_key == "alcohol":
        steps.append("주류는 주세·교육세가 면세되지 않으니 세금 포함 총액으로 국내가와 비교하세요.")
    steps.append(
        "Verify the final amount with 관세청 '해외직구물품 예상세액 조회' (customs.go.kr) or ☎125 before ordering."
    )
    return steps


# --------------------------------------------------------------------------- tool 1


async def check_de_minimis_and_duty(
    goods_price: Annotated[
        float,
        Field(
            gt=0,
            description=(
                "Goods price only — the item price inside the sending country (sales tax and inland delivery "
                "there count; international shipping to Korea does NOT). / 물품가격(국제운임 제외, 발송국 내 세금·"
                "내륙운임 포함)"
            ),
        ),
    ],
    currency: Currency = "USD",
    shipped_from: Country = "US",
    origin_country: Country = None,
    category: Category = "other",
    intl_shipping: Annotated[
        float,
        Field(ge=0, description="International shipping to Korea in `currency` / 한국까지의 국제배송비"),
    ] = 0.0,
    insurance: Annotated[float, Field(ge=0, description="Insurance in `currency` / 보험료")] = 0.0,
    domestic_shipping: Annotated[
        float,
        Field(
            ge=0,
            description="Delivery inside the sending country (to a forwarder), in `currency` / 발송국 내 배송비",
        ),
    ] = 0.0,
    domestic_tax: Annotated[
        float,
        Field(
            ge=0,
            description="Sales tax/VAT charged inside the sending country, in `currency` / 발송국 내 세금",
        ),
    ] = 0.0,
    quantity: Annotated[int, Field(ge=1, le=1000, description="Units in the order / 주문 수량")] = 1,
    liquor_type: Annotated[
        str | None,
        Field(
            description="When category=alcohol: wine | sake | whisky | brandy | soju | beer | other / 주류 종류"
        ),
    ] = None,
    volume_liters: Annotated[
        float | None,
        Field(gt=0, description="Total volume in litres (needed for beer's per-litre tax) / 총 용량(L)"),
    ] = None,
    fta: Annotated[
        str,
        Field(
            description=(
                "FTA claim: none | us | eu | gb | auto. Only honoured when the declared origin matches. "
                "/ FTA 적용 주장(none/us/eu/gb/auto). 원산지가 맞아야 인정"
            )
        ),
    ] = "none",
    duty_rate: Annotated[
        float | None,
        Field(
            ge=0,
            le=200,
            description=(
                "Override the duty rate in percent (e.g. 13 for apparel, 0 for an ITA laptop) "
                "/ 관세율(%) 직접 지정"
            ),
        ),
    ] = None,
    has_wireless: Annotated[
        bool,
        Field(
            description="True for Wi-Fi/Bluetooth/cellular devices — they leave list clearance / 무선·전파 기능 여부"
        ),
    ] = False,
    usd_krw: Annotated[
        float | None,
        Field(
            gt=0, description="Override USD/KRW (defaults to the customs weekly rate) / USD/KRW 환율 직접 지정"
        ),
    ] = None,
) -> dict[str, Any]:
    """De minimis ($150/$200) and duty/VAT/liquor-tax estimate for one direct-purchase order.

    Answers the question an agent gets before recommending an overseas purchase:
    "이거 직구하면 관부가세 얼마 나와? 목록통관 돼?" / "Will this be duty-free, and how much tax if not?"

    Returns the 목록통관 threshold that applies, whether the order is exempt, the CIF tax base, an
    itemised 관세·부가세·주세·개별소비세·교육세·농특세 estimate in KRW, the exchange rate used, and the
    list-clearance exclusions that apply (건기식·화장품 기능성·전파법 기기 등).

    Use it for: price comparison before buying, "how much will customs charge", or deciding whether to
    split an order. Pair with check_import_restrictions_and_kc for quota/KC checks and
    check_combined_taxation_risk when the user plans several orders.
    """
    runtime = get_runtime()
    try:
        table = await runtime.fx.table()
    except UpstreamError as exc:
        return _base_envelope(
            tool="check_de_minimis_and_duty",
            query={"goods_price": goods_price, "currency": currency, "category": category},
            verdict="unavailable",
            risk_level="unknown",
            summary="The customs exchange rate could not be read, so no tax estimate was produced.",
            summary_ko="관세청 과세환율을 읽지 못해 세액을 계산하지 못했습니다.",
            next_steps=[
                "Retry, or pass usd_krw explicitly with the rate you want to use.",
                "USD/KRW 환율을 직접 지정(usd_krw)하거나 잠시 후 다시 시도하세요.",
            ],
            warnings=[f"{exc.source}: {exc.message}"],
            fx=None,
            sources=[SOURCE_FX],
            payload={},
        )

    currency_code = normalize_currency(currency) or "USD"
    usd_krw_rate = _usd_rate(table, usd_krw)
    if usd_krw_rate is None:
        return _base_envelope(
            tool="check_de_minimis_and_duty",
            query={"goods_price": goods_price, "currency": currency_code},
            verdict="unavailable",
            risk_level="unknown",
            summary="No USD/KRW rate is available in this data mode.",
            summary_ko="이 데이터 모드에는 USD/KRW 환율이 없습니다.",
            next_steps=["Pass usd_krw explicitly or configure DATA_GO_KR_API_KEY.", "usd_krw를 직접 지정하세요."],
            warnings=[],
            fx=_fx_block(table, ["USD"]),
            sources=[SOURCE_FX],
            payload={},
        )

    rate = _currency_rate(table, currency_code)
    if rate is None:
        supported = ", ".join(sorted(table.rates)[:24])
        return _base_envelope(
            tool="check_de_minimis_and_duty",
            query={"goods_price": goods_price, "currency": currency_code},
            verdict="unavailable",
            risk_level="unknown",
            summary=f"No {currency_code} customs rate is available ({table.data_mode}).",
            summary_ko=f"{currency_code} 과세환율이 없습니다({table.data_mode}).",
            next_steps=[
                f"Supported currencies include: {supported}.",
                "다른 통화로 환산해 다시 호출하거나 관세청 고시환율을 확인하세요.",
            ],
            warnings=[],
            fx=_fx_block(table, [currency_code, "USD"]),
            sources=[SOURCE_FX],
            payload={},
        )

    krw_per_unit = rate if isinstance(rate, float) else rate.krw_per_unit
    cat = resolve_category(category)
    liquor = resolve_liquor(liquor_type) if cat.key == "alcohol" else None
    origin = normalize_country(origin_country) or normalize_country(shipped_from)
    shipped = normalize_country(shipped_from)

    quote = compute_duty(
        category=cat,
        currency=currency_code,
        goods_price=goods_price,
        domestic_shipping=domestic_shipping,
        domestic_tax=domestic_tax,
        intl_shipping=intl_shipping,
        insurance=insurance,
        quantity=quantity,
        volume_liters=volume_liters,
        liquor=liquor,
        shipped_from=shipped,
        origin_country=origin,
        fta_claim=fta,
        duty_rate_override=(duty_rate / 100 if duty_rate is not None else None),
        krw_per_unit=krw_per_unit,
        usd_krw=usd_krw_rate,
        has_wireless=has_wireless,
    )

    payload = quote.to_dict()
    payload["category"] = {"key": cat.key, "label_ko": cat.label_ko, "label_en": cat.label_en}
    if liquor is not None:
        payload["liquor"] = {
            "type": liquor.key,
            "label_ko": liquor.label_ko,
            "liquor_tax": (
                f"{liquor.per_liter_krw:,.1f}원/L" if liquor.per_liter_krw else f"{liquor.liquor_tax_rate * 100:.0f}%"
            ),
            "education_tax": f"주세의 {liquor.education_rate * 100:.0f}%",
        }
    if table.data_mode != "live":
        reason = f" 사유: {table.fallback_reason}." if table.fallback_reason else ""
        payload["warnings"].append(
            f"환율은 {table.data_mode} 모드입니다(적용기간 {table.aply_bgn_dt}"
            + (f"~{table.aply_end_dt}" if table.aply_end_dt else "")
            + f").{reason} 실시간 고시환율이 아닐 수 있습니다. "
            "/ The exchange rate is not live; the response says which table was used."
        )

    exempt = quote.tax_exempt
    total = quote.total_tax_krw
    summary = (
        f"{cat.label_en}: goods US${quote.goods_value_usd:,.2f} vs a US${quote.threshold_usd:,.0f} limit → "
        + ("duty-free list clearance" if exempt else f"taxable, about KRW {total:,}")
        + f" ({quote.clearance_type})."
    )
    summary_ko = (
        f"{cat.label_ko}: 물품가격 US${quote.goods_value_usd:,.2f}, 한도 US${quote.threshold_usd:,.0f} → "
        + ("면세(목록통관)" if exempt else f"과세, 예상 세액 약 {total:,}원")
        + f" ({quote.clearance_type})."
    )

    return _base_envelope(
        tool="check_de_minimis_and_duty",
        query={
            "goods_price": goods_price,
            "currency": currency_code,
            "shipped_from": shipped,
            "origin_country": origin,
            "category": cat.key,
            "quantity": quantity,
            "intl_shipping": intl_shipping,
            "insurance": insurance,
            "fta": fta,
        },
        verdict=quote.verdict,
        risk_level=quote.risk_level,
        summary=summary,
        summary_ko=summary_ko,
        next_steps=_next_steps_duty(exempt, quote.list_clearance, cat.key),
        warnings=payload.pop("warnings"),
        fx=_fx_block(table, [currency_code, "USD"]),
        sources=[SOURCE_FX, SOURCE_RULES],
        payload=payload,
    )


# --------------------------------------------------------------------------- tool 2


async def check_import_restrictions_and_kc(
    category: Category,
    item_name: Annotated[str | None, Field(description="Product name, for keyword hints / 품목명")] = None,
    quantity: Annotated[int, Field(ge=1, le=1000, description="Units / 수량")] = 1,
    has_wireless: Annotated[
        bool, Field(description="Wi-Fi/Bluetooth/cellular radio / 무선통신 기능 여부")
    ] = False,
    has_battery: Annotated[bool, Field(description="Built-in lithium battery / 배터리 내장 여부")] = False,
    is_functional_cosmetic: Annotated[
        bool,
        Field(description="Whitening/anti-wrinkle/UV-block or placenta/steroid cosmetics / 기능성·유해성분 화장품"),
    ] = False,
    contains_cites_material: Annotated[
        bool, Field(description="Leather, ivory, musk and other CITES materials / CITES 규제 재료 포함")
    ] = False,
    is_plant_or_animal: Annotated[
        bool, Field(description="Fresh produce, meat, dairy, seeds, plants / 농림축수산물(검역 대상)")
    ] = False,
    volume_liters: Annotated[
        float | None, Field(gt=0, description="Volume in litres for alcohol / 주류 용량(L)")
    ] = None,
    origin_country: Country = None,
) -> dict[str, Any]:
    """Import restrictions, quotas and KC (radio) certification for an overseas direct purchase.

    "이거 직구해도 통관돼? 전파인증 걸려? 영양제 몇 병까지 돼?" /
    "Can this be imported at all — KC certification, supplement limits, quarantine?"

    Checks the 목록통관 배제 list (특송물품 고시 별표1), 건강기능식품 6병, 의약품 6병·3개월, 주류 1병(1L),
    담배 200개비, 화장품 기능성, 검역, CITES, and 전파법 적합성평가 면제(모델당 1대, 1년 판매금지).

    verdict=restricted means the item very likely cannot clear as ordered; caution means a condition,
    quota or declaration applies; clear means no restriction was found for the inputs given.
    """
    cat = resolve_category(category)
    origin = normalize_country(origin_country)
    rules = restrictions_for(
        category=cat,
        item_name=item_name,
        quantity=quantity,
        has_wireless=has_wireless,
        has_battery=has_battery,
        is_functional_cosmetic=is_functional_cosmetic,
        contains_cites_material=contains_cites_material,
        is_plant_or_animal=is_plant_or_animal,
        volume_liters=volume_liters,
        origin_country=origin,
    )

    severities = {rule["severity"] for rule in rules}
    if "high" in severities:
        verdict, risk = "restricted", "high"
    elif "medium" in severities:
        verdict, risk = "caution", "medium"
    elif rules:
        verdict, risk = "clear", "low"
    else:
        verdict, risk = "clear", "low"

    kc_applies = cat.key == "electronics" and has_wireless
    kc = {
        "applies": kc_applies,
        "exemption_per_model": 1,
        "quantity_ok": quantity <= 1 if kc_applies else True,
        "sale_ban_months": 12,
        "requires_formal_declaration": kc_applies,
        "note_ko": (
            "개인 사용 1대 면제. 일반수입신고 대상이며, 1년간 판매 금지."
            if kc_applies
            else "전파법 대상 무선 기능이 없다고 입력되어 KC 요건을 적용하지 않았습니다."
        ),
        "note_en": (
            "One unit per model for personal use; formal import declaration; no resale for 12 months."
            if kc_applies
            else "No wireless radio declared, so KC requirements were not applied."
        ),
    }

    quotas: list[dict[str, Any]] = []
    if cat.key == "supplements":
        quotas.append(
            {
                "item": "건강기능식품",
                "max": 6,
                "unit": "병",
                "within": quantity <= 6,
                "basis": "수입통관 고시 제67조 별표11",
            }
        )
    if cat.key == "medicine":
        quotas.append(
            {"item": "의약품", "max": 6, "unit": "병(초과 시 3개월분)", "within": quantity <= 6,
             "basis": "별표11"}
        )
    if cat.key == "alcohol":
        quotas.append(
            {
                "item": "주류",
                "max": 1,
                "unit": "병(1L 이하)",
                "within": quantity <= 1 and (volume_liters is None or volume_liters <= 1.0),
                "basis": "별표11",
            }
        )
    if cat.key == "tobacco":
        quotas.append({"item": "담배", "max": 200, "unit": "개비", "within": quantity <= 200, "basis": "별표11"})

    labels = [rule["title_ko"] for rule in rules[:3]]
    summary = (
        f"{cat.label_en}: verdict {verdict}"
        + (f" — {', '.join(labels)}" if labels else " — no restriction found")
        + f" ({quantity} unit(s))."
    )
    verdict_ko = {"clear": "문제 없음", "caution": "주의", "restricted": "제한"}.get(verdict, verdict)
    summary_ko = (
        f"{cat.label_ko}: 판정 {verdict_ko}"
        + (f" — {', '.join(labels)}" if labels else " — 제한 없음")
        + f" (수량 {quantity})."
    )

    next_steps = [rule["action_ko"] for rule in rules[:4]] or [
        "입력한 조건에서는 제한을 찾지 못했습니다. 실제 품명·성분·모델을 확인하세요."
    ]
    next_steps += [rule["action_en"] for rule in rules[:2]]

    return _base_envelope(
        tool="check_import_restrictions_and_kc",
        query={
            "category": cat.key,
            "item_name": item_name,
            "quantity": quantity,
            "has_wireless": has_wireless,
            "has_battery": has_battery,
            "is_functional_cosmetic": is_functional_cosmetic,
            "origin_country": origin,
        },
        verdict=verdict,
        risk_level=risk,
        summary=summary,
        summary_ko=summary_ko,
        next_steps=next_steps,
        warnings=[],
        fx=None,
        sources=[SOURCE_RULES, SOURCE_KC],
        payload={
            "category": {"key": cat.key, "label_ko": cat.label_ko, "label_en": cat.label_en},
            "restrictions": rules,
            "restriction_count": len(rules),
            "kc": kc,
            "quotas": quotas,
            "list_clearance": cat.list_clearance and not kc_applies,
        },
    )


# --------------------------------------------------------------------------- tool 3


class OrderInput(BaseModel):
    """One overseas order, as far as the buyer knows it."""

    label: Annotated[str | None, Field(description="Name to refer to this order / 주문 이름")] = None
    supplier: Annotated[
        str | None, Field(description="Store/seller name (e.g. 'amazon', 'iherb') / 판매처 이름")
    ] = None
    purchase_date: Annotated[
        str | None, Field(description="Date paid, YYYY-MM-DD / 결제일(YYYY-MM-DD)")
    ] = None
    arrival_date: Annotated[
        str | None, Field(description="Expected/actual arrival date in Korea, YYYY-MM-DD / 입항(예정)일")
    ] = None
    waybill: Annotated[
        str | None, Field(description="B/L or AWB number if known; shared numbers are combined / 운송장 번호")
    ] = None
    amount: Annotated[
        float,
        Field(
            gt=0,
            description="Goods price excluding international shipping / 물품가격(국제운임 제외)",
        ),
    ]
    currency: Currency = "USD"
    category: Category = "other"
    shipped_from: Country = None


async def check_combined_taxation_risk(
    orders: Annotated[
        list[OrderInput],
        Field(description="Two or more orders to compare / 비교할 주문 2건 이상"),
    ],
) -> dict[str, Any]:
    """합산과세 risk across several direct-purchase orders, under the current (post-2022) rule.

    "이거 두 개 따로 시키면 세금 붙어? 언제 시켜야 안전해?" /
    "Will these two orders be combined and taxed — and when should I order instead?"

    The rule that mattered is NOT "same arrival day" any more (removed 2022-11-17). What still combines:
    one waybill split into separate clearances, and the same supplier bought on the same date and split.
    Pass arrival_date/supplier/purchase_date/waybill where known; the response grades each ground and
    recommends spacing (different purchase dates, separate waybills, no forwarder consolidation).
    """
    runtime = get_runtime()
    try:
        table = await runtime.fx.table()
    except UpstreamError as exc:
        return _base_envelope(
            tool="check_combined_taxation_risk",
            query={"orders": len(orders)},
            verdict="unavailable",
            risk_level="unknown",
            summary="The exchange rate could not be read, so the orders could not be compared.",
            summary_ko="과세환율을 읽지 못해 주문을 비교하지 못했습니다.",
            next_steps=["Retry shortly.", "잠시 후 다시 시도하세요."],
            warnings=[f"{exc.source}: {exc.message}"],
            fx=None,
            sources=[SOURCE_FX, SOURCE_RULES],
            payload={},
        )

    usd_rate = _usd_rate(table, None)
    if usd_rate is None:
        return _base_envelope(
            tool="check_combined_taxation_risk",
            query={"orders": len(orders)},
            verdict="unavailable",
            risk_level="unknown",
            summary="No USD/KRW rate is available in this data mode.",
            summary_ko="이 데이터 모드에는 USD/KRW 환율이 없습니다.",
            next_steps=[
                "Configure DATA_GO_KR_API_KEY or use snapshot mode.",
                "API 키를 설정하거나 스냅샷 모드를 쓰세요.",
            ],
            warnings=[],
            fx=_fx_block(table, ["USD"]),
            sources=[SOURCE_FX],
            payload={},
        )

    parsed_orders = [o if isinstance(o, OrderInput) else OrderInput(**o) for o in orders]
    normalized: list[dict[str, Any]] = []
    warnings: list[str] = []
    used_currencies = {"USD"}
    for index, order in enumerate(parsed_orders, start=1):
        currency = normalize_currency(order.currency) or "USD"
        used_currencies.add(currency)
        amount_usd = _amount_usd(order.amount, currency, table, usd_rate)
        if amount_usd is None:
            warnings.append(
                f"{currency} 과세환율이 없어 {order.label or index}번 주문을 비교에서 뺐습니다. "
                f"/ No {currency} rate; order {order.label or index} was left out."
            )
            continue
        cat = resolve_category(order.category)
        shipped = normalize_country(order.shipped_from)
        list_clearance = cat.list_clearance
        # Origin is unknown unless stated, so default to the conservative $150 limit.
        threshold = DE_MINIMIS_US_SPECIAL_USD if (shipped == "US" and list_clearance) else DE_MINIMIS_DEFAULT_USD
        normalized.append(
            {
                "label": order.label or f"order-{index}",
                "supplier": order.supplier,
                "purchase_date": order.purchase_date,
                "arrival_date": order.arrival_date,
                "waybill": order.waybill,
                "amount_usd": amount_usd,
                "threshold_usd": threshold,
                "category": cat.key,
                "currency": currency,
            }
        )

    if not normalized:
        return _base_envelope(
            tool="check_combined_taxation_risk",
            query={"orders": len(orders)},
            verdict="unavailable",
            risk_level="unknown",
            summary="No order could be converted to USD.",
            summary_ko="어떤 주문도 USD로 환산하지 못했습니다.",
            next_steps=["Use USD amounts or enable live rates.", "USD 금액으로 다시 호출하세요."],
            warnings=warnings,
            fx=_fx_block(table, sorted(used_currencies)),
            sources=[SOURCE_FX],
            payload={},
        )

    result = combined.analyze(normalized)
    groups = result["groups"]
    high = [g for g in groups if g["risk"] == "high"]
    if high:
        summary = (
            f"{len(high)} combination(s) would be taxed together — {high[0]['ground_en']}."
            if len(high) == 1
            else f"{len(high)} combinations would be taxed together."
        )
        summary_ko = f"합산과세 위험 {len(high)}건 — {high[0]['ground_ko']}."
    elif groups:
        summary = "No combination exceeds the limit, but the listed grounds still apply."
        summary_ko = "한도를 넘는 묶음은 없지만, 아래 합산 사유는 그대로 적용됩니다."
    else:
        summary = "No combined-taxation ground is met for these orders (a shared arrival date alone does not count)."
        summary_ko = "이 주문 구성은 합산과세 사유에 해당하지 않습니다(입항일만 같은 것은 해당 없음)."

    if table.data_mode != "live":
        warnings.append(f"환율 데이터 모드: {table.data_mode} / exchange-rate mode: {table.data_mode}")

    return _base_envelope(
        tool="check_combined_taxation_risk",
        query={"orders": [o.model_dump() for o in parsed_orders]},
        verdict=result["verdict"],
        risk_level=result["risk_level"],
        summary=summary,
        summary_ko=summary_ko,
        next_steps=[rec["action_ko"] for rec in result["recommendations"]]
        + [rec["action_en"] for rec in result["recommendations"][:2]],
        warnings=warnings,
        fx=_fx_block(table, sorted(used_currencies)),
        sources=[SOURCE_FX, SOURCE_RULES],
        payload={k: v for k, v in result.items() if k not in {"verdict", "risk_level"}},
    )


# --------------------------------------------------------------------------- tool 4


async def get_customs_exchange_rate(
    currencies: Annotated[
        list[str] | None,
        Field(
            description=(
                "ISO codes to return, e.g. ['USD','EUR','JPY','CNY','GBP']. Omit for the majors. "
                "/ 조회할 통화 코드 목록(생략하면 주요 통화)"
            )
        ),
    ] = None,
    currency: Annotated[
        str | None,
        Field(description="Single currency shortcut when you only need one / 통화 하나만 필요할 때"),
    ] = None,
) -> dict[str, Any]:
    """Customs weekly duty exchange rate (관세청 고시 과세환율) for KRW conversion.

    "관세청 환율 얼마야? 이번 주 과세환율로 계산해줘" / "What customs rate applies this week?"

    Uses the 공공데이터포털 관세청_관세환율정보 (15101230) 수입(과세) rate when a key is configured;
    otherwise answers from the bundled official weekly table and marks data_mode="snapshot" with its
    적용기간. The weekly rate is announced Friday 16:00 and applies Sunday–Saturday.
    """
    runtime = get_runtime()
    requested = [normalize_currency(c) for c in (currencies or []) if c]
    if currency:
        requested.append(normalize_currency(currency))
    requested = [c for c in requested if c]
    if not requested:
        requested = ["USD", "EUR", "JPY", "CNY", "GBP"]

    try:
        table = await runtime.fx.table()
    except UpstreamError as exc:
        return _base_envelope(
            tool="get_customs_exchange_rate",
            query={"currencies": requested},
            verdict="unavailable",
            risk_level="unknown",
            summary="The customs exchange rate could not be read.",
            summary_ko="관세청 과세환율을 읽지 못했습니다.",
            next_steps=[
                "Check DATA_GO_KR_API_KEY / switch KR_CUSTOMS_DATA_MODE to auto or snapshot.",
                "API 키 승인 상태와 데이터 모드를 확인하세요.",
            ],
            warnings=[f"{exc.source}: {exc.message}", f"code={exc.code}" if exc.code else ""],
            fx=None,
            sources=[SOURCE_FX],
            payload={},
        )

    rows: list[dict[str, Any]] = []
    missing: list[str] = []
    for code in requested:
        rate = table.get(code)
        if rate is None:
            missing.append(code)
            continue
        row = rate.to_dict()
        row["country"] = row.get("country") or COUNTRY_CURRENCY.get(code)
        rows.append(row)

    usd = table.get("USD")
    usd_krw = usd.krw_per_unit if usd else None
    rates = {row["currency"]: row["krw_per_unit"] for row in rows}

    summary = (
        f"{table.data_mode} rate, applied {table.aply_bgn_dt}"
        + (f"–{table.aply_end_dt}" if table.aply_end_dt else "")
        + (f"; USD/KRW {usd_krw:,.2f}" if usd_krw else "")
        + "."
    )
    summary_ko = (
        f"{table.data_mode} 환율, 적용기간 {table.aply_bgn_dt}"
        + (f"~{table.aply_end_dt}" if table.aply_end_dt else "")
        + (f", USD/KRW {usd_krw:,.2f}" if usd_krw else "")
        + "."
    )

    warnings: list[str] = []
    if table.fallback_reason:
        warnings.append(f"폴백 사유: {table.fallback_reason} / fallback: {table.fallback_reason}")
    if missing:
        warnings.append(
            f"다음 통화는 표에 없습니다: {', '.join(missing)} / not in the table: {', '.join(missing)}"
        )
    if table.data_mode != "live":
        warnings.append(
            "실시간 API가 아니라 내장 고시환율 표입니다. 통관 시점 환율과 다를 수 있습니다. "
            "/ Bundled official table, not the live API; the rate at clearance may differ."
        )

    next_steps = [
        "Use this rate for planning; the declared rate is the one in force on the declaration date.",
        "계획용 환율입니다. 실제 과세는 수입신고일의 고시환율로 이뤄집니다.",
    ]

    return _base_envelope(
        tool="get_customs_exchange_rate",
        query={"currencies": requested},
        verdict="ok",
        risk_level="low",
        summary=summary,
        summary_ko=summary_ko,
        next_steps=next_steps,
        warnings=[w for w in warnings if w],
        fx=_fx_block(table, requested),
        sources=[SOURCE_FX],
        payload={
            "data_mode": table.data_mode,
            "base_date": table.aply_bgn_dt,
            "applied_from": table.aply_bgn_dt,
            "applied_to": table.aply_end_dt,
            "usd_krw": round(usd_krw, 4) if usd_krw else None,
            "rates": rates,
            "rows": rows,
            "missing": missing,
        },
    )
