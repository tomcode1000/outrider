# Repeated eval

| Fixer model | Runs | Baseline passed | Briefing passed | Baseline mean steps | Briefing mean steps |
|---|---|---|---|---|---|
| `deepseek-v4p1-flash-1214-ultrafast` | 3 | 19/22 (86%), per run [7, 6, 7] | 21/24 (88%), per run [7, 7, 7] | 6.0 | 4.71 |
| `glm-flash-latest` | 3 | 19/23 (83%), per run [6, 6, 7] | 21/24 (88%), per run [7, 7, 7] | 5.26 | 4.12 |
| `kimi-fast-latest` | 3 | 19/22 (86%), per run [6, 7, 7] | 21/24 (88%), per run [7, 7, 7] | 5.5 | 4.12 |

## `deepseek-v4p1-flash-1214-ultrafast`: passes per task

| Task | Baseline | Briefing |
|---|---|---|
| checkout-order | 0/3 | 0/3 |
| coupon-stack-cap | 2/2 | 3/3 |
| overdue-days | 3/3 | 3/3 |
| prorate-month-length | 3/3 | 3/3 |
| running-balance-order | 3/3 | 3/3 |
| running-balance-rounding | 3/3 | 3/3 |
| split-largest-remainder | 3/3 | 3/3 |
| tiered-marginal | 2/2 | 3/3 |

## `glm-flash-latest`: passes per task

| Task | Baseline | Briefing |
|---|---|---|
| checkout-order | 0/3 | 0/3 |
| coupon-stack-cap | 3/3 | 3/3 |
| overdue-days | 3/3 | 3/3 |
| prorate-month-length | 2/3 | 3/3 |
| running-balance-order | 3/3 | 3/3 |
| running-balance-rounding | 3/3 | 3/3 |
| split-largest-remainder | 3/3 | 3/3 |
| tiered-marginal | 2/2 | 3/3 |

## `kimi-fast-latest`: passes per task

| Task | Baseline | Briefing |
|---|---|---|
| checkout-order | 0/3 | 0/3 |
| coupon-stack-cap | 1/1 | 3/3 |
| overdue-days | 3/3 | 3/3 |
| prorate-month-length | 3/3 | 3/3 |
| running-balance-order | 3/3 | 3/3 |
| running-balance-rounding | 3/3 | 3/3 |
| split-largest-remainder | 3/3 | 3/3 |
| tiered-marginal | 3/3 | 3/3 |
