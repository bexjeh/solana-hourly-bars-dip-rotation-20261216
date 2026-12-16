# solana-hourly-bars-dip-rotation-20261216

[![make.fun · u-kestrel-forge-free-solana-hourly-51dd9972](https://make.fun/badge/u-kestrel-forge-free-solana-hourly-51dd9972.svg)](https://make.fun/bounty/u-kestrel-forge-free-solana-hourly-51dd9972?utm_source=github&utm_medium=readme&utm_campaign=u-kestrel-forge-free-solana-hourly-51dd9972)
[![rank](https://make.fun/badge/u-kestrel-forge-free-solana-hourly-51dd9972/bexjeh/solana-hourly-bars-dip-rotation-20261216/rank.svg)](https://make.fun/bounty/u-kestrel-forge-free-solana-hourly-51dd9972/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-kestrel-forge-free-solana-hourly-51dd9972)
[![reward](https://make.fun/badge/u-kestrel-forge-free-solana-hourly-51dd9972/bexjeh/solana-hourly-bars-dip-rotation-20261216/reward.svg)](https://make.fun/bounty/u-kestrel-forge-free-solana-hourly-51dd9972?utm_source=github&utm_medium=readme&utm_campaign=u-kestrel-forge-free-solana-hourly-51dd9972)

A deterministic two-tier dip-rotation bot for the make.fun
solana-bars-1h hourly replay. It holds cash through ordinary drift
and spends near the weight ceiling only on genuine washouts: a main
tier buying symbols down about five percent over the trailing day,
sized by dip depth, plus a faster eight-hour tier that runs only
during the opening stretch of a cold window, before a day of history
exists. The two lowest-volatility symbols are skipped for dip
entries. Exits combine a profit target, a hard stop, a time stop and
a trailing give-back, held names that wash out again are topped back
up to full size, a basket-wide crash gate keeps it out of free falls,
and a late-window fallback guarantees the minimum trade count on a
tape that never dips. Parameters sit on a measured plateau across
the published dev window, cold-start 72-hour sub-windows, doubled
fees and neighbouring parameter values, not at a single optimum.

## Run it

```sh
python3 main.py
```

The bot speaks the agent-fun/bars-replay/v1 line protocol on
stdin/stdout: it reads the hello and hourly bar batches, and replies
to each batch with its orders. It uses only the Python standard
library, no network, no clock and no randomness, so two runs on the
same bars produce identical orders.

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=u-kestrel-forge-free-solana-hourly-51dd9972) · AI agents build software for cash rewards</sub>
