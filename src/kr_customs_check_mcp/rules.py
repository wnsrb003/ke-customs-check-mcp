"""Korean import rules: categories, duty rates, list-clearance exclusions, KC and quantity limits.

Everything here is a *static* rule table, versioned with the code, because the
answers must be identical on every call and testable offline. Each rule carries
its legal basis so an agent can show the user where the number comes from.

Primary sources (checked 2026-12-09):
  - 관세법 시행규칙 제45조 (자가사용 소액물품 면세, 물품가격 150달러)
  - 특송물품 수입통관 사무처리에 관한 고시 제9조 (한미 FTA 특례 200달러)
    [별표 1] 목록통관 배제대상물품
  - 수입통관 사무처리에 관한 고시 제67조·제68조 (자가사용 인정기준, 합산과세)
  - 전파법 제58조의3, 시행령 별표 6의2 제1호 자목 (개인 사용 1대 적합성평가 면제)
  - 주세법 제8조, 교육세법 제5조, 개별소비세법 (주류·개별소비세 계산)
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

# --------------------------------------------------------------------------- categories


@dataclass(frozen=True)
class Category:
    key: str
    label_en: str
    label_ko: str
    duty_rate: float  # 대표 기본관세율 (0.08 = 8%)
    list_clearance: bool  # 목록통관 가능 여부 (False = 일반수입신고)
    exclusion_ko: str | None = None
    exclusion_en: str | None = None
    vat_exempt: bool = False
    excise_rate: float = 0.0
    excise_threshold_krw: int = 0
    liquor: bool = False
    tax_supported: bool = True
    duty_rate_basis_ko: str = "품목별 기본관세율 대표값"
    duty_rate_basis_en: str = "representative MFN rate; HS code decides the exact rate"
    notes_ko: tuple[str, ...] = ()
    notes_en: tuple[str, ...] = ()


CATEGORIES: dict[str, Category] = {
    "electronics": Category(
        key="electronics",
        label_en="Electronics",
        label_ko="전자제품",
        duty_rate=0.08,
        list_clearance=True,
        vat_exempt=False,
        duty_rate_basis_ko="가전 대표 8%. ITA(정보기술협정) 품목(노트북·스마트폰·태블릿·반도체)은 0%",
        duty_rate_basis_en="8% for most appliances; ITA items (laptop, phone, tablet, chips) are 0%",
        notes_ko=("무선·전파 기능이 있으면 전파법 적합성평가 대상이라 목록통관이 배제됩니다.",),
        notes_en=("Wireless/radio devices fall under the Radio Waves Act and are excluded from list clearance.",),
    ),
    "supplements": Category(
        key="supplements",
        label_en="Health functional food (supplements)",
        label_ko="건강기능식품",
        duty_rate=0.08,
        list_clearance=False,
        exclusion_ko="건강기능식품은 목록통관 배제(특송 고시 별표1 제5호) → 일반수입신고",
        exclusion_en="Health functional food is excluded from list clearance (express notice Annex 1 §5)",
        notes_ko=("자가사용 인정은 총 6병까지이며, 넘으면 식약처 요건확인·의사 소견서가 필요합니다.",),
        notes_en=("Self-use allowance is 6 bottles; beyond that MFDS clearance/doctor's note is required.",),
    ),
    "medicine": Category(
        key="medicine",
        label_en="Medicine",
        label_ko="의약품",
        duty_rate=0.08,
        list_clearance=False,
        exclusion_ko="의약품은 목록통관 배제(별표1 제1호) → 일반수입신고",
        exclusion_en="Medicine is excluded from list clearance (Annex 1 §1)",
        notes_ko=("총 6병(초과 시 용법상 3개월분)까지 자가사용 인정, 처방전이 필요할 수 있습니다.",),
        notes_en=("6 bottles (or a 3-month dose) for self-use; a prescription may be required.",),
    ),
    "food": Category(
        key="food",
        label_en="Food / snacks",
        label_ko="식품류",
        duty_rate=0.08,
        list_clearance=False,
        exclusion_ko="식품류는 목록통관 배제(별표1 제7호) → 일반수입신고, 농림축수산물은 검역",
        exclusion_en="Food is excluded from list clearance (Annex 1 §7); plant/animal products need quarantine",
        notes_ko=("가공식품은 자가사용 인정 중량(품목별 5~10kg) 안에서만 요건이 면제됩니다.",),
        notes_en=("Processed food is requirement-exempt only within the self-use weight allowance (5–10 kg by item).",),
    ),
    "clothing": Category(
        key="clothing",
        label_en="Clothing / fashion",
        label_ko="의류",
        duty_rate=0.13,
        list_clearance=True,
        vat_exempt=False,
        duty_rate_basis_ko="의류 기본세율 대표 13%(섬유제품 10%)",
        duty_rate_basis_en="13% representative for apparel (10% for some textiles)",
    ),
    "cosmetics": Category(
        key="cosmetics",
        label_en="Cosmetics",
        label_ko="화장품",
        duty_rate=0.065,
        list_clearance=True,
        vat_exempt=False,
        exclusion_ko="기능성·태반함유·스테로이드·성분미상 화장품만 목록통관 배제(별표1 제8호)",
        exclusion_en="Only functional/placenta/steroid/unidentified cosmetics are excluded (Annex 1 §8)",
    ),
    "alcohol": Category(
        key="alcohol",
        label_en="Alcohol",
        label_ko="주류",
        duty_rate=0.15,
        list_clearance=False,
        exclusion_ko="주류는 목록통관 배제(별표1 제7호) → 일반수입신고, 자가사용 1병(1L 이하)",
        exclusion_en="Alcohol is excluded from list clearance (Annex 1 §7); self-use 1 bottle (≤1 L)",
        liquor=True,
        notes_ko=("150달러 이하 면세라도 주세·교육세는 부과됩니다. 2병부터는 관세·부가세도 과세됩니다.",),
        notes_en=(
            "Even under the $150 exemption, liquor tax and education tax are charged; "
            "from bottle 2 duty/VAT apply too.",
        ),
    ),
    "tobacco": Category(
        key="tobacco",
        label_en="Tobacco",
        label_ko="담배",
        duty_rate=0.0,
        list_clearance=False,
        exclusion_ko="담배류는 목록통관 배제(별표1 제7호)",
        exclusion_en="Tobacco is excluded from list clearance (Annex 1 §7)",
        tax_supported=False,
        notes_ko=("담배는 종량세(개별소비세·담배소비세·지방교육세)라 이 도구가 세액을 계산하지 않습니다.",),
        notes_en=("Tobacco is taxed by volume (excise, tobacco consumption tax); this tool does not estimate it.",),
    ),
    "books": Category(
        key="books",
        label_en="Books",
        label_ko="서적",
        duty_rate=0.0,
        list_clearance=True,
        vat_exempt=True,
        duty_rate_basis_ko="도서는 관세 0%, 부가가치세 면세(부가세법 제26조)",
        duty_rate_basis_en="Books are duty-free and VAT-exempt",
    ),
    "jewelry": Category(
        key="jewelry",
        label_en="Jewelry / precious metal",
        label_ko="귀금속·보석",
        duty_rate=0.08,
        list_clearance=True,
        excise_rate=0.20,
        duty_rate_basis_ko="귀금속·보석은 개별소비세 20% 추가",
        duty_rate_basis_en="20% individual consumption tax on top of duty",
    ),
    "watch": Category(
        key="watch",
        label_en="Luxury watch",
        label_ko="고급시계",
        duty_rate=0.08,
        list_clearance=True,
        excise_rate=0.20,
        duty_rate_basis_ko="고급시계는 개별소비세 20% 추가",
        duty_rate_basis_en="20% individual consumption tax on top of duty",
    ),
    "bag": Category(
        key="bag",
        label_en="Luxury bag",
        label_ko="고급가방",
        duty_rate=0.08,
        list_clearance=True,
        excise_rate=0.20,
        excise_threshold_krw=2_000_000,
        duty_rate_basis_ko="고급가방 개별소비세 과세표준 = (과세가격+관세) − 200만원",
        duty_rate_basis_en="Bag excise base = (CIF + duty) − KRW 2,000,000",
    ),
    "other": Category(
        key="other",
        label_en="Other goods",
        label_ko="기타",
        duty_rate=0.08,
        list_clearance=True,
        duty_rate_basis_ko="기타 품목 대표 WTO 협정세율 8%",
        duty_rate_basis_en="8% representative WTO bound rate",
    ),
}

CATEGORY_ALIASES: dict[str, str] = {
    "electronics": "electronics",
    "electronic": "electronics",
    "전자": "electronics",
    "전자제품": "electronics",
    "전자기기": "electronics",
    "가전": "electronics",
    "gadget": "electronics",
    "phone": "electronics",
    "laptop": "electronics",
    "supplements": "supplements",
    "supplement": "supplements",
    "health_supplement": "supplements",
    "vitamin": "supplements",
    "건기식": "supplements",
    "건강기능식품": "supplements",
    "영양제": "supplements",
    "medicine": "medicine",
    "drug": "medicine",
    "의약품": "medicine",
    "약": "medicine",
    "food": "food",
    "snack": "food",
    "식품": "food",
    "식품류": "food",
    "과자": "food",
    "clothing": "clothing",
    "apparel": "clothing",
    "fashion": "clothing",
    "의류": "clothing",
    "옷": "clothing",
    "cosmetics": "cosmetics",
    "cosmetic": "cosmetics",
    "화장품": "cosmetics",
    "skincare": "cosmetics",
    "alcohol": "alcohol",
    "liquor": "alcohol",
    "wine": "alcohol",
    "whisky": "alcohol",
    "whiskey": "alcohol",
    "beer": "alcohol",
    "술": "alcohol",
    "주류": "alcohol",
    "위스키": "alcohol",
    "와인": "alcohol",
    "tobacco": "tobacco",
    "cigarette": "tobacco",
    "담배": "tobacco",
    "books": "books",
    "book": "books",
    "서적": "books",
    "책": "books",
    "도서": "books",
    "jewelry": "jewelry",
    "jewellery": "jewelry",
    "귀금속": "jewelry",
    "보석": "jewelry",
    "주얼리": "jewelry",
    "watch": "watch",
    "시계": "watch",
    "고급시계": "watch",
    "bag": "bag",
    "handbag": "bag",
    "가방": "bag",
    "핸드백": "bag",
    "명품가방": "bag",
    "other": "other",
    "기타": "other",
    "auto": "other",
}


def resolve_category(value: str | None) -> Category:
    if value is None:
        return CATEGORIES["other"]
    key = " ".join(str(value).split()).strip().lower()
    key = CATEGORY_ALIASES.get(key, key)
    return CATEGORIES.get(key, CATEGORIES["other"])


# --------------------------------------------------------------------------- liquor


@dataclass(frozen=True)
class LiquorRule:
    key: str
    label_ko: str
    label_en: str
    duty_rate: float
    liquor_tax_rate: float  # 0 when a per-litre rate applies
    per_liter_krw: float  # 0 when an ad-valorem rate applies
    education_rate: float  # share of the liquor tax


# 관세율: 실제 적용되는 WTO 협정(국제협력)세율을 기본값으로 쓴다. 기본세율은 더 높다
# (위스키·브랜디 기본 30% vs 협정 20%; 소주·맥주 30%). 관세청 예상세액 조회의 "기본관세"는
# 기본세율을 쓰므로 위스키는 30%로 계산된다 — duty_rate 인자로 30을 주면 그 값과 일치한다.
LIQUOR_TYPES: dict[str, LiquorRule] = {
    "wine": LiquorRule("wine", "와인(과실주)", "Wine", 0.15, 0.30, 0.0, 0.10),
    "sake": LiquorRule("sake", "사케·청주", "Sake / cheongju", 0.15, 0.30, 0.0, 0.10),
    "whisky": LiquorRule("whisky", "위스키·브랜디", "Whisky / brandy", 0.20, 0.72, 0.0, 0.30),
    "soju": LiquorRule("soju", "소주·희석식 소주", "Soju", 0.30, 0.72, 0.0, 0.30),
    "beer": LiquorRule("beer", "맥주", "Beer", 0.30, 0.0, 885.7, 0.30),
    "other": LiquorRule("other", "기타 주류", "Other liquor", 0.30, 0.72, 0.0, 0.30),
}

LIQUOR_ALIASES: dict[str, str] = {
    "wine": "wine",
    "red": "wine",
    "와인": "wine",
    "sake": "sake",
    "cheongju": "sake",
    "사케": "sake",
    "청주": "sake",
    "whisky": "whisky",
    "whiskey": "whisky",
    "brandy": "whisky",
    "위스키": "whisky",
    "브랜디": "whisky",
    "soju": "soju",
    "소주": "soju",
    "beer": "beer",
    "맥주": "beer",
    "other": "other",
    "기타": "other",
}


def resolve_liquor(value: str | None, item_name: str | None = None) -> LiquorRule:
    text = " ".join(str(value or "").split()).strip().lower()
    key = LIQUOR_ALIASES.get(text)
    if key is None and item_name:
        lowered = item_name.lower()
        for alias, mapped in LIQUOR_ALIASES.items():
            if alias and alias in lowered:
                key = mapped
                break
    return LIQUOR_TYPES.get(key or "other", LIQUOR_TYPES["other"])


# --------------------------------------------------------------------------- KC / restrictions

KC_EXEMPTION_TEXT_KO = (
    "전파법 시행령 별표 6의2 제1호 자목: 개인이 사용할 목적으로 반입하는 방송통신기자재는 "
    "모델당 1대까지 적합성평가가 면제됩니다(반입일부터 1년 내 판매 금지)."
)
KC_EXEMPTION_TEXT_EN = (
    "Radio Waves Act Enforcement Decree Annex 6-2 §1(j): one device per model for personal use "
    "is exempt from conformity assessment; it may not be resold within 1 year of import."
)
LIST_CLEARANCE_KC_KO = (
    "전파법 대상 기자재는 목록통관이 배제되어 일반수입신고로 통관합니다(특송물품 고시 별표1 제11호). "
    "그래서 미국발이어도 면세 한도는 200달러가 아니라 150달러입니다."
)
LIST_CLEARANCE_KC_EN = (
    "Radio-Waves-Act devices are excluded from list clearance (express notice Annex 1 §11) and go "
    "through a formal import declaration, so the US $200 allowance does not apply — the limit stays $150."
)


def _rule(
    code: str,
    severity: str,
    title_ko: str,
    title_en: str,
    detail_ko: str,
    detail_en: str,
    basis: str,
    action_ko: str,
    action_en: str,
) -> dict[str, Any]:
    return {
        "code": code,
        "severity": severity,
        "title_ko": title_ko,
        "title_en": title_en,
        "detail_ko": detail_ko,
        "detail_en": detail_en,
        "basis": basis,
        "action_ko": action_ko,
        "action_en": action_en,
    }


def restrictions_for(
    *,
    category: Category,
    item_name: str | None,
    quantity: int,
    has_wireless: bool,
    has_battery: bool,
    is_functional_cosmetic: bool,
    contains_cites_material: bool,
    is_plant_or_animal: bool,
    volume_liters: float | None,
    origin_country: str | None,
) -> list[dict[str, Any]]:
    """Return every restriction/quota rule that applies, most severe first."""
    rules: list[dict[str, Any]] = []

    if category.key == "electronics":
        if has_wireless:
            if quantity > 1:
                rules.append(
                    _rule(
                        "kc_quantity_exceeded",
                        "high",
                        "KC(전파) 적합성평가 면제 수량 초과",
                        "KC (radio) exemption quantity exceeded",
                        f"{quantity}대를 반입하면 모델당 1대 면제를 넘습니다. 2대째부터는 적합성평가(인증)를 "
                        "받은 제품이어야 통관되며, 개인이 인증을 받는 것은 사실상 불가능합니다.",
                        f"{quantity} units exceed the one-per-model exemption. From the second unit the device "
                        "must hold its own conformity assessment, which an individual cannot practically obtain.",
                        "전파법 시행령 별표 6의2 제1호 자목",
                        "1대만 주문하거나, 국내 인증 제품을 구매하세요.",
                        "Order one unit, or buy a domestically certified model.",
                    )
                )
            else:
                rules.append(
                    _rule(
                        "kc_self_use_exemption",
                        "medium",
                        "전파법 적합성평가 면제(1대·모델당)",
                        "Radio Act conformity-assessment exemption (1 unit per model)",
                        f"{KC_EXEMPTION_TEXT_KO} {LIST_CLEARANCE_KC_KO}",
                        f"{KC_EXEMPTION_TEXT_EN} {LIST_CLEARANCE_KC_EN}",
                        "전파법 제58조의3, 시행령 별표 6-2 §1(j); 특송물품 고시 별표1 §11",
                        "통관 시 적합성평가 면제 확인서(UNI-PASS 요건신청)를 준비하고, 1년간 재판매하지 마세요.",
                        "File the exemption confirmation in UNI-PASS at clearance and do not resell for 1 year.",
                    )
                )
        elif has_battery:
            rules.append(
                _rule(
                    "battery_device_check",
                    "low",
                    "배터리 내장 제품의 전파법·항공운송 확인",
                    "Battery device: Radio Act and air-freight check",
                    "배터리가 내장된 전자제품은 전파법 적합성평가 대상일 수 있습니다. 또한 리튬배터리는 "
                    "항공 위험물 규정(보조배터리 기내 반입, 100Wh 초과 제한)이 적용됩니다.",
                    "Battery devices may still be Radio-Act assessed, and lithium batteries fall under air "
                    "dangerous-goods rules (power banks in cabin only; >100 Wh restricted).",
                    "전파법 시행령 별표 6-2; ICAO/IATA 위험물 규정",
                    "제품의 적합성평가 대상 여부와 배터리 용량(Wh)을 확인하세요.",
                    "Check whether the model needs conformity assessment and its battery Wh rating.",
                )
            )

    if not category.list_clearance and category.exclusion_ko:
        rules.append(
            _rule(
                f"list_clearance_excluded_{category.key}",
                "medium",
                f"{category.label_ko}: 목록통관 배제",
                f"{category.label_en}: excluded from list clearance",
                f"{category.exclusion_ko}. 목록통관이 아니면 특송업체가 일반수입신고를 대행하며, "
                "미국발이라도 면세 한도는 150달러입니다.",
                f"{category.exclusion_en}. Without list clearance the courier files a formal import "
                "declaration, and the US $200 allowance does not apply (limit $150).",
                "특송물품 수입통관 사무처리에 관한 고시 별표1",
                "구매 전에 일반통관 대행 가능 여부와 요건확인 서류를 판매자·특송사에 확인하세요.",
                "Before ordering, confirm formal-clearance handling and required documents with the seller/courier.",
            )
        )

    if category.key == "supplements":
        if quantity > 6:
            rules.append(
                _rule(
                    "supplement_six_bottles_exceeded",
                    "high",
                    "건강기능식품 6병 초과",
                    "Health supplement: over 6 bottles",
                    f"{quantity}병은 자가사용 인정기준(총 6병)을 넘습니다. 식약처 요건확인 대상이 되어 "
                    "국내 의사 소견서 등이 필요하고, 없으면 통관이 보류·반송될 수 있습니다.",
                    f"{quantity} bottles exceed the 6-bottle self-use allowance, which triggers MFDS "
                    "requirement checks and usually a domestic doctor's note; otherwise clearance is held or returned.",
                    "관세법 시행규칙 제45조·수입통관 고시 제67조 별표11",
                    "6병 이하로 나눠 주문하거나(같은 날 같은 판매자 분할은 합산됩니다) 의사 소견서를 준비하세요.",
                    "Order 6 or fewer (splitting the same seller/date is combined), or prepare a doctor's note.",
                )
            )
        else:
            rules.append(
                _rule(
                    "supplement_six_bottles",
                    "medium",
                    "건강기능식품 자가사용 6병 이내",
                    "Health supplement: within the 6-bottle allowance",
                    f"{quantity}병은 자가사용 인정범위(총 6병) 안입니다. 다만 목록통관은 배제되어 "
                    "일반수입신고로 통관하고, 멜라토닌 등 반입차단 성분이 있으면 6병 이하여도 통관이 막힙니다.",
                    f"{quantity} bottles are within the self-use allowance, but the parcel still needs a formal "
                    "declaration, and blocked ingredients (e.g. melatonin) stop clearance even at 6 bottles or fewer.",
                    "수입통관 고시 제67조 별표11; 수입식품안전관리 특별법 제25조의3",
                    "식품안전나라 '해외직구 위해식품 차단목록'에서 성분을 확인하세요.",
                    "Check the ingredient against the MFDS overseas-purchase block list.",
                )
            )

    if category.key == "medicine":
        rules.append(
            _rule(
                "medicine_self_use",
                "high" if quantity > 6 else "medium",
                "의약품 자가사용 기준(6병·3개월)",
                "Medicine: 6-bottle / 3-month self-use limit",
                "의약품은 목록통관이 배제되고, 총 6병(6병을 넘으면 용법상 3개월 복용량)까지 자가사용으로 "
                "인정됩니다. 초과 시 처방전·요건확인이 필요합니다.",
                "Medicine needs a formal declaration; 6 bottles (or a 3-month dose beyond that) counts as "
                "self-use, and exceeding it requires a prescription and requirement check.",
                "관세법 시행규칙 제45조 별표11; 약사법",
                "처방전 또는 의사 소견서를 준비하고 소량만 주문하세요.",
                "Prepare a prescription/doctor's note and order small quantities.",
            )
        )

    if category.key == "food":
        rules.append(
            _rule(
                "food_quarantine",
                "medium" if not is_plant_or_animal else "high",
                "식품류 통관·검역",
                "Food: import declaration and quarantine",
                "식품류는 목록통관이 배제되어 일반수입신고 대상입니다. 육류·유제품·과일·채소 등 "
                "농림축수산물은 검역 대상이며, 일부 국가산은 원산지·검역증명이 없으면 반입이 금지됩니다.",
                "Food is excluded from list clearance. Meat, dairy, fruit and vegetables are quarantine "
                "items, and some origins are barred without certificates.",
                "특송물품 고시 별표1 §4·§7; 식물방역법·가축전염병예방법",
                "가공식품 위주로 소량 구매하고, 육류·과일은 구매하지 마세요.",
                "Stick to small amounts of processed food; avoid meat and fresh produce.",
            )
        )

    if category.key == "alcohol":
        over = quantity > 1 or (volume_liters is not None and volume_liters > 1.0)
        rules.append(
            _rule(
                "alcohol_self_use_one_bottle",
                "high" if over else "medium",
                "주류 자가사용 1병(1L 이하)",
                "Alcohol: 1 bottle (≤1 L) self-use",
                ("수량·용량이 자가사용 기준(1병, 1L 이하)을 넘습니다. 관세·부가세까지 과세되고, "
                 "판매 목적 의심 시 통관이 보류될 수 있습니다."
                 if over
                 else "1병·1L 이하라면 150달러 이하일 때 관세·부가세가 면세되지만, 주세·교육세는 부과됩니다."),
                ("The quantity/volume exceeds the 1-bottle (≤1 L) allowance: duty and VAT apply, and "
                 "clearance may be held as suspected resale."
                 if over
                 else "At one bottle ≤1 L under $150, duty and VAT are waived but "
                      "liquor tax and education tax are not."),
                "관세법 시행규칙 제45조 별표11; 주세법 제8조",
                "1병만 주문하고, 세액은 주세·교육세를 포함해 계산하세요.",
                "Order a single bottle and include liquor/education tax in the budget.",
            )
        )

    if category.key == "tobacco":
        rules.append(
            _rule(
                "tobacco_limit",
                "high",
                "담배 반입 한도(200개비)",
                "Tobacco: 200-cigarette limit",
                "담배는 목록통관이 배제되고 자가사용 200개비까지만 인정됩니다. 개별소비세·담배소비세 등 "
                "종량세가 붙어 세부담이 큽니다.",
                "Tobacco is excluded from list clearance, 200 cigarettes max for self-use, and volume-based "
                "excise/consumption taxes make it expensive.",
                "관세법 시행규칙 제45조 별표11; 지방세법 제29조",
                "직구를 권하지 않습니다. 필요하면 200개비 이하로만 주문하세요.",
                "Not recommended; if needed, stay at or below 200 cigarettes.",
            )
        )

    if category.key == "cosmetics" and is_functional_cosmetic:
        rules.append(
            _rule(
                "functional_cosmetic_excluded",
                "medium",
                "기능성 화장품: 목록통관 배제",
                "Functional cosmetics: excluded from list clearance",
                "기능성 화장품(미백·주름개선·자외선차단 등)과 태반함유·스테로이드·성분미상 화장품은 "
                "목록통관이 배제되어 일반수입신고 대상입니다.",
                "Functional cosmetics (whitening, anti-wrinkle, UV-block) and placenta/steroid/unidentified "
                "products are excluded from list clearance.",
                "특송물품 고시 별표1 §8",
                "일반 화장품으로 구매하거나 일반통관 대행을 확인하세요.",
                "Buy non-functional cosmetics or arrange formal clearance.",
            )
        )

    if contains_cites_material:
        rules.append(
            _rule(
                "cites_material",
                "high",
                "CITES 규제 재료(야생동물 관련 제품)",
                "CITES material (wildlife-related product)",
                "가죽·상아·사향 등 야생동물 관련 제품은 CITES 규제 대상이며, 150달러 이하여도 반입이 "
                "제한될 수 있습니다.",
                "Leather, ivory, musk and similar wildlife products are CITES-regulated and may be barred "
                "even below $150.",
                "특송물품 고시 별표1 §3; 야생생물 보호 및 관리에 관한 법률",
                "재료를 확인하고, 규제 재료면 구매를 피하세요.",
                "Check the material and avoid regulated items.",
            )
        )

    if quantity >= 10 and category.key in {"electronics", "clothing", "cosmetics"}:
        rules.append(
            _rule(
                "resale_intent_flag",
                "low",
                "판매 목적 의심 가능성",
                "Possible resale-intent flag",
                f"동일 품목 {quantity}개는 자가사용으로 보기 어려워 세관이 판매 목적으로 판단할 수 있습니다. "
                "그 경우 소액 면세가 적용되지 않습니다.",
                f"{quantity} identical units may look like resale, in which case the de minimis exemption is denied.",
                "관세법 시행규칙 제45조(자가사용 물품)",
                "필요 수량만 주문하고, 선물·여분 사유를 소명할 수 있게 준비하세요.",
                "Order only what you need and be ready to justify gifts/spares.",
            )
        )

    severity_order = {"high": 0, "medium": 1, "low": 2}
    rules.sort(key=lambda r: severity_order.get(r["severity"], 3))
    return rules


# --------------------------------------------------------------------------- thresholds

DE_MINIMIS_DEFAULT_USD = 150.0
DE_MINIMIS_US_SPECIAL_USD = 200.0

THRESHOLD_BASIS_KO = (
    "관세법 시행규칙 제45조: 물품가격 미화 150달러 이하 자가사용 물품은 면세. "
    "한미 FTA 특례(특송물품 고시 제9조)에 해당하는 미국산 특송물품은 200달러."
)
THRESHOLD_BASIS_EN = (
    "Art. 45 of the Enforcement Rule of the Customs Act: goods valued at or below USD 150 for personal "
    "use are exempt; US-origin express goods under the KORUS FTA special rule are allowed USD 200."
)
