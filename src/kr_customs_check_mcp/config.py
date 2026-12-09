"""Runtime configuration.

Secrets and tunables come from environment variables so the same image runs
locally, on MCPize, or anywhere else:

    DATA_GO_KR_API_KEY          공공데이터포털 인증키 (관세청_관세환율정보, 15101230)

    KR_CUSTOMS_DATA_MODE        auto | live | snapshot | fixture   (default: auto)
    KR_CUSTOMS_HTTP_TIMEOUT     seconds, default 20
    KR_CUSTOMS_FX_CACHE_TTL     seconds, default 21600 (6h)
    KR_CUSTOMS_FX_LOOKBACK_WEEKS how many weekly rates to walk back, default 6
    KR_CUSTOMS_USD_KRW          fallback USD/KRW used if no rate is available, default 1329.32
    KR_CUSTOMS_FIXTURE_DIR      fixture directory for fixture mode

Modes
-----
auto      live when a key exists; otherwise the bundled weekly-rate snapshot,
          with ``data_mode="snapshot"`` visible in every response.
live      only the data.go.kr API; a missing key or an unregistered key makes
          the exchange-rate source "unavailable" (calculators then answer from
          the snapshot only if ``allow_snapshot_fallback`` is on — see below).
snapshot  never touch the network; use the bundled 관세청 weekly rate and say so.
fixture   no network at all; deterministic fixtures shipped in the package
          (used by the test-suite).

``auto`` never silently mixes: if the live call fails the response carries
``data_mode="snapshot"`` and ``fallback_reason``, so an agent can tell the user
the rate is last week's rather than this week's.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

VALID_MODES = ("auto", "live", "snapshot", "fixture")
DEFAULT_FIXTURE_DIR = Path(__file__).parent / "data" / "fixtures"
DEFAULT_SNAPSHOT_PATH = Path(__file__).parent / "data" / "fx_snapshot.json"
FX_ENDPOINT = "https://apis.data.go.kr/1220000/retrieveTrifFxrtInfo/getRetrieveTrifFxrtInfo"
# 1 = 수출, 2 = 수입(과세). Duty is always computed with the 수입 rate.
FX_IMPORT_CODE = "2"


def _env_int(name: str, default: int, minimum: int = 1) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:  # pragma: no cover - config guard
        raise ValueError(f"{name} must be an integer, got {raw!r}") from exc
    return max(minimum, value)


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError as exc:  # pragma: no cover - config guard
        raise ValueError(f"{name} must be a number, got {raw!r}") from exc


@dataclass(frozen=True)
class Settings:
    """Resolved configuration for one server process."""

    data_go_kr_api_key: str | None = None
    data_mode: str = "auto"
    http_timeout: float = 20.0
    fx_cache_ttl_seconds: int = 6 * 60 * 60
    fx_lookback_weeks: int = 6
    usd_krw_fallback: float = 1329.32
    fixture_dir: Path = field(default=DEFAULT_FIXTURE_DIR)
    snapshot_path: Path = field(default=DEFAULT_SNAPSHOT_PATH)

    # ---- derived -----------------------------------------------------------
    @property
    def fx_live_possible(self) -> bool:
        """True when a data.go.kr key is configured."""
        return bool(self.data_go_kr_api_key)

    @property
    def allow_snapshot_fallback(self) -> bool:
        """auto/snapshot fall back to the bundled table; live does not."""
        return self.data_mode in {"auto", "snapshot", "fixture"}

    def source_status(self) -> dict[str, str]:
        """Human/machine readable availability of every upstream."""
        if self.data_mode == "fixture":
            return {"customs_fx": "fixture", "duty_rules": "static", "kc_rules": "static"}
        if self.data_mode == "snapshot":
            return {"customs_fx": "snapshot", "duty_rules": "static", "kc_rules": "static"}
        if self.data_mode == "live":
            return {
                "customs_fx": "live" if self.fx_live_possible else "unavailable",
                "duty_rules": "static",
                "kc_rules": "static",
            }
        return {
            "customs_fx": "live" if self.fx_live_possible else "snapshot",
            "duty_rules": "static",
            "kc_rules": "static",
        }


def load_settings() -> Settings:
    """Read settings from the environment (no caching)."""
    mode = os.getenv("KR_CUSTOMS_DATA_MODE", "auto").strip().lower() or "auto"
    if mode not in VALID_MODES:
        raise ValueError(f"KR_CUSTOMS_DATA_MODE must be one of {', '.join(VALID_MODES)}; got {mode!r}")

    def clean(name: str) -> str | None:
        raw = os.getenv(name, "").strip()
        return raw or None

    return Settings(
        data_go_kr_api_key=clean("DATA_GO_KR_API_KEY"),
        data_mode=mode,
        http_timeout=_env_float("KR_CUSTOMS_HTTP_TIMEOUT", 20.0),
        fx_cache_ttl_seconds=_env_int("KR_CUSTOMS_FX_CACHE_TTL", 6 * 60 * 60, minimum=0),
        fx_lookback_weeks=_env_int("KR_CUSTOMS_FX_LOOKBACK_WEEKS", 6, minimum=1),
        usd_krw_fallback=_env_float("KR_CUSTOMS_USD_KRW", 1329.32),
        fixture_dir=Path(os.getenv("KR_CUSTOMS_FIXTURE_DIR", str(DEFAULT_FIXTURE_DIR))),
        snapshot_path=Path(os.getenv("KR_CUSTOMS_SNAPSHOT_PATH", str(DEFAULT_SNAPSHOT_PATH))),
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Process-wide settings used by the tools."""
    return load_settings()
