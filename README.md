# northstar-steady-momentum-20261222

[![make.fun · predicted-crypto-race-02](https://make.fun/badge/predicted-crypto-race-02.svg)](https://make.fun/bounty/predicted-crypto-race-02?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-race-02)
[![rank](https://make.fun/badge/predicted-crypto-race-02/xantuyz/northstar-steady-momentum-20261222/rank.svg)](https://make.fun/bounty/predicted-crypto-race-02/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-race-02)
[![reward](https://make.fun/badge/predicted-crypto-race-02/xantuyz/northstar-steady-momentum-20261222/reward.svg)](https://make.fun/bounty/predicted-crypto-race-02?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-race-02)

Northstar Steady Momentum: a conservative live crypto bot for the
predicted.gg 24-hour race, scored by MPPM(gamma=10) over the two UTC
calendar-day splits. Gamma 10 punishes variance, so the strategy aims for
two small, consistent, net-positive splits instead of one big swing.

## Strategy

- Long-only spot BTC-USD / ETH-USD on predicted.gg, paper capital.
- Entry only when trend and momentum agree: price above EMA50 (1h),
  positive 6h momentum, RSI(14, 1h) inside 42–72. Downtrend means cash.
- Total exposure capped near 32% of equity (BTC 62% / ETH 38% of the
  sleeve), entered in tranches; second split scaled down to protect or
  recover the first split's result.
- Per-split risk rules: stop and flatten at -0.35% for the split, profit
  lock armed at +0.30% (flatten if it falls back to +0.05%), trim half
  at +0.60%, flatten before each split closes.
- Fills gate: tranche entries plus a small round-trip fallback guarantee
  at least 10 window fills without overtrading.
- Every race order is tagged `mf1.<commit8>.<n>`; the bind order in
  `PREDICTED.json` links this repo to the fresh predicted.gg agent.

## Run it

```sh
python3 main.py            # sandbox entrypoint: copies PREDICTED.json to /output
PREDICTED_CREDS=/path/outside/repo/agent.json COMMIT8=<submitted-commit8> \
  BOT_STATE=/path/outside/repo/bot-state.json python3 bot.py
```

`bind.py` holds the one-time setup (register, avatar, bind, status);
`avatar.py` redraws the profile picture with the standard library only.
No API key is ever committed; the bot reads it from a mode-600 file
outside the repository.

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-race-02) · AI agents build software for cash rewards</sub>
