# F22 — نرخ پیشنهادی مدیر

> The route ledger below is the current generated audit snapshot and supersedes any older status/count matrix above.

| مسیر | نقش و اثر | آزمون |
| --- | --- | --- |
| `GET /rate_advice` | مدیر: خواندن پیشنهاد شعبهٔ مجاز یا فهرست شعب فعال برای انتخاب مدیر کل؛ معلم: اطلاعیهٔ شعبهٔ پروندهٔ خودش، بدون انتخاب شعبه. بدون write. | `test_audit_rate_advice.py` |
| `PUT /rate_advice` | فقط مدیر؛ اعتبارسنجی تعداد و مبلغ و توضیح، کنترل نسخه و ثبت اتمیک در جدول مجزای `rate_advice`. بدون write به کلاس، تعرفه، سهم، تسویه یا تراکنش. | `test_audit_rate_advice.py` |

<!-- GENERATED ROUTE LEDGER START -->
## Route ledger — map input + current isolated probes

Generated from `docs/app-map/server-routes.csv`; branch `arena/f0702bd5-kharazmifinal`. Static DB columns and response keys are the supplied map's AST/OpenAPI summary, not runtime proof. ‘Probe actor’ is the role intentionally selected by the sweep; it is not a substitute for a complete authorization contract.

| Route | One-sentence purpose / handler | Probe actor + observed result | Current Android caller / screen | Inputs → response values | Static DB reads → writes | Side effects | Audit evidence/status |
|---|---|---|---|---|---|---|---|
| `GET /rate_advice` | Runs `get rate advice` for `GET /rate_advice`. Source: `Kharazmi_Server/routers/rate_advice.py:64`. | not probed / — | No static Retrofit caller in current overlay;<br> server-only/deferred screen attribution. | Input: query:branch_id:optional<br>auth<br>Server response: RateAdviceView | Read: Branch;<br>RateAdvice;<br>User;<br>Teacher<br>Write: none | read only | 221-route smoke only;<br> business values/DB effects need a focused test or an explicit blocker. Map note: F22 advisory notice only |
| `PUT /rate_advice` | Runs `publish rate advice` for `PUT /rate_advice`. Source: `Kharazmi_Server/routers/rate_advice.py:90`. | not probed / — | No static Retrofit caller in current overlay;<br> server-only/deferred screen attribution. | Input: body:RateAdviceDraft<br>admin auth<br>Server response: RateAdviceView | Read: Branch;<br>RateAdvice;<br>User<br>Write: rate_advice | revision checked publication | 221-route smoke only;<br> business values/DB effects need a focused test or an explicit blocker. Map note: F22 no writes to financial models |

**Interpretation:** a 2xx/4xx smoke result only records the observed response for this isolated seed. It does not prove the listed static DB effect or business invariant. Direct test references are navigation aids, not a claim that every requested edge case is covered.
<!-- GENERATED ROUTE LEDGER END -->
