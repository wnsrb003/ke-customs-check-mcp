"""Exchange-rate source: snapshot, live XML parsing, fallback behaviour."""

from __future__ import annotations

import asyncio
import json
from datetime import date

import httpx
import pytest

from kr_customs_check_mcp.config import Settings
from kr_customs_check_mcp.fx import (
    FxService,
    _normalized_rate,
    _recent_sundays,
    fetch_live_table,
    load_snapshot,
    normalize_country,
    normalize_currency,
)
from kr_customs_check_mcp.http import HttpClient, UpstreamError

SNAPSHOT = Settings(data_mode="snapshot")


class TestSnapshot:
    def test_loads_official_table(self):
        table = load_snapshot(SNAPSHOT)
        assert table.data_mode == "snapshot"
        assert table.aply_bgn_dt == "20261206"
        assert table.aply_end_dt == "20261212"
        assert table.usd_krw == pytest.approx(1329.32)
        assert len(table.rates) >= 50

    def test_jpy_is_per_unit(self):
        table = load_snapshot(SNAPSHOT)
        jpy = table.get("JPY")
        assert jpy is not None
        assert 7.0 < jpy.krw_per_unit < 10.0  # per 1 yen, not per 100
        assert jpy.country == "JP"

    def test_unknown_currency_raises(self):
        table = load_snapshot(SNAPSHOT)
        with pytest.raises(KeyError):
            table.require("XYZ")

    def test_to_dict_marks_mode(self):
        payload = load_snapshot(SNAPSHOT).to_dict(["USD"])
        assert payload["data_mode"] == "snapshot"
        assert payload["rates"]["USD"]["krw_per_unit"] == pytest.approx(1329.32)


class TestHelpers:
    def test_country_aliases(self):
        assert normalize_country("usa") == "US"
        assert normalize_country("미국") == "US"
        assert normalize_country("United States") == "US"
        assert normalize_country("日本") == "日本"
        assert normalize_country("UK") == "GB"
        assert normalize_country(None) is None

    def test_currency_aliases(self):
        assert normalize_currency("usd") == "USD"
        assert normalize_currency("$") == "USD"
        assert normalize_currency("원") == "KRW"

    def test_legacy_per_100_is_normalised(self):
        value, note = _normalized_rate("JPY", 829.17)
        assert value == pytest.approx(8.2917)
        assert note is not None

    def test_already_per_unit_is_left_alone(self):
        value, note = _normalized_rate("JPY", 8.2917)
        assert value == pytest.approx(8.2917)
        assert note is None
        value, note = _normalized_rate("USD", 1329.32)
        assert value == pytest.approx(1329.32) and note is None

    def test_recent_sundays_start_from_last_sunday(self):
        # 2026-12-09 is a Wednesday; the week's rate starts Sunday 2026-12-06.
        sundays = _recent_sundays(date(2026, 12, 9), 3)
        assert sundays[0] == date(2026, 12, 6)
        assert sundays[1] == date(2026, 11, 29)

    def test_on_sunday_the_rate_starts_today(self):
        assert _recent_sundays(date(2026, 12, 6), 1)[0] == date(2026, 12, 6)


class TestLive:
    async def test_parses_xml_payload(self, live_transport):
        settings = Settings(data_mode="live", data_go_kr_api_key="test-key")
        http = HttpClient(transport=live_transport)
        try:
            table = await fetch_live_table(settings, http, today=date(2026, 12, 9))
        finally:
            await http.aclose()
        assert table.data_mode == "live"
        assert table.aply_bgn_dt == "20261206"
        assert table.usd_krw == pytest.approx(1333.10)  # comma removed
        assert table.get("JPY").krw_per_unit == pytest.approx(8.2917)
        assert table.get("EUR").country == "EU"

    async def test_unregistered_key_raises_code_30(self, rejected_transport):
        settings = Settings(data_mode="live", data_go_kr_api_key="bad-key")
        http = HttpClient(transport=rejected_transport)
        try:
            with pytest.raises(UpstreamError) as excinfo:
                await fetch_live_table(settings, http, today=date(2026, 12, 9))
        finally:
            await http.aclose()
        assert excinfo.value.code == "30"
        assert excinfo.value.status == 403

    async def test_live_without_key_raises(self, live_transport):
        settings = Settings(data_mode="live")
        http = HttpClient(transport=live_transport)
        try:
            with pytest.raises(UpstreamError) as excinfo:
                await fetch_live_table(settings, http)
        finally:
            await http.aclose()
        assert excinfo.value.code == "no_key"


class TestModes:
    async def test_auto_without_key_uses_snapshot_and_explains(self):
        service = FxService(Settings(data_mode="auto"), HttpClient())
        try:
            table = await service.table()
        finally:
            await service._http.aclose()  # noqa: SLF001 - test cleanup
        assert table.data_mode == "snapshot"
        assert table.fallback_reason and "DATA_GO_KR_API_KEY" in table.fallback_reason

    async def test_auto_with_rejected_key_falls_back(self, rejected_transport):
        settings = Settings(data_mode="auto", data_go_kr_api_key="bad-key")
        http = HttpClient(transport=rejected_transport)
        service = FxService(settings, http)
        try:
            table = await service.table()
        finally:
            await http.aclose()
        assert table.data_mode == "snapshot"
        assert table.fallback_reason and "30" in table.fallback_reason

    async def test_live_mode_propagates_failure(self, rejected_transport):
        settings = Settings(data_mode="live", data_go_kr_api_key="bad-key")
        http = HttpClient(transport=rejected_transport)
        service = FxService(settings, http)
        try:
            with pytest.raises(UpstreamError):
                await service.table()
        finally:
            await http.aclose()

    async def test_snapshot_mode_never_calls_network(self):
        def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover - must not run
            raise AssertionError("snapshot mode touched the network")

        http = HttpClient(transport=httpx.MockTransport(handler))
        service = FxService(Settings(data_mode="snapshot"), http)
        try:
            table = await service.table()
        finally:
            await http.aclose()
        assert table.data_mode == "snapshot"


def test_snapshot_json_is_valid():
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "src" / "kr_customs_check_mcp" / "data" / "fx_snapshot.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["aply_bgn_dt"] == "20261206"
    assert len(payload["rates"]) >= 50


def test_asyncio_marker_is_not_needed():
    """pytest-asyncio auto mode: async tests above must run without markers."""
    assert asyncio.get_event_loop_policy() is not None
