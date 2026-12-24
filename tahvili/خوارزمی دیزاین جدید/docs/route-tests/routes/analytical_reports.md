# F21 — گزارش‌های تحلیلی مدیر

> The route ledger below is the current generated audit snapshot and supersedes any older status/count matrix above.

سه مسیر خواندنی برای فیلترهای مجاز، کارت‌ها و ریزردیف‌ها، و خروجی هم‌نسخهٔ Excel/PDF. شاهد: `tests/route_audit/test_audit_analytical_reports.py`.

<!-- GENERATED ROUTE LEDGER START -->
## Route ledger — map input + current isolated probes

Generated from `docs/app-map/server-routes.csv`; branch `arena/f0702bd5-kharazmifinal`. Static DB columns and response keys are the supplied map's AST/OpenAPI summary, not runtime proof. ‘Probe actor’ is the role intentionally selected by the sweep; it is not a substitute for a complete authorization contract.

| Route | One-sentence purpose / handler | Probe actor + observed result | Current Android caller / screen | Inputs → response values | Static DB reads → writes | Side effects | Audit evidence/status |
|---|---|---|---|---|---|---|---|
| `GET /analytics/reports/filters` | Runs `get analytics filters` for `GET /analytics/reports/filters`. Source: `Kharazmi_Server/routers/analytical_reports.py:38`. | not probed / — | No static Retrofit caller in current overlay;<br> server-only/deferred screen attribution. | Input: query:branch_id<br>admin auth<br>Server response: AnalyticalOptions | Read: Branch;<br>Course;<br>Teacher;<br>Enrollment;<br>Transaction;<br>SessionLog;<br>analytics_row_history<br>Write: none | read only | 221-route smoke only;<br> business values/DB effects need a focused test or an explicit blocker. Map note: F21 analytics |
| `GET /analytics/reports/{tab}` | Runs `read analytical report` for `GET /analytics/reports/{tab}`. Source: `Kharazmi_Server/routers/analytical_reports.py:113`. | not probed / — | No static Retrofit caller in current overlay;<br> server-only/deferred screen attribution. | Input: path:tab<br>query:scope;<br>metric;<br>page;<br>revision<br>admin auth<br>Server response: report;<br>metrics;<br>detail | Read: Branch;<br>Course;<br>Teacher;<br>Enrollment;<br>Transaction;<br>SessionLog;<br>analytics_row_history<br>Write: none | read only | Targeted request reference(s): `tests/route_audit/test_audit_analytical_reports.py:71` (`test_current_debt_matches_existing_class_payable_instead_of_period_difference`);<br> assertion depth is per linked test,<br>not inferred here. Map note: F21 analytics |
| `GET /analytics/reports/{tab}/export` | Runs `export analytical report` for `GET /analytics/reports/{tab}/export`. Source: `Kharazmi_Server/routers/analytical_reports.py:172`. | not probed / — | No static Retrofit caller in current overlay;<br> server-only/deferred screen attribution. | Input: path:tab<br>query:scope;<br>format;<br>revision<br>admin auth<br>Server response: XLSX or PDF data | Read: Branch;<br>Course;<br>Teacher;<br>Enrollment;<br>Transaction;<br>SessionLog;<br>analytics_row_history<br>Write: none | read only | 221-route smoke only;<br> business values/DB effects need a focused test or an explicit blocker. Map note: F21 analytics |

**Interpretation:** a 2xx/4xx smoke result only records the observed response for this isolated seed. It does not prove the listed static DB effect or business invariant. Direct test references are navigation aids, not a claim that every requested edge case is covered.
<!-- GENERATED ROUTE LEDGER END -->
