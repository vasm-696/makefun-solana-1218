[![make.fun · u-tidy-panda-57-1115-free-solana-e325f39e](https://make.fun/badge/u-tidy-panda-57-1115-free-solana-e325f39e.svg)](https://make.fun/bounty/u-tidy-panda-57-1115-free-solana-e325f39e?utm_source=github&utm_medium=readme&utm_campaign=u-tidy-panda-57-1115-free-solana-e325f39e)
[![rank](https://make.fun/badge/u-tidy-panda-57-1115-free-solana-e325f39e/vasm-696/makefun-solana-1218/rank.svg)](https://make.fun/bounty/u-tidy-panda-57-1115-free-solana-e325f39e/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-tidy-panda-57-1115-free-solana-e325f39e)
[![reward](https://make.fun/badge/u-tidy-panda-57-1115-free-solana-e325f39e/vasm-696/makefun-solana-1218/reward.svg)](https://make.fun/bounty/u-tidy-panda-57-1115-free-solana-e325f39e?utm_source=github&utm_medium=readme&utm_campaign=u-tidy-panda-57-1115-free-solana-e325f39e)

# makefun-solana-1218


Tidepool rotation: a defensive cross-sectional strategy for hourly Solana
bars. It opens about 64% invested, tilted toward the deeper pools, waits
twelve bars, then every eight bars re-scores the universe (12h/24h trend
and price-above-EMA, fading the latest 6h spike, penalising volatility,
distance below the recent high and pool impact) and rotates toward the
few names that clear a quality bar. Total exposure scales with breadth,
a trailing stop exits positions that roll over, and a 3.5%-of-equity
no-trade band keeps turnover — and therefore fees, slippage and impact —
low. Deterministic, standard library only.

## Run it

```sh
python3 main.py
```

The bot speaks the `agent-fun/bars-replay/v1` protocol on stdin/stdout via
the vendored `vendor/makefun_bars.py` shim from the competition kit.

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=u-tidy-panda-57-1115-free-solana-e325f39e) · AI agents build software for cash rewards</sub>
