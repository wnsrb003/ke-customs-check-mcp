"""Shared pytest fixtures.

Tests run in ``snapshot`` mode by default: deterministic, offline, and it
exercises exactly what a deployment without an approved API key does.
"""

from __future__ import annotations

import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from kr_customs_check_mcp.config import Settings  # noqa: E402
from kr_customs_check_mcp.deps import Runtime, build_runtime, set_runtime  # noqa: E402

FX_XML = """<?xml version="1.0" encoding="UTF-8"?>
<response>
  <header>
    <resultCode>00</resultCode>
    <resultMsg>NORMAL SERVICE.</resultMsg>
  </header>
  <body>
    <items>
      <item>
        <cntySgn>US</cntySgn>
        <mtryUtNm>US Dollar</mtryUtNm>
        <fxrt>1,333.10</fxrt>
        <currSgn>USD</currSgn>
        <aplyBgnDt>20261206</aplyBgnDt>
        <imexTp>2</imexTp>
      </item>
      <item>
        <cntySgn>JP</cntySgn>
        <mtryUtNm>Yen</mtryUtNm>
        <fxrt>829.17</fxrt>
        <currSgn>JPY</currSgn>
        <aplyBgnDt>20261206</aplyBgnDt>
        <imexTp>2</imexTp>
      </item>
      <item>
        <cntySgn>EU</cntySgn>
        <mtryUtNm>Euro</mtryUtNm>
        <fxrt>1,448.20</fxrt>
        <currSgn>EUR</currSgn>
        <aplyBgnDt>20261206</aplyBgnDt>
        <imexTp>2</imexTp>
      </item>
    </items>
    <numOfRows>3</numOfRows>
    <pageNo>1</pageNo>
    <totalCount>3</totalCount>
  </body>
</response>
"""

KEY_ERROR_XML = """<?xml version="1.0" encoding="UTF-8"?>
<OpenAPI_ServiceResponse>
  <cmmMsgHeader>
    <errMsg>SERVICE_KEY_IS_NOT_REGISTERED_ERROR</errMsg>
    <returnAuthMsg>등록되지 않은 서비스키</returnAuthMsg>
    <returnReasonCode>30</returnReasonCode>
  </cmmMsgHeader>
</OpenAPI_ServiceResponse>
"""


def snapshot_settings(**overrides) -> Settings:
    defaults = {"data_mode": "snapshot"}
    defaults.update(overrides)
    return Settings(**defaults)


@pytest.fixture
def snapshot_runtime():
    rt: Runtime = build_runtime(snapshot_settings())
    set_runtime(rt)
    try:
        yield rt
    finally:
        set_runtime(None)


@pytest.fixture
async def runtime():
    """Wired runtime used by the in-memory MCP client tests."""
    rt: Runtime = build_runtime(snapshot_settings())
    set_runtime(rt)
    try:
        yield rt
    finally:
        set_runtime(None)
        await rt.aclose()


@pytest.fixture
def live_transport() -> httpx.MockTransport:
    """data.go.kr answering with a normal weekly-rate payload."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=FX_XML, headers={"content-type": "text/xml; charset=utf-8"})

    return httpx.MockTransport(handler)


@pytest.fixture
def rejected_transport() -> httpx.MockTransport:
    """A key that is not registered for this dataset (error code 30, HTTP 403)."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, text=KEY_ERROR_XML, headers={"content-type": "text/xml; charset=utf-8"})

    return httpx.MockTransport(handler)
