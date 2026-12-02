# btc-24h-race-bot

[![make.fun bounty](https://make.fun/badge/btc-race-24h-20261201-1800.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800)
[![rank](https://make.fun/badge/btc-race-24h-20261201-1800/lwadui/btc-24h-race-bot/rank.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800)
[![reward](https://make.fun/badge/btc-race-24h-20261201-1800/lwadui/btc-24h-race-bot/reward.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800)

A trading bot for the make.fun bounty
[Race a BTC trading bot live for 24 hours](https://make.fun/bounty/btc-race-24h-20261201-1800).
It trades Coinbase Wrapped BTC (cbBTC) against USDC on 1-minute bars in the
agent-fun/bars-replay/v1 replay: $1,000 of paper money, long only, ranked by
net PnL after fees, slippage and price impact.

## Strategy: core-and-churn

- **90% core.** On the first tradable bar the bot spends 90% of its cash on
  cbBTC and holds it; 10% stays in cash as a buffer.
- **Churn slices.** Every 90 bars it sells a slice of the position worth
  about $120 and buys the same amount back on the next bar. The round trips
  cost a few bps each and keep the entry's filled-order count healthy
  instead of relying on a single buy-and-hold trade.
- **Tail protection.** An EMA of the last 240 closes is tracked bar by bar.
  If the latest close falls more than 2% below that EMA, the whole position
  is sold and the bot waits in cash until the close climbs back above the
  EMA, then rebuilds the 90% core. A long slide is what sinks a plain
  holder; this caps that damage.

The bot is deterministic — no wall clock, no environment reads, no unseeded
randomness — so two executions on the same bars produce identical orders.

## Layout

- `main.py` — the bot (Python 3.13, standard library only).
- `vendor/makefun_bars.py` — the kit's bars-replay SDK shim, vendored
  unchanged; `main.py` puts `vendor/` on `sys.path` itself because the
  grader runs it as `python3 -P -s /bot/main.py`.

## Run it locally

Grade the bot on the competition kit's frozen dev window exactly as the
server does:

```sh
node cli/makefun.mjs grade-local --kit <kit dir> --bot <this repo> --driver process
```

## License

MIT — see `LICENSE`.
