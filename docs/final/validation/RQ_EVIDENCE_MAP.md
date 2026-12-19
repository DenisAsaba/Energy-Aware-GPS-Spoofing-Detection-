# Presentation questions and formal report mapping
The final project report and IEEE paper were read only and remain unchanged. Formal report §1.5 questions are reproduced below verbatim; presentation questions summarize the scope without replacing them.

RQ1. How was oracle-guided M4 different from GPS-based M5 for testing initial and M6 matrices? RQ2. Was M8 better at detecting active events compared to M5 by reducing false alarms? RQ3. Did M7 fallback help resolve tested scenarios and improve route-energy performance? RQ4. What were the trade-offs between false positives and event detection coverage of M9 OR, AND Staged strategies?

RQ5. In the fixed M10 grid, at what point do false reports affect actual route and battery energy from emitted state? RQ6. Will turning off the detector protection response have any effect on selected results, and can generic holds produce the same effect? This is a descriptive and specific question.

| Talk question | Formal mapping | Method and source | Finding | Slides |
|---|---|---|---|---|
| RQ1: GPS-derived feature detection | Formal RQ1 (M5 portion), RQ2; M4 remains non-deployable oracle context | Causal GPS features; frozen Phase 4 case_metrics.csv; per-condition saved predictions | Both flag anomalies; sample recall 19.30% / 39.08%; substantial misses | 8, 11–14 |
| RQ2: M5/M8 tradeoffs | Formal RQ2, extended to accepted M10 Phase 4 matrix | Same observations, eligibility and labels; reconstruct metrics from counts | M8 recall/F1 higher; M5 normal FPR lower; neither universally superior | 12–14 |
| RQ3: response, route and recorded energy | Formal RQ3 (M7 historical context), RQ5 and RQ6 | Phase 5 neutral policy pairs; Phase 6 routes; Phase 8 response ablations and generic holds | Selected lower recorded Wh only; neutral policies and attribution controls; no general savings | 15, 18 |
| Historical M9 contribution | Formal RQ4 | Historical aligned OR/AND/staged detector streams and preserved Algorithm 6 | Correlated-output tradeoff, not independent physical sensor fusion | 7, 8 and backup |

The historical M4/M5, M7 and M9 findings are not numerically pooled into the expanded M10 matrix. No formal hypothesis is rewritten as confirmed; the report's unsupported hypotheses remain unsupported.
