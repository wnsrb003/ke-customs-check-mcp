"""MCP server entry point.

Transport: Streamable HTTP at ``/mcp`` (MCPize default), health at ``/health``.
Set ``KCCMCP_TRANSPORT=stdio`` to run over stdio for a local MCP client.
"""

from __future__ import annotations

import logging
import os
import signal
from typing import Any

from fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse

from . import __version__
from .config import get_settings
from .tools import (
    check_combined_taxation_risk,
    check_de_minimis_and_duty,
    check_import_restrictions_and_kc,
    get_customs_exchange_rate,
)

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    level=os.getenv("LOG_LEVEL", "INFO"),
)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("kr_customs_check_mcp")

INSTRUCTIONS = r"""
Korean customs & import rules for AI agents — answer before recommending an overseas purchase.

Use these tools whenever a user asks about 해외직구 / 직구 / 관부가세 / 통관 / 관세 / 목록통관 /
전파인증 / KC인증 / 건기식 몇 병 / 합산과세, or in English "how much duty will I pay",
"will this clear customs", "is it duty-free".

- check_de_minimis_and_duty       $150/$200 목록통관 판정 + CIF 관세·부가세·주세 estimate in KRW
- check_import_restrictions_and_kc 목록통관 배제 품목, KC(전파법) 1대 면제, 건기식 6병, 검역, CITES
- check_combined_taxation_risk    여러 주문의 합산과세 위험(운송장·같은 판매자 같은 날 기준)
- get_customs_exchange_rate       관세청 주간 고시 과세환율 (수입 기준)

Every answer carries verdict/risk_level, the exchange rate used and its data_mode ("live" or
"snapshot"), the legal basis of each number, and a disclaimer. Treat the amounts as an estimate:
the HS code and the declaration-date rate decide the final bill. Never tell a user an item is
"guaranteed duty-free" — say the estimate and what would change it.
""".strip()


class _LazySettings:
    """Settings are read on first use so the module imports without env vars."""

    @staticmethod
    def source_status() -> dict[str, str]:
        try:
            return get_settings().source_status()
        except Exception as exc:  # pragma: no cover - config guard
            return {"config_error": str(exc)}


mcp = FastMCP("kr-customs-check-mcp", version=__version__, instructions=INSTRUCTIONS)

_READ_ONLY = {
    "readOnlyHint": True,
    "openWorldHint": True,
    "idempotentHint": True,
    "destructiveHint": False,
}

TOOL_METADATA: dict[str, dict[str, Any]] = {
    "check_de_minimis_and_duty": {
        "title": "De minimis & duty estimate (관부가세·목록통관 계산)",
        "tags": {"customs", "duty", "korea", "shopping", "de-minimis"},
    },
    "check_import_restrictions_and_kc": {
        "title": "Import restrictions & KC certification (통관 제한·전파인증)",
        "tags": {"import", "restrictions", "kc", "korea", "supplements"},
    },
    "check_combined_taxation_risk": {
        "title": "Combined taxation risk (합산과세 위험)",
        "tags": {"customs", "combined-taxation", "korea", "shopping"},
    },
    "get_customs_exchange_rate": {
        "title": "Customs weekly duty rate (관세청 고시환율)",
        "tags": {"customs", "exchange-rate", "korea", "data.go.kr"},
    },
}


def _register(fn, name: str) -> None:
    metadata = TOOL_METADATA[name]
    mcp.tool(
        name=name,
        title=metadata["title"],
        description=fn.__doc__.strip() if fn.__doc__ else None,
        tags=metadata["tags"],
        annotations=_READ_ONLY,
    )(fn)


_register(check_de_minimis_and_duty, "check_de_minimis_and_duty")
_register(check_import_restrictions_and_kc, "check_import_restrictions_and_kc")
_register(check_combined_taxation_risk, "check_combined_taxation_risk")
_register(get_customs_exchange_rate, "get_customs_exchange_rate")


@mcp.custom_route("/health", methods=["GET"])
async def health_check(request: Request) -> JSONResponse:
    return JSONResponse(
        {
            "status": "healthy",
            "service": "kr-customs-check-mcp",
            "version": __version__,
            "sources": _LazySettings.source_status(),
        }
    )


@mcp.custom_route("/", methods=["GET"])
async def root(request: Request) -> JSONResponse:
    return JSONResponse(
        {
            "service": "kr-customs-check-mcp",
            "mcp_endpoint": "/mcp",
            "tools": list(TOOL_METADATA),
            "docs": "https://github.com/wnsrb003/kr-customs-check-mcp",
        }
    )


@mcp.custom_route("/.well-known/mcp/server-card.json", methods=["GET"])
async def server_card(request: Request) -> JSONResponse:
    """Static Smithery/MCP registry card (tools are also discoverable via initialize)."""
    tools = []
    for name, metadata in TOOL_METADATA.items():
        schema: dict[str, Any] = {"type": "object"}
        try:
            tool = await mcp.local_provider.get_tool(name)  # type: ignore[attr-defined]
            schema = getattr(tool, "parameters", None) or schema
        except Exception:  # pragma: no cover - registry introspection is best effort
            pass
        tools.append({"name": name, "title": metadata["title"], "inputSchema": schema})
    return JSONResponse(
        {
            "serverInfo": {"name": "kr-customs-check-mcp", "version": __version__},
            "authentication": {"required": False, "schemes": []},
            "tools": tools,
            "resources": [],
            "prompts": [],
        }
    )


def main() -> None:
    transport = os.getenv("KCCMCP_TRANSPORT", "http").strip().lower()
    log.info(
        "starting kr-customs-check-mcp %s (transport=%s) sources=%s",
        __version__,
        transport,
        _LazySettings.source_status(),
    )

    def handle_sigterm(*_: object) -> None:
        raise SystemExit(0)

    with_signal = True
    try:
        signal.signal(signal.SIGTERM, handle_sigterm)
    except ValueError:  # not in the main thread
        with_signal = False
    log.debug("sigterm handler installed: %s", with_signal)

    if transport == "stdio":
        mcp.run(transport="stdio", show_banner=False)
    else:
        mcp.run(
            transport="http",
            host="0.0.0.0",
            port=int(os.getenv("PORT", "8080")),
            show_banner=False,
        )


if __name__ == "__main__":
    main()
