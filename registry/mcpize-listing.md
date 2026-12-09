# MCPize listing copy — kr-customs-check-mcp

## Name
`kr-customs-check-mcp` — Korean Customs & Duty Checker

## Tagline (≤ 80 chars)
Korean customs in one call: $150/$200, duty, KC, combined tax.

## Short description (marketplace card, ~160 chars)
Tell an agent whether a Korean overseas purchase is duty-free, what 관부가세 it will cost in KRW, and
whether KC certification or supplement quotas block it — using the customs weekly rate.

## Long description (EN)
Every shopping agent eventually answers "will this clear Korean customs, and what will it cost?".
Korean rules make that answer non-obvious: a $200 limit applies only to US-origin express parcels;
a $20 shipping fee is excluded from the limit but taxed once you cross it; radio devices lose both
list clearance and the $200; supplements stop at 6 bottles; whisky pays liquor tax even when it is
"duty-free".

kr-customs-check-mcp answers it with the customs service's own numbers:

- **check_de_minimis_and_duty** — $150/$200 목록통관 verdict, 과세가격(CIF), and an itemised
  관세·부가세·주세·개별소비세·교육세·농특세 estimate in KRW, with the exchange rate used
- **check_import_restrictions_and_kc** — 목록통관 배제 items, KC (Radio Waves Act) one-per-model
  exemption and its 1-year resale ban, supplement/medicine/alcohol/tobacco limits, quarantine, CITES
- **check_combined_taxation_risk** — 합산과세 risk under the current rule (same waybill, or same
  supplier on the same date), plus concrete spacing advice. It also tells agents that the old
  "same arrival day" rule no longer exists, instead of repeating outdated blog advice
- **get_customs_exchange_rate** — 관세청 weekly duty rate (수입/과세), live from data.go.kr when a key
  is present, otherwise the bundled official table with `data_mode: "snapshot"`

Calibrated against 관세청's own 예상세액 조회: apparel 300,000원 → 72,900원, whisky 300,000원 at the
basic 30% → 530,544원, reproduced to the won in the test suite.

Read-only, stateless, no user data stored. Every answer carries its legal basis and a disclaimer that
the HS code and declaration-date rate decide the final bill.

## Long description (KO)
해외직구 관부가세를 관세청 고시환율로 계산해 주는 MCP입니다. 물품가격 150/200달러 목록통관 판정,
과세가격(CIF), 관세·부가세·주세·개별소비세를 원화로 돌려주고, 전파법(KC) 1대 면제·건기식 6병·
목록통관 배제 품목·합산과세 위험까지 함께 알려줍니다. 계산은 관세청 '해외직구물품 예상세액 조회'와
같은 수식이며, 의류 30만 원 → 72,900원, 위스키 30만 원 → 530,544원 사례로 검증했습니다.

## Categories / tags
customs, duty, korea, shopping, de-minimis, import-restrictions, kc-certification, exchange-rate,
combined-taxation, commerce, travel, data-analytics

## Tools & pricing (x402)
| tool | price |
|---|---|
| check_de_minimis_and_duty | $0.01 |
| check_import_restrictions_and_kc | $0.01 |
| check_combined_taxation_risk | $0.01 |
| get_customs_exchange_rate | $0.01 |

## Secrets
`DATA_GO_KR_API_KEY` (optional) — without it the server answers from the bundled official weekly
rate table and labels the response `snapshot`.

## Links
- Repository: https://github.com/wnsrb003/kr-customs-check-mcp
- Research notes: docs/API-RESEARCH.md
