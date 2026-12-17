# Is There an Edge on Polymarket "SOL Up/Down" Markets?

*Version française disponible ici : [README.fr.md](README.fr.md)*

*A pre-registered, paper-only audit of Polymarket's 15-minute (and 5-minute) SOL "Up/Down" markets against Binance prices. Fees and spread are accounted for, rules are frozen in files before computing, and no tradable edge has been confirmed so far. Some tests are still running.*

**Answer as of 2026-12-15: no exploitable edge has been demonstrated.** Several tests are still running.
No real orders have been placed. This repository is not investment advice.

![Mean return per bet across tested hypotheses: none confirmed](Code_Generated_Image.png)

Key takeaway: three hypotheses initially appeared profitable on first measurement. None held up upon verification. The third even passed its out-of-sample confirmation window before a sample-construction bias was uncovered ([details](resultat_calibration_2026-12-15.md)).

## The Question

Every 15 minutes, Polymarket opens a binary market: will the price of SOL finish above or below its starting price? Settlement is based on a 60-second time-weighted average (Chainlink feed). Using publicly available data, can we buy shares below their true probability?

## Methodology

- Each test's decision rule is pre-registered in writing prior to computation (`regle_*.md` files), specifying the metric and threshold.
- Zero look-ahead bias: any decision made at time `t` relies strictly on information available prior to `t`.
- A hypothesis is only retained if the lower bound of its 95% confidence interval remains strictly above zero.
- Taker fees (`rate × p × (1 - p)`) and, depending on the test, bid-ask spread are deducted.
- Any positive finding is re-validated on a strictly untouched out-of-sample period.

Known limitation: the pre-registration rules for completed tests were written and executed on the same day, prior to creating this repository. Their chronological precedence therefore cannot be independently verified via Git commit history.

## Results

`c` = cents per share. Brackets indicate 95% confidence intervals.

| Test | Result | Conclusion |
|---|---|---|
| Does Binance (60s TWAP) predict official settlement? | 662/672 (98.5%) | yes, almost always |
| Buy the favorite at 14 min, calibration week | n=84, +10.5c [+3.8; +16.2] | biased: thresholds were selected on this sample |
| Same rule on BTC and ETH (2c spread) | n=166, -5.5c [-12.1; +0.8] | failed to replicate |
| Same rule on SOL, 67 days before the calibration week (14-min price rebuilt from individual trades) | n=844, +1.1c, CI lower bound -1.3c | unconfirmed: lead abandoned ([details](resultat_favori_historique_2026-12-15.md)) |
| Public weather forecasts vs. prices of "highest temperature" markets (1,147 bets in the confirmation period of a 51-day backtest) | -5.0c, CI lower bound -7.7c | losing: abandoned ([details](resultat_meteo_backtest_2026-12-15.md)) |
| Favorite via passive (maker) order at 14 min, order book rebuilt from trades (67 days) | 145 fills, -14.4c, CI lower bound -22c | losing (adverse selection): abandoned ([details](resultat_maker_historique_2026-12-15.md)) |
| Arbitrage between SOL 5-min and 15-min markets, real trade prices (67 days) | 34 opportunities, +$0.44 per pair, CI lower bound +$0.27 | criterion met, but about $1.5/day at best and the two legs are not simulated: awaiting the live test ([details](resultat_arbitrage_historique_2026-12-15.md)) |
| Favorite at 14 min on BTC and ETH, 67 days of rebuilt trades (2c spread) | BTC n=878, -1.2c, CI lower bound -3.7c; ETH n=849, +0.2c, CI lower bound -2.3c | unconfirmed: abandoned ([details](resultat_btc_eth_historique_2026-12-17.md)) |
| Maker order at the bid on BTC and ETH, 67 days (order book rebuilt from trades) | BTC 237 fills, -10.5c, CI lower bound -16.5c; ETH 237 fills, -4.7c, CI lower bound -10.2c | losing (adverse selection): abandoned ([details](resultat_btc_eth_historique_2026-12-17.md)) |
| Arbitrage between 5-min and 15-min markets on BTC and ETH, real trade prices (67 days) | BTC 84 opportunities, +$0.26 per pair, CI lower bound +$0.18; ETH 46, +$0.28, lower bound +$0.16 | criterion met on paper, but a first look at the live order books (3 opportunities, +$0.006 per pair) is far lower: trade prices were already taken. Awaiting the live test ([details](resultat_btc_eth_historique_2026-12-17.md)) |
| Polymarket reaction lag to a Binance price jump | median 86 ms (61 jumps) | too short to exploit from a standard PC |
| Top wallets over 4 days, tracked over next 3 days | 5 out of 10 still profitable | not demonstrated |
| Strategy archetypes, out-of-sample | no archetype with CI lower bound > 0 | not demonstrated |
| Makers vs. takers (7 days) | makers +$262/day [-$596; +$1,128] | not demonstrated |
| Makers buying between 0.20 and 0.40, prior week | +$310/day [-$517; +$1,172] | unconfirmed |
| Top 20 wallets of Week A, measured in Week B | +$10,224 then +$3,445 [-$114; +$7,135] | narrowly not demonstrated |
| Fade the previous 15-min slot outcome | n=1159, +0.4c [-2.5; +3.3] | no |
| "Both sides" strategy sourced from X | +0.9c per slot [-0.2; +2.1] | no |
| Maker order at 0.90–0.95 in the final minute | +4.0c [+0.7; +7.2], then +2.1c [-2.7; +7.0] on a fresh week | unconfirmed |
| Buy at 95c or 5c, SOL 15-min (3 weeks) | 0 of 12 cells retained | no |
| Buy at 95c or 5c, SOL 5-min (7 days) | 0 of 10 cells retained | no |
| Calibration by category: sides priced at 0.10–0.30 at T-1d (2 of 57 cells) | +3.2c overall, and +7.9c in weather, on confirmation period | artifact: filter used final market volume; without it, mean price 0.200 and win rate 0.200 |

Additional observations:

- Over 90 days of Binance prices, the 15-minute variance ratio (1 = random walk) is 0.92 [0.88; 0.97] for SOL, 0.91 [0.84; 0.97] for ETH, and 0.97 [0.91; 1.03] for BTC. At 5 minutes, it is consistent with 1.
- The top-performing taker wallet appears to react to Binance moves within < 500 ms prior to its trades (34 trades only: descriptive observation, and the wallet was selected ex-post).

## Ongoing Tests

| Test | Stopping / Decision Criterion | Rule File |
|---|---|---|
| Favorite at 14 min, out-of-sample (slots after 2026-12-14 03:00 UTC) | 450 trades (150 initially, raised on 2026-12-15 when 12 trades had been observed); CI lower bound > 0 after 2c spread | see below. The historical test of 2026-12-15 is negative: this live test no longer decides anything |
| Favorite via maker limit order | 150 simulated maker fills | `regle_maker_2026-12-14.md` |
| Cross-horizon arbitrage between 5-min and 15-min markets | 7 days of live collection, at least 30 executable opportunities | `regle_arbitrage_5m_15m_2026-12-14.md` |
| Sides priced at 0.10–0.30 at T-1d, live, using volume and ask known at bet time | 900 resolved bets (250 in weather) over at least 7 days; CI lower bound > 0 | `regle_calibration_temps_reel_2026-12-15.md` |
| Do liquidity rewards outweigh adverse selection losses? (simulation, 120 markets) | 5 full days of order-book recording | `regle_recompenses_2026-12-15.md` |
| Public ensemble weather forecasts vs. "highest temperature" markets, live (parameters fitted once, from 2026-12-21) | 250 bets over at least 8 dates; CI lower bound > 0 and both halves positive | `regle_meteo_2026-12-15.md` |

The pre-registration rules for historical calibration and liquidity rewards were published prior to any result computation. The live calibration rule was written before any observation was collected.

Pre-registered rule for the primary test: buy the favored side at `t = 14 min` if its price lies in `[0.65; 0.92]`, with fee `0.01 × p × (1 - p)`. The hypothesis is rejected if, around 450 trades, the lower bound of the 95% CI after a 2c spread fails to remain above 0. The threshold was 150 trades originally. It was raised on 2026-12-15, when only 12 out-of-sample trades had been observed: 150 trades only detect a net gain of about 5c, whereas 450 detect gains from 3–4c.

## Not Yet Tested

BTC wallet profiling, 1-hour markets, signals derived from Binance perpetual futures, and off-Polymarket hedging.

## Reproduction

Python 3.12, `pip install -r requirements.txt`. Run commands from the repository root. Raw datasets are excluded from the repository: scripts fetch data directly from public Polymarket and Binance APIs. Time windows are computed relative to execution time, so outputs will differ from the figures reported above. High-resolution (1-minute) price history is retained by the API for approximately 7 days.

| Command | Description |
|---|---|
| `python audit_sol.py` | 7-day audit and favorite-bias test |
| `python replication_btc_eth.py` | Replication across BTC and ETH |
| `python archive_prices.py` then `python calibration.py` | Market price probability calibration |
| `python recorder_v4.py` | Live L2 order-book recorder |
| `python latency_probe.py --hours 1.5` | Reaction lag to Binance price moves |
| `python arb_5m15m.py record` then `python arb_5m15m.py analyze` | Cross-horizon 5-min / 15-min arbitrage |
| `python wallets_study.py`, `python wallets_profile.py` | Wallet PnL decomposition and behavioral profiling |
| `python wallets_oos.py`, then `python maker_prev_week.py` and `python recettes_semaine3.py` | Downloads three weeks of fills and runs out-of-sample tests |
| `python maker_taker.py`, `python big_winners.py`, `python recettes_twitter.py`, `python reversal.py`, `python extremes.py 15m` | Local offline backtests across collected weeks |
| `python download_5m.py` | 5-minute market downloader (triggers `extremes.py 5m`) |
| `python taker_signal.py`, `python taker_signal_ms.py` | Tests whether top takers react to Binance feeds |
| `python calibration_marches.py all` | Price calibration by category (resumable after interruption) |
| `python calibration_diag_volume.py` | Post-hoc diagnostic on volume-filter selection bias (run after previous command) |
| `python calibration_temps_reel.py record` then `python calibration_temps_reel.py analyze` | Live forward-test of the calibration bet |
| `python favori_historique.py download` then `python favori_historique.py analyze` | SOL 15-min favorite rule on historical individual trades |
| `python historique_maker_arbitrage.py download`, then `... maker` and `... arbitrage` | Maker and 5-min/15-min arbitrage rules on historical trades (order book rebuilt from trades) |
| `python replication_btc_eth_historique.py download` then `... analyze` | The three rules replayed on BTC and ETH (per-market fees) |
| `python extra_arbitrage_delai_2026-12-17.py` | Exploratory: does the arbitrage survive a delay between the two legs? |
| `python meteo_backtest.py download` then `python meteo_backtest.py analyze` | Weather: past forecasts vs. past market prices |
| `python meteo_temps_reel.py record` (then `fit` from 2026-12-21, then `analyze`) | Weather: the same test live (Open-Meteo forecasts, CC BY 4.0) |
| `python recorder_recompenses.py` | Records order books on liquidity-reward markets (analysis script upcoming) |

Wallet addresses are replaced with a cryptographic hash in written outputs. This provides pseudonymization rather than true anonymity, as underlying transactions remain public on-chain.

Known issue: `reversal.py` selects the lowest price within the same second, which slightly favors the tested strategy. The conclusion (no edge) is unaffected.

## Credits

Research conducted with the assistance of Claude Code (AI coding assistant) for code implementation and statistical analysis.
