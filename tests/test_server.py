"""Server wiring: tool registry, schemas, in-memory MCP calls, health endpoint."""

from __future__ import annotations

import httpx
import pytest
from fastmcp import Client

from kr_customs_check_mcp import server as server_module
from kr_customs_check_mcp.server import mcp

EXPECTED_TOOLS = {
    "check_de_minimis_and_duty",
    "check_import_restrictions_and_kc",
    "check_combined_taxation_risk",
    "get_customs_exchange_rate",
}


@pytest.fixture
async def client(runtime):
    async with Client(mcp) as mcp_client:
        yield mcp_client


class TestRegistry:
    async def test_lists_all_tools(self, client):
        tools = await client.list_tools()
        assert {tool.name for tool in tools} == EXPECTED_TOOLS

    async def test_descriptions_are_bilingual(self, client):
        for tool in await client.list_tools():
            assert tool.description, tool.name
            assert any("\uac00" <= char <= "\ud7a3" for char in tool.description), tool.name
            assert tool.title, tool.name

    async def test_titles_are_bilingual(self, client):
        for tool in await client.list_tools():
            assert any("\uac00" <= char <= "\ud7a3" for char in tool.title), tool.name

    async def test_tools_are_marked_read_only(self, client):
        for tool in await client.list_tools():
            assert tool.annotations is not None
            assert tool.annotations.readOnlyHint is True

    async def test_input_schemas_are_objects(self, client):
        for tool in await client.list_tools():
            assert tool.inputSchema["type"] == "object"
            assert "properties" in tool.inputSchema

    async def test_duty_schema_documents_category_and_currency(self, client):
        tool = next(tool for tool in await client.list_tools() if tool.name == "check_de_minimis_and_duty")
        properties = tool.inputSchema["properties"]
        assert "currency" in properties
        assert "goods_price" in properties
        assert "category" in properties
        assert "goods_price" in tool.inputSchema.get("required", [])

    async def test_combined_schema_takes_order_list(self, client):
        tool = next(tool for tool in await client.list_tools() if tool.name == "check_combined_taxation_risk")
        orders = tool.inputSchema["properties"]["orders"]
        assert orders["type"] == "array"
        assert "orders" in tool.inputSchema.get("required", [])


class TestInMemoryCalls:
    async def test_duty_call(self, client):
        result = await client.call_tool(
            "check_de_minimis_and_duty", {"goods_price": 120, "category": "clothing", "shipped_from": "US"}
        )
        assert result.data["verdict"] == "exempt"
        assert result.data["threshold_usd"] == 200

    async def test_restriction_call(self, client):
        result = await client.call_tool("check_import_restrictions_and_kc", {"category": "supplements"})
        assert result.data["verdict"] in {"caution", "restricted"}

    async def test_combined_call(self, client):
        result = await client.call_tool(
            "check_combined_taxation_risk",
            {
                "orders": [
                    {"label": "A", "supplier": "amazon", "purchase_date": "2026-12-05", "waybill": "1",
                     "amount": 120},
                    {"label": "B", "supplier": "amazon", "purchase_date": "2026-12-05", "waybill": "2",
                     "amount": 100},
                ]
            },
        )
        assert result.data["verdict"] == "high"

    async def test_rate_call(self, client):
        result = await client.call_tool("get_customs_exchange_rate", {"currency": "USD"})
        assert result.data["verdict"] == "ok"
        assert result.data["rates"]["USD"] > 1000

    async def test_validation_error_surfaces(self, client):
        result = await client.call_tool("check_de_minimis_and_duty", {}, raise_on_error=False)
        assert result.is_error

    async def test_negative_price_rejected(self, client):
        result = await client.call_tool(
            "check_de_minimis_and_duty", {"goods_price": -5}, raise_on_error=False
        )
        assert result.is_error


class TestHttpSurface:
    @pytest.fixture
    def app(self):
        return mcp.http_app()

    async def test_health(self, app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            response = await http.get("/health")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "healthy"
        assert body["service"] == "kr-customs-check-mcp"
        assert "sources" in body

    async def test_server_card(self, app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            response = await http.get("/.well-known/mcp/server-card.json")
        assert response.status_code == 200
        card = response.json()
        assert card["serverInfo"]["name"] == "kr-customs-check-mcp"
        assert {tool["name"] for tool in card["tools"]} == EXPECTED_TOOLS

    async def test_root(self, app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            response = await http.get("/")
        assert response.status_code == 200
        assert "mcp_endpoint" in response.json()


class TestConfigReporting:
    def test_source_status_snapshot_mode(self):
        from kr_customs_check_mcp.config import Settings

        status = Settings(data_mode="snapshot").source_status()
        assert status["customs_fx"] == "snapshot"
        assert status["duty_rules"] == "static"

    def test_source_status_auto_without_key_reports_snapshot(self):
        from kr_customs_check_mcp.config import Settings

        status = Settings(data_mode="auto").source_status()
        assert status["customs_fx"] == "snapshot"

    def test_source_status_auto_with_key_reports_live(self):
        from kr_customs_check_mcp.config import Settings

        status = Settings(data_mode="auto", data_go_kr_api_key="k").source_status()
        assert status["customs_fx"] == "live"

    def test_invalid_mode_rejected(self, monkeypatch):
        from kr_customs_check_mcp.config import load_settings

        monkeypatch.setenv("KR_CUSTOMS_DATA_MODE", "sometimes")
        with pytest.raises(ValueError):
            load_settings()

    def test_server_exposes_instructions(self):
        for name in EXPECTED_TOOLS:
            assert name in server_module.INSTRUCTIONS
