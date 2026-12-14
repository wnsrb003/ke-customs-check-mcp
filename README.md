# 🛃 kr-customs-check-mcp — Korean customs answers for AI agents

[![Glama score](https://glama.ai/mcp/servers/wnsrb003/ke-customs-check-mcp/badges/score.svg)](https://glama.ai/mcp/servers/wnsrb003/ke-customs-check-mcp)
[![MCPize](https://img.shields.io/badge/MCPize-hosted%20%C2%B7%20free%20tier-6e56cf)](https://mcpize.com/mcp/kr-customs-check-mcp)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776ab)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**Run it hosted with no install:** <https://mcpize.com/mcp/kr-customs-check-mcp> (MCPize handles auth and billing) — or use the public endpoint below, which needs no account.

Public Streamable-HTTP endpoint (no key needed to try, free Render instance — first call after 15 min idle takes ~1 min to wake):

```bash
claude mcp add --transport http --scope user kr-customs-check https://kr-customs-check-mcp.onrender.com/mcp
```

Claude Desktop / Cursor (stdio, local):

```json
{
  "mcpServers": {
    "kr-customs-check": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/kr-customs-check-mcp", "python", "-m", "kr_customs_check_mcp.server"],
      "env": {"KCCMCP_TRANSPORT": "stdio", "DATA_GO_KR_API_KEY": "…"}
    }
  }
}
```

- Browse the tools and the quality score on [Glama](https://glama.ai/mcp/servers/wnsrb003/ke-customs-check-mcp), or test the tools online with [MCP Inspector](https://glama.ai/mcp/inspector).
- Full local setup: [§3 Quickstart](#3-quickstart) · configuration: [§4 Environment](#4-environment).

An MCP server that answers the question every shopping agent gets before an overseas purchase:

> "이거 직구하면 관부가세 얼마 나와? 통관 돼?"
> "Will this clear Korean customs — and how much will it cost me?"

It returns the 목록통관 (list-clearance) verdict, an itemised duty/VAT/liquor-tax estimate in KRW,
the import restrictions that actually bite (KC radio certification, supplement bottle caps), and the
combined-taxation risk when several orders are involved — using the customs service's own weekly
duty exchange rate.

| Tool | What it answers | Basis |
|---|---|---|
| `check_de_minimis_and_duty` | $150 / $200 목록통관 판정, 과세가격(CIF), 관세·부가세·주세·개별소비세 estimate | 관세법 시행규칙 제45조 · 특송물품 고시 제9조 |
| `check_import_restrictions_and_kc` | 목록통관 배제 품목, KC(전파법) 1대 면제, 건기식 6병, 주류 1병, 검역, CITES | 특송물품 고시 별표1 · 전파법 시행령 별표6의2 |
| `check_combined_taxation_risk` | 합산과세 위험 (운송장·같은 판매자 같은 날) + 주문 간격 조언 | 수입통관 고시 제68조 (2022-11-17 개정) |
| `get_customs_exchange_rate` | 관세청 주간 고시 과세환율 (수입 기준) | data.go.kr 15101230 / UNI-PASS 주간환율 |

Initial cost is **0원**: the API is free with auto-approval, the server fits MCPize's free tier, and
x402 settlements go straight to your Base wallet in USDC.

---

## 1. What comes back

Every tool returns the same envelope, so an agent can branch on `verdict` and `risk_level` without
parsing prose:

```json
{
  "tool": "check_de_minimis_and_duty",
  "query": {"goods_price": 180, "currency": "USD", "shipped_from": "US", "category": "clothing"},
  "verdict": "exempt",
  "risk_level": "low",
  "threshold_usd": 200,
  "goods_value_usd": 180.0,
  "goods_value_krw": 239278,
  "cif_krw": 239278,
  "clearance_type": "목록통관",
  "list_clearance": true,
  "tax_exempt": true,
  "duty_rate_percent": 13.0,
  "taxes": {"duty": 0, "individual_consumption_tax": 0, "liquor_tax": 0,
            "education_tax": 0, "rural_special_tax": 0, "vat": 0, "total": 0},
  "total_tax_krw": 0,
  "landed_cost_krw": 239278,
  "fx": {"data_mode": "snapshot", "aply_bgn_dt": "20261206", "aply_end_dt": "20261212",
         "rates": {"USD": {"currency": "USD", "krw_per_unit": 1329.32, "country": "US"}}},
  "warnings": ["면세는 '물품가격' 기준입니다. ..."],
  "summary": "Clothing / fashion: goods US$180.00 vs a US$200 limit → duty-free list clearance (목록통관).",
  "summary_ko": "의류: 물품가격 US$180.00, 한도 US$200 → 면세(목록통관).",
  "next_steps": ["..."],
  "disclaimer": "This is an estimate for planning, not a customs ruling. …",
  "sources": ["...", "..."],
  "as_of": "2026-12-09T14:05:11+09:00"
}
```

`verdict` values

| tool | verdict | meaning |
|---|---|---|
| `check_de_minimis_and_duty` | `exempt` | inside the 목록통관 limit — no duty, no VAT |
| | `taxable` | above the limit (or a liquor/quantity rule removes the exemption) — taxes estimated |
| | `partial` | rate rules exist but the amount is not estimated (tobacco is volume-taxed) |
| | `unavailable` | no exchange rate / currency — nothing was computed |
| `check_import_restrictions_and_kc` | `clear` / `caution` / `restricted` | no rule / a condition or quota / likely cannot clear as ordered |
| `check_combined_taxation_risk` | `low` / `medium` / `high` | no combining ground / close to the limit / combined and taxable |
| `get_customs_exchange_rate` | `ok` / `unavailable` | rate table returned / not reachable |

---

## 2. The rules this server encodes (and the ones it refuses to repeat)

**Two different numbers, often confused**

| Figure | What's inside | What it decides |
|---|---|---|
| 물품가격 | goods price + taxes/inland freight **inside** the sending country | the $150/$200 exemption |
| 과세가격 (CIF) | 물품가격 + international freight + insurance | the tax base once taxable |

So a $145 item with $20 international shipping is **exempt** (145 ≤ 150) — but if the goods price
is $160, the whole CIF (freight included) is taxed, with no deduction.

**$200 is narrower than people think.** It is the 한미 FTA express special (특송물품 고시 제9조):
it needs a **US-origin** parcel shipped from the US *and* an item that may use 목록통관. A US
forwarder shipping a Chinese-made item gets $150; so does a radio device that is excluded from
list clearance.

**목록통관 배제 (특송물품 고시 별표1)** — these go through a formal import declaration, so the $200
allowance does not apply and the courier needs documents:

1. 의약품 2. 한약재 3. 야생동물 관련 제품 4. 농림축수산물 등 검역대상 5. **건강기능식품**
6. 지식재산권 위반 의심 7. **식품류·주류·담배류** 8. 기능성·태반·스테로이드·성분미상 **화장품**
9. 목록 정정 10. 부정확 기재 11. **전파법 대상 방송통신기자재** 12. 그 밖의 제한 물품

**KC (전파법)** — a personal-use radio device is exempt from 적합성평가 **one per model** and may
not be resold within a year (전파법 시행령 별표6의2 제1호 자목). Because such devices are excluded
from list clearance, they always need a formal declaration, and the $150 limit applies even from the US.

**Quotas** — 건강기능식품 6병, 의약품 6병(초과 시 3개월분), 주류 1병·1L 이하, 담배 200개비.

**합산과세** — the commonly repeated "same arrival day = combined" rule was **deleted on
2022-11-17**. What still combines: one B/L·AWB split into separate clearances, and the same overseas
supplier bought on the same date and split. `check_combined_taxation_risk` says so explicitly instead
of scaring users about arrival dates.

**Liquor** — even under the $150 exemption, 주세 and 교육세 are charged (관세·부가세 only are waived),
and from bottle 2 everything is taxed.

**Calibration** — the tax chain in `calc.py` reproduces the customs service's own calculator
(customs.go.kr 해외직구물품 예상세액 조회) exactly on two read-off cases: apparel at 300,000원 →
관세 39,000 / 부가세 33,900 / 합계 72,900, and whisky at 300,000원 with the 30% 기본세율 →
관세 90,000 / 주세 280,800 / 교육세 84,240 / 부가세 75,504 / 합계 530,544. See `tests/test_calc.py`.

---

## 3. Quickstart

```bash
cd kr-customs-check-mcp
uv sync                    # dev environment
cp .env.example .env       # optional: add DATA_GO_KR_API_KEY
KR_CUSTOMS_DATA_MODE=snapshot uv run python -m kr_customs_check_mcp.server   # http://localhost:8080/mcp
uv run pytest -q           # 122 tests
uv run ruff check src tests
```

`kr-customs-check-mcp` needs no key to answer: without one it uses a bundled snapshot of the
official weekly rate table and marks `data_mode: "snapshot"` in every response.

## 4. Environment

| Variable | Default | Meaning |
|---|---|---|
| `DATA_GO_KR_API_KEY` | — | 공공데이터포털 인증키. Unlocks live 관세청_관세환율정보 (15101230). |
| `KR_CUSTOMS_DATA_MODE` | `auto` | `auto` (live if key, else snapshot) · `live` · `snapshot` · `fixture` |
| `KR_CUSTOMS_HTTP_TIMEOUT` | `20` | seconds |
| `KR_CUSTOMS_FX_CACHE_TTL` | `21600` | seconds the rate table is cached |
| `KR_CUSTOMS_FX_LOOKBACK_WEEKS` | `6` | how many weekly rates to walk back if the latest is empty |
| `KR_CUSTOMS_USD_KRW` | `1329.32` | last-resort USD/KRW if the table has no USD row |
| `KCCMCP_TRANSPORT` | `http` | `http` (Streamable HTTP at `/mcp`) or `stdio` |
| `PORT` | `8080` | HTTP port |

MCPize secrets: `DATA_GO_KR_API_KEY` (optional). See `mcpize.yaml`.

## 5. Data modes and honesty

- **live** — the data.go.kr weekly import (과세) rate. `aply_bgn_dt` is the Sunday the rate started.
- **snapshot** — the bundled official UNI-PASS weekly table (2026-12-06~12-12 in this build) with
  `fallback_reason` explaining why live was not used (no key / code 30 등록되지 않은 서비스키).
- **fixture** — deterministic fixtures for tests; no network.

A rate table that is not live is never presented as live: `fx.data_mode` and a warning say which
table was used. Refresh the snapshot with `uv run python scripts/snapshot_fx.py` once the key is
approved.

## 6. Limitations (please keep them in the answer to the user)

- The **HS code** decides the duty rate. The categories here carry *representative* rates; pass
  `duty_rate` (percent) when you know the tariff line (e.g. 13 for apparel, 0 for an ITA laptop).
- The final amount uses the rate in force on the **declaration date**, not the order date.
- Requirement checks (식약처, 검역, KC) depend on the product's ingredients and model — the tool
  flags the rule, it cannot verify a specific product against it.
- Nine categories exist because direct purchases concentrate there; unusual goods fall back to
  `other` (8% representative) and should be checked against UNI-PASS or a 관세사.

## 7. Publishing (MCPize)

```bash
npx @mcpize/cli analyze . --dry-run   # confidence check before pushing
npx @mcpize/cli deploy
```

`mcpize.yaml` uses the HTTP start command and an inline `readme` in `pyproject.toml` (no
`README.md` file reference), which is what previously broke the MCPize Docker build. No
`.github/workflows/ci.yml` is shipped: the GitHub App token in this workspace cannot push workflow
files.

## 8. Legal basis

| Rule | Source |
|---|---|
| $150 자가사용 면세 / 물품가격 정의 | 관세법 시행규칙 제45조 제2항 제1호 |
| $200 한미 FTA 특송 특례 | 특송물품 수입통관 사무처리에 관한 고시 제9조 |
| 목록통관 배제 품목 | 같은 고시 별표1 |
| 자가사용 인정기준(건기식 6병 등) | 수입통관 사무처리에 관한 고시 제67조 별표11 |
| 합산과세 | 같은 고시 제68조 (2022-11-17 개정) |
| KC 적합성평가 면제 1대 | 전파법 제58조의3, 시행령 별표6의2 제1호 자목 |
| 관세·부가세·주세·교육세·개소세 계산 | 관세청 해외직구물품 예상세액 조회 안내, 주세법 제8조, 교육세법 제5조 |

Rules were reviewed on **2026-12-09**. This is an estimate, not a customs ruling.

## 9. License

MIT.
