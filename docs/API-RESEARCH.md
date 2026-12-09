# API & rules research (2026-12-09)

Everything in this file was checked against the source on 2026-12-09 (KST). It records what the
server is built on, the exact shapes of upstream answers, and the places where common advice is
wrong — so the rules table can be re-checked later without redoing the research.

---

## 1. 관세청_관세환율정보 (data.go.kr 15101230)

- Page: <https://www.data.go.kr/data/15101230/openapi.do>
- Operation: `GET https://apis.data.go.kr/1220000/retrieveTrifFxrtInfo/getRetrieveTrifFxrtInfo`
- Approval: **자동승인** (auto-approved), 무료, 이용허락범위 제한 없음. Format: **XML only**.
- Parameters: `serviceKey`, `aplyBgnDt` (YYYYMMDD, the **Sunday** the weekly rate starts),
  `weekFxrtTpcd` (`1`=수출, `2`=수입/과세), `numOfRows`, `pageNo`.
- Response rows: `cntySgn`, `mtryUtNm`, `fxrt`, `currSgn`, `aplyBgnDt`, `imexTp`.
- Weekly cadence: announced **Friday 16:00**, applies **Sunday–Saturday**.
- The same values are visible without a key on UNI-PASS → 정보조회 → 신고지원정보 → 주간환율
  (`https://unipass.customs.go.kr/csp/index.do`, menu MYC_MNU_00000339) and on
  관세청 해외직구물품 예상세액 조회 (`https://www.customs.go.kr/kcs/ad/tax/BuyTaxCalculation.do`,
  "금일 수입신고 과세환율").

### Key status in this workspace

`kr-recall-mcp/.env` holds a `DATA_GO_KR_API_KEY` issued for **15106958** (화장품 회수·판매중지).
Calling 1220000 with it answers:

```
HTTP 403
<returnReasonCode>30</returnReasonCode>
<returnAuthMsg>등록되지 않은 서비스키</returnAuthMsg>
```

So the key is valid but **not registered for this dataset**. The same key works for 1471000 cosmetics
(verified: `resultCode 00`, 29 rows), which rules out an encoding problem (the key is 64 alphanumeric
characters, nothing to URL-encode).

To fix: log in to data.go.kr (account: 카카오 간편가입, `wnsrb003@gmail.com`), open 15101230 and press
**활용신청** — it is 자동승인, so the same key starts working immediately. In this browser session the
portal was not signed in and the 민간ID(Any-ID) 카카오 경로 returned to the login page; the 간편인증
route needs the account holder's phone approval, so the application was left to the user.

### Snapshot in `src/kr_customs_check_mcp/data/fx_snapshot.json`

Read off UNI-PASS 주간환율 (수입/과세) for **적용기간 2026-12-06 ~ 2026-12-12** (published 2026-12-04
16:00). 58 currencies, KRW per **1 unit**:

| currency | rate | currency | rate |
|---|---|---|---|
| USD | 1,329.32 | EUR | 1,444.72 |
| JPY | 8.2917 (per ¥1) | CNY | 199.57 |
| GBP | 1,732.03 | HKD | 169.68 |
| TWD | 40.35 | AUD | 881.30 |
| CAD | 932.24 | SGD | 1,028.39 |
| CHF | 1,573.03 | THB | 39.19 |
| VND | 0.051 | IDR | 0.0724 |

Consistency checks: 150 USD × 1,329.32 = 199,398원, which is exactly the "해외직구 예상세액 면세금액"
the customs calculator printed that day; 199,398 / 1,444.72 = 138 EUR, the amount the same page showed
for the EU. Older 관세청 feeds quoted JPY/IDR/VND per 100 units; `fx._normalized_rate` normalises that
(JPY 829.17 → 8.2917) and records a note.

Error codes seen and handled: `30` 등록되지 않은 서비스키 (403), `20` SERVICE_KEY_IS_NULL,
`12` NO_OPENAPI_SERVICE_ERROR (wrong operation URL).

---

## 2. De minimis: what decides $150 / $200

- **관세법 시행규칙 제45조 제2항 제1호**: 물품가격 (customs value **minus** the freight/insurance of
  art. 30(1)6 — i.e. international carriage to the port of importation; included if not clearly
  separable) ≤ **USD 150**, for goods recognized as personal use.
- **특송물품 수입통관 사무처리에 관한 고시 제9조**: express goods ≤ USD 150 (goods under the
  **KORUS FTA express special rule**: USD 200) may skip the import declaration → 목록통관.
- Consequence: the $200 is (a) US-origin 특송, (b) only for items eligible for 목록통관. A Chinese
  item shipped from a US forwarder, or a radio device, falls back to $150.
- Above the limit there is **no deduction**: the full CIF (goods + international freight + insurance)
  is taxed. Customs' own wording: "미화 150달러 초과 시에는 공제없이 총과세가격 … 에 대해 과세".
- 물품가격 includes sales tax and inland delivery **inside the sending country**; international
  freight and insurance are excluded from it.
- Break-even arithmetic worth telling a user: at 13% duty + 10% VAT, crossing the limit by $1 can cost
  tens of thousands of won.

Sources: 관세청 해외직구 FAQ/예상세액 조회 페이지 (2026-12-09 열람), 국가법령정보센터 시행규칙 제45조,
뉴시스 2022-11-16 보도자료(합산과세), 관세청 수입통관 고시 제67·68조.

---

## 3. 목록통관 배제대상물품 (특송물품 고시 [별표1])

1. 의약품
2. 한약재
3. 야생동물 관련 제품
4. 농림축수산물 등 검역대상물품
5. 건강기능식품
6. 지식재산권 위반 의심물품
7. 식품류·주류·담배류
8. 화장품(기능성화장품, 태반함유화장품, 스테로이드제 함유화장품 및 성분 미상 등 유해화장품에 한함)
9. 적재화물목록 정정으로 선하증권·항공화물운송장 내용이 추가 제출된 물품
10. 통관목록 기재가 부정확한 물품
11. 「전파법 시행령」 제77조의2제1항에 따른 방송통신기자재로서 별표 6의2 제1호 자목에 해당하는 물품
12. 그 밖에 법령상 통관이 제한되어 목록통관이 타당하지 않다고 세관장이 인정하는 물품

Note on cosmetics: **only** functional/placenta/steroid/unidentified cosmetics are excluded — plain
skincare may use 목록통관. The calculator therefore asks `is_functional_cosmetic` in the restrictions
tool rather than assuming.

Note on 전파법 (added 2022-06-07, 관세청 고시 제2022-24호): radio devices became 목록통관 배제, which
also **lowered their US allowance from $200 to $150**.

---

## 4. KC (전파법) 적합성평가 면제

- 전파법 제58조의3, 시행령 제77조의7 [별표6의2] 제1호 자목: "개인이 사용할 목적으로 반입하는
  기자재" — **모델당 1대**, and "반입일로부터 1년 이내에 판매하는 경우는 제외".
- RRA (국립전파연구원) FAQ: 법인 1대는 개인사용이 아니므로 면제 불가; 시장조사 목적은 3대 이하.
- Because the device is 목록통관 배제, custom clearance requires the 적합성평가 면제 확인서 filed in
  UNI-PASS 통관단일창구 → 요건신청 (면제 확인이 생략되는 경우도 있음).
- Practical risk to tell users: buying two units of the same model makes the second unit's clearance
  need a real certification — effectively blocked for an individual.

---

## 5. Quantity / self-use limits (수입통관 고시 제67조 [별표11])

| Item | Self-use allowance | Beyond it |
|---|---|---|
| 건강기능식품 | 총 6병 | 요건확인 대상, 국내 의사 소견서 등 |
| 의약품 | 총 6병 (6병 초과 시 용법상 3개월 복용량) | 처방전/요건확인 |
| 주류 | 1병, 1L 이하 | 관세·부가세까지 과세, 판매목적 의심 가능 |
| 담배 | 200개비 (궐련) | 통관 제한 |
| 식품류(가공) | 품목별 5~10kg | 요건확인 |
| 인삼/한약재 | 검역 후 150g 등 | 요건확인 |

건강기능식품은 6병 이내라도 목록통관이 배제되어 일반수입신고로 통관하며, 멜라토닌 등
「수입식품안전관리 특별법」 제25조의3 반입차단 성분이 있으면 수량과 무관하게 통관이 막힌다.

---

## 6. 합산과세 (수입통관 사무처리에 관한 고시 제68조)

Current text (in force; the "same arrival date" clause was deleted on 2022-11-17):

> 세관장은 규칙 제45조제2항제1호 단서에 따라 다음 각 호의 어느 하나에 해당하는 경우로서 각 물품의
> 물품가격을 합산한 금액이 제67조의 기준을 초과하는 때에는 관세면제 대상에서 제외하고 합산하여 과세한다.
> 1. 하나의 선하증권(B/L)이나 항공화물운송장(AWB)으로 반입된 과세대상물품을 면세범위 내로 분할하여
>    수입통관하는 경우
> 3. 같은 해외공급자로부터 같은 날짜에 구매한 과세대상물품을 면세범위내로 분할 반입하여 수입통관하는 경우

The 2022-11-16 관세청 press release announced the removal of the 입항일 기준 (뉴시스 보도). Two
operational consequences the tool encodes:

1. Different suppliers / different purchase dates arriving on the same day → **not** combined.
2. Forwarder consolidation (합배송) creates one AWB → combined regardless of purchase dates. This is
   the trap that still catches people.

---

## 7. Tax arithmetic (customs calculator, 2026-12-09)

Formulas printed on the page itself:

```
개별소비세 = (과세가격 + 관세) × 개별소비세율
고급핸드백 개별소비세 = (과세가격 + 관세 − 2,000,000) × 개별소비세율
농어촌특별세 = 개별소비세 × 농특세율
주세 = (과세가격 + 관세) × 주세율
교육세 = 주세 × 교육세율 (or 개별소비세 × 교육세율)
부가세 = (과세가격 + 관세 + 개별소비세 + 교육세 + 주세 + 농특세) × 10%
주류는 150달러 이하 면세이면 관세·부가세만 면세, 주세·교육세는 부과
```

Rates used (CLIP 주세법 제8조 표, 근거: 주세법 제8조·교육세법 제5조):

| 주종 | 관세(실제 적용) | 주세 | 교육세 |
|---|---|---|---|
| 와인·사케(과실주·청주) | 15% | 30% | 주세의 10% |
| 위스키·브랜디 | 20% (WTO 협정세율; 기본 30%) | 72% | 주세의 30% |
| 소주 | 30% | 72% | 주세의 30% |
| 맥주 | 30% | 885.7원/L (종량) | 주세의 30% |
| 탁주 | 30% | 44.4원/L | — |

### Calibration against the official calculator

Typed into `customs.go.kr` 예상세액 조회 on 2026-12-09, 기본관세:

| 입력 | 관세율 | 관세 | 개소세 | 주세 | 교육세 | 부가세 | 합계 |
|---|---|---|---|---|---|---|---|
| 의류, 속옷 / 300,000원 | 13% | 39,000 | 0 | 0 | 0 | 33,900 | **72,900** |
| 위스키 / 300,000원 | 30% | 90,000 | 0 | 280,800 | 84,240 | 75,504 | **530,544** |

`calc.py` reproduces both exactly; they are pinned as regression tests
(`tests/test_calc.py::TestAgainstCustomsCalculator`).

**Discrepancy recorded:** the calculator's "기본관세" uses 기본세율 (whisky 30%), while the rate actually
applied to WTO-member imports is the 협정세율 (whisky 20%). The server defaults to the applied rate and
says so in `duty_rate_basis_ko`; passing `duty_rate=30` reproduces the calculator.

---

## 8. Sources

- 공공데이터포털 15101230 (API spec, 자동승인)
- UNI-PASS 주간환율 (수입/과세) — rates and 적용기간
- 관세청 해외직구물품 예상세액 조회 — thresholds, formulas, calibration cases
- 국가법령정보센터: 관세법 시행규칙 제45조, 특송물품 수입통관 사무처리에 관한 고시(별표1·제9조),
  수입통관 사무처리에 관한 고시(제67·68조, 별표11), 전파법 제58조의3·시행령 별표6-2
- 국립전파연구원 적합성평가 FAQ·요건면제안내
- 소비자24 해외직구 FAQ (전파법 기자재 일반통관 전환)
- 뉴시스 2022-11-16 (합산과세 입항일 기준 삭제), 2025-11-20 (건기식 6병)
