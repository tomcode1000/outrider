# Outrider eval

Fixer model: `glm-flash-latest` · Scout model: `deepseek-v4p1-flash-1214-ultrafast` · generated 2026-12-18T13:32:17Z · 8 tasks

| Condition | Passed | Pass rate | Mean steps | Mean edits | Mean seconds |
|---|---|---|---|---|---|
| baseline | 6/8 | 75% | 5.5 | 1.5 | 15.03 |
| briefing | 7/8 | 88% | 4.88 | 1.88 | 14.47 |

| Task | Baseline | Briefing |
|---|---|---|
| split-largest-remainder | pass (5 steps, 11.5s) | pass (4 steps, 7.609s) |
| tiered-marginal | pass (8 steps, 20.359s) | pass (5 steps, 11.469s) |
| coupon-stack-cap | pass (5 steps, 12.125s) | pass (4 steps, 11.937s) |
| overdue-days | pass (5 steps, 17.547s) | pass (6 steps, 20.735s) |
| prorate-month-length | pass (5 steps, 14.422s) | pass (4 steps, 9.203s) |
| running-balance-order | pass (5 steps, 12.0s) | pass (4 steps, 13.922s) |
| running-balance-rounding | fail (6 steps, 17.36s) | pass (8 steps, 28.219s) |
| checkout-order | fail (5 steps, 14.938s) | fail (4 steps, 12.641s) |
