"""Customs duty exchange rates (관세청 고시 과세환율).

Source: 공공데이터포털 ``관세청_관세환율정보`` (15101230), operation
``GET https://apis.data.go.kr/1220000/retrieveTrifFxrtInfo/getRetrieveTrifFxrtInfo``
with ``serviceKey``, ``aplyBgnDt`` (the Sunday the weekly rate starts) and
``weekFxrtTpcd=2`` (수입/과세). The weekly rate is announced Friday 16:00 and
applies Sunday–Saturday.

Because the API needs an approval on the caller's data.go.kr account, this
module ships a *snapshot* of the official weekly table (관세청 UNI-PASS 주간환율,
수입/과세) so the server always answers. Every response says which one it used:

    data_mode="live"      fresh from the API
    data_mode="snapshot"  bundled official table (with its 적용기간)
    data_mode="fixture"   deterministic test fixture

Rates are KRW per **1 unit** of the currency. The legacy 관세청 format quoted
JPY per 100 yen; that form is normalised to per-1-unit here.
"""

from __future__ import annotations

import json
import logging
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from .cache import TTLCache
from .config import FX_ENDPOINT, FX_IMPORT_CODE, Settings
from .http import HttpClient, UpstreamError

log = logging.getLogger(__name__)

KST = None  # keep timezone handling in records/tools; dates here are plain calendar dates.

# currency -> ISO country (or region) code used by the port/quarantine rules
CURRENCY_COUNTRY: dict[str, str] = {
    "USD": "US",
    "EUR": "EU",
    "JPY": "JP",
    "CNY": "CN",
    "GBP": "GB",
    "HKD": "HK",
    "TWD": "TW",
    "AUD": "AU",
    "CAD": "CA",
    "NZD": "NZ",
    "SGD": "SG",
    "THB": "TH",
    "VND": "VN",
    "MYR": "MY",
    "IDR": "ID",
    "PHP": "PH",
    "INR": "IN",
    "AED": "AE",
    "SAR": "SA",
    "QAR": "QA",
    "KWD": "KW",
    "BHD": "BH",
    "OMR": "OM",
    "JOD": "JO",
    "ILS": "IL",
    "CHF": "CH",
    "SEK": "SE",
    "DKK": "DK",
    "NOK": "NO",
    "PLN": "PL",
    "CZK": "CZ",
    "HUF": "HU",
    "RON": "RO",
    "BRL": "BR",
    "MXN": "MX",
    "CLP": "CL",
    "COP": "CO",
    "ARS": "AR",
    "TRY": "TR",
    "RUB": "RU",
    "ZAR": "ZA",
    "EGP": "EG",
    "KES": "KE",
    "PKR": "PK",
    "BDT": "BD",
    "NPR": "NP",
    "LKR": "LK",
    "MMK": "MM",
    "KHR": "KH",
    "MNT": "MN",
    "KZT": "KZ",
    "UZS": "UZ",
    "FJD": "FJ",
    "ETB": "ET",
    "LYD": "LY",
    "KRW": "KR",
}

# Country/region aliases an MCP client may send for "shipped_from" / "origin".
COUNTRY_ALIASES: dict[str, str] = {
    "US": "US",
    "USA": "US",
    "UNITED STATES": "US",
    "AMERICA": "US",
    "미국": "US",
    "CN": "CN",
    "CHINA": "CN",
    "중국": "CN",
    "PRC": "CN",
    "JP": "JP",
    "JAPAN": "JP",
    "일본": "JP",
    "EU": "EU",
    "EUROPE": "EU",
    "유럽": "EU",
    "유럽연합": "EU",
    "GB": "GB",
    "UK": "GB",
    "UNITED KINGDOM": "GB",
    "ENGLAND": "GB",
    "영국": "GB",
    "KR": "KR",
    "KOREA": "KR",
    "한국": "KR",
    "대한민국": "KR",
    "HK": "HK",
    "HONG KONG": "HK",
    "홍콩": "HK",
    "TW": "TW",
    "TAIWAN": "TW",
    "대만": "TW",
    "AU": "AU",
    "AUSTRALIA": "AU",
    "호주": "AU",
    "CA": "CA",
    "CANADA": "CA",
    "캐나다": "CA",
    "NZ": "NZ",
    "NEW ZEALAND": "NZ",
    "뉴질랜드": "NZ",
    "SG": "SG",
    "SINGAPORE": "SG",
    "싱가포르": "SG",
    "TH": "TH",
    "THAILAND": "TH",
    "태국": "TH",
    "VN": "VN",
    "VIETNAM": "VN",
    "베트남": "VN",
    "MY": "MY",
    "MALAYSIA": "MY",
    "말레이시아": "MY",
    "ID": "ID",
    "INDONESIA": "ID",
    "인도네시아": "ID",
    "PH": "PH",
    "PHILIPPINES": "PH",
    "필리핀": "PH",
    "IN": "IN",
    "INDIA": "IN",
    "인도": "IN",
    "CH": "CH",
    "SWITZERLAND": "CH",
    "스위스": "CH",
    "SE": "SE",
    "SWEDEN": "SE",
    "스웨덴": "SE",
    "DK": "DK",
    "DENMARK": "DK",
    "덴마크": "DK",
    "NO": "NO",
    "NORWAY": "NO",
    "노르웨이": "NO",
    "PL": "PL",
    "POLAND": "PL",
    "폴란드": "PL",
    "BR": "BR",
    "BRAZIL": "BR",
    "브라질": "BR",
    "MX": "MX",
    "MEXICO": "MX",
    "멕시코": "MX",
    "TR": "TR",
    "TURKEY": "TR",
    "튀르키예": "TR",
    "AE": "AE",
    "UAE": "AE",
    "아랍에미리트": "AE",
    "SA": "SA",
    "SAUDI ARABIA": "SA",
    "사우디아라비아": "SA",
    "KRW": "KR",
}

COUNTRY_CURRENCY: dict[str, str] = {}
for _cur, _ctry in CURRENCY_COUNTRY.items():
    COUNTRY_CURRENCY.setdefault(_ctry, _cur)


def normalize_country(value: str | None) -> str | None:
    """Map a country name/handle to a 2-letter code ('usa' -> 'US', '미국' -> 'US')."""
    if value is None:
        return None
    key = " ".join(str(value).split()).strip().upper()
    if not key:
        return None
    return COUNTRY_ALIASES.get(key, key if len(key) == 2 else key)


def normalize_currency(value: str | None) -> str | None:
    if value is None:
        return None
    code = str(value).strip().upper()
    if not code:
        return None
    aliases = {"US$": "USD", "$": "USD", "WON": "KRW", "원": "KRW", "엔": "JPY", "위안": "CNY", "유로": "EUR"}
    code = aliases.get(code, code)
    return code


@dataclass
class FxRate:
    currency: str
    krw_per_unit: float
    aply_bgn_dt: str
    source: str
    data_mode: str
    country: str | None = None
    note: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "currency": self.currency,
            "country": self.country,
            "krw_per_unit": round(self.krw_per_unit, 4),
            "aply_bgn_dt": self.aply_bgn_dt,
            "data_mode": self.data_mode,
            "note": self.note,
        }


@dataclass
class FxTable:
    """A full weekly rate table in one of the three data modes."""

    rates: dict[str, FxRate]
    aply_bgn_dt: str
    aply_end_dt: str | None
    source: str
    data_mode: str
    fetched_at: str
    fallback_reason: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def get(self, currency: str) -> FxRate | None:
        return self.rates.get(currency.upper())

    def require(self, currency: str) -> FxRate:
        rate = self.get(currency)
        if rate is None:
            raise KeyError(
                f"no {currency.upper()} rate in the {self.data_mode} table for {self.aply_bgn_dt}; "
                "pass krw_rate / usd_krw explicitly or enable live mode"
            )
        return rate

    @property
    def usd_krw(self) -> float | None:
        rate = self.get("USD")
        return rate.krw_per_unit if rate else None

    def to_dict(self, currencies: list[str] | None = None) -> dict[str, Any]:
        if currencies:
            wanted = [c.upper() for c in currencies]
            rates = {c: self.rates[c].to_dict() for c in wanted if c in self.rates}
        else:
            rates = {c: r.to_dict() for c, r in self.rates.items()}
        return {
            "data_mode": self.data_mode,
            "source": self.source,
            "aply_bgn_dt": self.aply_bgn_dt,
            "aply_end_dt": self.aply_end_dt,
            "fetched_at": self.fetched_at,
            "fallback_reason": self.fallback_reason,
            "rates": rates,
        }


# --------------------------------------------------------------------------- snapshot
def load_snapshot(settings: Settings) -> FxTable:
    """Read the bundled official weekly table (관세청 UNI-PASS 주간환율, 수입/과세)."""
    path = settings.snapshot_path
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:  # pragma: no cover - packaging guard
        raise UpstreamError("customs_fx", f"bundled snapshot missing at {path}") from exc
    except json.JSONDecodeError as exc:  # pragma: no cover - packaging guard
        raise UpstreamError("customs_fx", f"bundled snapshot is not valid JSON: {exc}") from exc

    aply_bgn = str(payload.get("aply_bgn_dt") or "")
    rates: dict[str, FxRate] = {}
    for curr, value in (payload.get("rates") or {}).items():
        if isinstance(value, dict):
            krw = float(value.get("krw_per_unit") or 0.0)
            note = value.get("note")
        else:
            krw = float(value)
            note = None
        if krw <= 0:
            continue
        rates[curr.upper()] = FxRate(
            currency=curr.upper(),
            krw_per_unit=krw,
            aply_bgn_dt=aply_bgn,
            source="관세청 UNI-PASS 주간환율(수입/과세) — bundled snapshot",
            data_mode="snapshot",
            country=CURRENCY_COUNTRY.get(curr.upper()),
            note=note,
        )
    if "USD" not in rates:
        rates["USD"] = FxRate(
            currency="USD",
            krw_per_unit=settings.usd_krw_fallback,
            aply_bgn_dt=aply_bgn,
            source="configured fallback (KR_CUSTOMS_USD_KRW)",
            data_mode="snapshot",
            country="US",
            note="snapshot had no USD row; using KR_CUSTOMS_USD_KRW",
        )
    return FxTable(
        rates=rates,
        aply_bgn_dt=aply_bgn,
        aply_end_dt=payload.get("aply_end_dt"),
        source="관세청 UNI-PASS 주간환율(수입/과세) — bundled snapshot",
        data_mode="snapshot",
        fetched_at=str(payload.get("fetched_at") or ""),
    )


# --------------------------------------------------------------------------- live
def _recent_sundays(today: date, weeks: int) -> list[date]:
    """Weekly rates start on Sunday; walk back from the most recent Sunday."""
    # weekday(): Monday=0 ... Sunday=6
    days_since_sunday = (today.weekday() + 1) % 7
    latest = today - timedelta(days=days_since_sunday)
    return [latest - timedelta(days=7 * i) for i in range(weeks)]


def _parse_results(xml_text: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Split a data.go.kr XML answer into (header-ish fields, item rows)."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise UpstreamError("customs_fx", f"response was not valid XML: {exc}") from exc

    tags = {el.tag.split("}")[-1]: (el.text or "").strip() for el in root.iter()}
    result_code = tags.get("resultCode") or tags.get("returnReasonCode")
    result_msg = tags.get("resultMsg") or tags.get("returnAuthMsg") or ""
    header = {
        "result_code": result_code,
        "result_msg": result_msg,
        "error_code": tags.get("returnReasonCode"),
        "error_msg": tags.get("returnAuthMsg"),
    }

    items: list[dict[str, Any]] = []
    for el in root.iter():
        if el.tag.split("}")[-1] != "item":
            continue
        items.append({child.tag.split("}")[-1]: (child.text or "").strip() for child in el})
    return header, items


def _error_from_body(body: str) -> tuple[str | None, str]:
    """Pull (returnReasonCode, message) out of a provider XML error body."""
    try:
        header, _ = _parse_results(body)
    except UpstreamError:
        return None, body
    code = header.get("error_code") or header.get("result_code")
    message = header.get("error_msg") or header.get("result_msg") or body
    return (str(code) if code else None), message


def _normalized_rate(currency: str, raw: float) -> tuple[float, str | None]:
    """Normalise legacy quoted-per-100 currencies to KRW per 1 unit."""
    if currency in {"JPY", "IDR", "VND", "KHR", "MMK", "MNT", "UZS"} and raw > 50:
        return raw / 100.0, f"quoted per 100 {currency} upstream; normalised to per 1 unit"
    return raw, None


async def fetch_live_table(
    settings: Settings,
    http: HttpClient,
    *,
    today: date | None = None,
) -> FxTable:
    """Query the weekly import (과세) rate, walking back a few weeks if needed."""
    if not settings.data_go_kr_api_key:
        raise UpstreamError("customs_fx", "DATA_GO_KR_API_KEY is not configured", code="no_key")

    today = today or date.today()
    error: UpstreamError | None = None
    tried: list[str] = []
    for candidate in _recent_sundays(today, settings.fx_lookback_weeks):
        aply = candidate.strftime("%Y%m%d")
        tried.append(aply)
        params = {
            "serviceKey": settings.data_go_kr_api_key,
            "aplyBgnDt": aply,
            "weekFxrtTpcd": FX_IMPORT_CODE,
            "numOfRows": "200",
            "pageNo": "1",
        }
        try:
            xml_text = await http.get_text("customs_fx", FX_ENDPOINT, params)
        except UpstreamError as exc:
            # data.go.kr answers 403 with an XML body that names the reason (code 30 = unregistered key).
            code, message = _error_from_body(exc.message)
            if code:
                raise UpstreamError("customs_fx", message, code=code, status=exc.status) from exc
            raise
        header, items = _parse_results(xml_text)

        code = header.get("result_code") or header.get("error_code")
        if code and code not in {"00", "0"}:
            message = header.get("result_msg") or header.get("error_msg") or f"result code {code}"
            error = UpstreamError("customs_fx", message, code=str(code))
            if str(code) in {"30", "20"}:  # unregistered / missing key: no point retrying dates
                raise error
            continue
        if not items:
            continue

        rates: dict[str, FxRate] = {}
        aply_bgn_dt = aply
        for row in items:
            currency = (row.get("currSgn") or "").strip().upper()
            raw_value = row.get("fxrt")
            if not currency or not raw_value:
                continue
            try:
                raw = float(raw_value.replace(",", ""))
            except ValueError:
                continue
            if raw <= 0:
                continue
            value, note = _normalized_rate(currency, raw)
            aply_bgn_dt = (row.get("aplyBgnDt") or aply).strip() or aply
            rates[currency] = FxRate(
                currency=currency,
                krw_per_unit=value,
                aply_bgn_dt=aply_bgn_dt,
                source="공공데이터포털 관세청_관세환율정보 (15101230), 수입(과세)환율",
                data_mode="live",
                country=(row.get("cntySgn") or CURRENCY_COUNTRY.get(currency) or "").strip() or None,
                note=note,
            )
        if not rates:
            continue

        try:
            start = datetime.strptime(aply_bgn_dt, "%Y%m%d").date()
            end = (start + timedelta(days=6)).strftime("%Y%m%d")
        except ValueError:  # pragma: no cover - provider format guard
            end = None
        return FxTable(
            rates=rates,
            aply_bgn_dt=aply_bgn_dt,
            aply_end_dt=end,
            source="공공데이터포털 관세청_관세환율정보 (15101230), 수입(과세)환율",
            data_mode="live",
            fetched_at=datetime.now().isoformat(timespec="seconds"),
            extra={"tried_dates": tried},
        )

    if error is not None:
        raise error
    raise UpstreamError("customs_fx", f"no weekly rate rows for any of {', '.join(tried)}")


# --------------------------------------------------------------------------- resolver
class FxService:
    """Resolves a rate table once and caches it for the process."""

    def __init__(self, settings: Settings, http: HttpClient) -> None:
        self._settings = settings
        self._http = http
        self._cache = TTLCache()
        self._last: FxTable | None = None

    async def table(self, *, force_live: bool = False) -> FxTable:
        settings = self._settings
        if settings.data_mode == "fixture":
            return load_snapshot(settings)

        cache_key = f"fx:{settings.data_mode}:{force_live}"
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        if settings.data_mode == "snapshot":
            table = load_snapshot(settings)
        elif settings.data_mode == "live":
            try:
                table = await fetch_live_table(settings, self._http)
            except UpstreamError as exc:
                log.warning("live customs rate unavailable: %s", exc)
                raise
        else:  # auto
            if settings.fx_live_possible:
                try:
                    table = await fetch_live_table(settings, self._http)
                except UpstreamError as exc:
                    log.warning("live customs rate failed, falling back to snapshot: %s", exc)
                    table = load_snapshot(settings)
                    table.fallback_reason = f"live rate unavailable ({exc.code or 'error'}): {exc.message}"
            else:
                table = load_snapshot(settings)
                table.fallback_reason = "DATA_GO_KR_API_KEY not configured"

        self._cache.set(cache_key, table, settings.fx_cache_ttl_seconds)
        self._last = table
        return table

    @property
    def last(self) -> FxTable | None:
        return self._last
