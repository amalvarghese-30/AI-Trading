# Strategy Comparison Report (`CRUDEOIL` 15m, `499` Bars, `mcx-crude-2026-v1`)

Measured live via `POST /api/strategies/compare` (`2026-12-14`, `2026-12-01` to `2026-12-14`, `100` BBL/lot, next-bar execution, `mcx-crude-2026-v1` costs):

| Strategy | Trades | Net PnL (INR) |
|---|---:|---:|
| `vwap_session` | 4 | `+₹86,186.53` |
| `trend_follower` | 19 | `+₹25,242.82` |
| `breakout` | 15 | `+₹14,626.74` |
| `rsi_momentum` | 15 | `+₹12,247.52` |
| `mean_reversion` | 9 | `+₹2,222.83` |
| `ema_macd_trend` | 35 | `-₹18,902.28` |
| `buy_and_hold` (benchmark) | 1 | `-₹95,795.94` |
| `momentum_1bar` | 237 | `-₹170,701.37` |

*Disclaimer: `499` bars (~12.5 days) is below the `2,000`-bar minimum target; no strategy is claimed statistically profitable.*
