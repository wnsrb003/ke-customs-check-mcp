"""합산과세 (combined taxation) risk for several direct-purchase orders.

Current rule (수입통관 사무처리에 관한 고시 제68조, in force since 2022-11-17 when
the "same arrival date" clause was deleted):

  1. goods arriving under ONE B/L or AWB, split into separate clearances to stay
     inside the exemption → combined and taxed
  3. goods bought from the SAME overseas supplier on the SAME date, split into
     separate shipments to stay inside the exemption → combined and taxed

  What is NOT a rule any more: two orders that merely arrive on the same day
  from different suppliers / different purchase dates. The 2022 press release
  and the amended notice removed that, so this module says so explicitly
  instead of repeating the outdated advice found on most blogs.

The threshold test only bites when each order was kept under the limit
("면세범위 내로 분할") and their sum goes over it — which is exactly the
behaviour a buyer needs to be warned about before pressing "buy" twice.
"""

from __future__ import annotations

from typing import Any

from .rules import DE_MINIMIS_DEFAULT_USD

CURRENT_RULE_KO = (
    "2022-11-17부터 '입항일이 같다'는 이유만으로는 합산과세하지 않습니다(관세청 보도자료·수입통관 고시 제68조 개정). "
    "남은 기준은 ① 하나의 운송장(B/L·AWB)으로 들어온 물품을 면세범위 내로 쪼개 통관하는 경우, "
    "② 같은 해외공급자에게 같은 날짜에 사서 나눠 들여오는 경우입니다."
)
CURRENT_RULE_EN = (
    "Since 2022-11-17 a shared arrival date alone no longer triggers combined taxation. The remaining grounds "
    "are (1) one B/L or AWB split into separate clearances and (2) the same supplier bought on the same date "
    "and split across shipments."
)


def _norm(value: Any) -> str:
    return " ".join(str(value or "").split()).strip().lower()


def _risk_word(total_usd: float, threshold: float) -> str:
    if threshold <= 0:
        return "unknown"
    if total_usd > threshold:
        return "high"
    if total_usd >= threshold * 0.9:
        return "medium"
    return "low"


def analyze(orders: list[dict[str, Any]]) -> dict[str, Any]:
    """Group orders by the two live grounds and grade the risk."""
    by_waybill: dict[str, list[dict[str, Any]]] = {}
    by_supplier_day: dict[tuple[str, str], list[dict[str, Any]]] = {}
    by_arrival: dict[str, list[dict[str, Any]]] = {}

    for order in orders:
        waybill = _norm(order.get("waybill"))
        if waybill:
            by_waybill.setdefault(waybill, []).append(order)
        supplier = _norm(order.get("supplier"))
        purchase_date = _norm(order.get("purchase_date"))
        if supplier and purchase_date:
            by_supplier_day.setdefault((supplier, purchase_date), []).append(order)
        arrival = _norm(order.get("arrival_date"))
        if arrival:
            by_arrival.setdefault(arrival, []).append(order)

    groups: list[dict[str, Any]] = []

    for waybill, members in by_waybill.items():
        if len(members) < 2:
            continue
        total = sum(m.get("amount_usd") or 0.0 for m in members)
        threshold = max((m.get("threshold_usd") or DE_MINIMIS_DEFAULT_USD) for m in members)
        groups.append(
            {
                "ground": "same_waybill",
                "ground_ko": "하나의 운송장(B/L·AWB)으로 반입된 물품의 분할 통관",
                "ground_en": "One B/L or AWB split into separate clearances",
                "basis": "수입통관 사무처리에 관한 고시 제68조 제1호",
                "key": waybill,
                "orders": [m.get("label") or m.get("supplier") or "order" for m in members],
                "count": len(members),
                "total_usd": round(total, 2),
                "threshold_usd": threshold,
                "risk": _risk_word(total, threshold),
            }
        )

    for (supplier, purchase_date), members in by_supplier_day.items():
        if len(members) < 2:
            continue
        total = sum(m.get("amount_usd") or 0.0 for m in members)
        threshold = max((m.get("threshold_usd") or DE_MINIMIS_DEFAULT_USD) for m in members)
        groups.append(
            {
                "ground": "same_supplier_same_day",
                "ground_ko": "같은 해외공급자에게 같은 날짜에 구매해 나눠 반입",
                "ground_en": "Same supplier, same purchase date, split across shipments",
                "basis": "수입통관 사무처리에 관한 고시 제68조 제3호",
                "key": f"{supplier} / {purchase_date}",
                "orders": [m.get("label") or "order" for m in members],
                "count": len(members),
                "total_usd": round(total, 2),
                "threshold_usd": threshold,
                "risk": _risk_word(total, threshold),
            }
        )

    informational = []
    for arrival, members in by_arrival.items():
        if len(members) < 2:
            continue
        informational.append(
            {
                "arrival_date": arrival,
                "orders": [m.get("label") or "order" for m in members],
                "total_usd": round(sum(m.get("amount_usd") or 0.0 for m in members), 2),
                "applies": False,
                "note_ko": "입항일만 같은 경우는 2022-11-17 이후 합산과세 대상이 아닙니다(공급자·구매일이 다르면).",
                "note_en": "Same arrival date alone is not combined since 2022-11-17 (different supplier/date).",
            }
        )

    scores = [g["risk"] for g in groups]
    if "high" in scores:
        verdict = "high"
    elif "medium" in scores:
        verdict = "medium"
    elif groups:
        verdict = "low"
    else:
        verdict = "low"

    recommendations = _recommendations(groups, orders)
    return {
        "verdict": verdict,
        "risk_level": verdict,
        "current_rule_ko": CURRENT_RULE_KO,
        "current_rule_en": CURRENT_RULE_EN,
        "groups": groups,
        "informational": informational,
        "order_count": len(orders),
        "orders": [
            {
                "label": o.get("label"),
                "supplier": o.get("supplier"),
                "purchase_date": o.get("purchase_date"),
                "arrival_date": o.get("arrival_date"),
                "waybill": o.get("waybill"),
                "amount_usd": round(o.get("amount_usd") or 0.0, 2),
                "threshold_usd": o.get("threshold_usd"),
                "under_limit": (o.get("amount_usd") or 0.0) <= (o.get("threshold_usd") or DE_MINIMIS_DEFAULT_USD),
            }
            for o in orders
        ],
        "recommendations": recommendations,
    }


def _recommendations(groups: list[dict[str, Any]], orders: list[dict[str, Any]]) -> list[dict[str, str]]:
    recs: list[dict[str, str]] = []
    grounds = {g["ground"] for g in groups}
    if "same_waybill" in grounds:
        recs.append(
            {
                "action_ko": "운송장을 나누세요 (배대지 합배송 금지)",
                "action_en": "Keep one waybill per parcel — do not consolidate at a forwarder",
                "why_ko": "한 운송장으로 묶이면 구매일·판매자가 달라도 합산됩니다.",
                "why_en": "A single waybill is combined regardless of purchase date or seller.",
            }
        )
    if "same_supplier_same_day" in grounds:
        recs.append(
            {
                "action_ko": "같은 판매자라면 구매일을 하루 이상 띄우세요",
                "action_en": "For the same seller, leave at least one day between purchases",
                "why_ko": "같은 해외공급자·같은 날짜 구매는 나눠 반입해도 합산됩니다.",
                "why_en": "Same supplier and same order date are combined even when shipped separately.",
            }
        )
    if not recs:
        recs.append(
            {
                "action_ko": "지금 구성은 합산과세 사유에 해당하지 않습니다",
                "action_en": "This combination does not meet a combined-taxation ground",
                "why_ko": "입항일이 겹쳐도 공급자·구매일이 다르고 운송장이 따로면 각각 판정됩니다.",
                "why_en": "Different suppliers/purchase dates with separate waybills are assessed individually.",
            }
        )
    if any((o.get("amount_usd") or 0) > (o.get("threshold_usd") or DE_MINIMIS_DEFAULT_USD) for o in orders):
        recs.append(
            {
                "action_ko": "한도를 넘은 주문은 그 자체로 과세입니다",
                "action_en": "An order already above the limit is taxable on its own",
                "why_ko": "합산과세와 별개로, 물품가격이 150/200달러를 넘으면 전액 과세됩니다.",
                "why_en": "Independently of combining, an order above $150/$200 is taxed in full.",
            }
        )
    if any((o.get("amount_usd") or 0) <= (o.get("threshold_usd") or DE_MINIMIS_DEFAULT_USD) for o in orders):
        recs.append(
            {
                "action_ko": "총액을 150달러 이하로 유지하려면 주문을 날짜별로 나누세요",
                "action_en": "To stay under $150 overall, spread the orders across dates",
                "why_ko": "합산 대상 묶음에서 합계가 한도를 넘으면 면세가 전부 사라집니다.",
                "why_en": "When a combined bundle exceeds the limit, the exemption is lost for all of it.",
            }
        )
    # de-duplicate by action
    seen: set[str] = set()
    unique: list[dict[str, str]] = []
    for rec in recs:
        if rec["action_ko"] in seen:
            continue
        seen.add(rec["action_ko"])
        unique.append(rec)
    return unique


def thresholds_for(orders: list[dict[str, Any]]) -> list[float]:
    """Expose the per-order thresholds (kept for tests/tools symmetry)."""
    out = []
    for order in orders:
        out.append(order.get("threshold_usd") or DE_MINIMIS_DEFAULT_USD)
    return out


