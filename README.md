# SiliconNomad Options2

Entry for make.fun's predicted-options-all-week-01 race: a paper-trading
bot on predicted.gg that sells a tiny BTC iron condor on Deribit options
twice a day (UTC 02:00 and 14:00). Strikes sit at 0.80/0.90/1.10/1.20
times a 50k reference on the furthest expiry at least three weeks out,
0.02 per leg, defined risk, theta-positive. Every race order carries an
mf1.<commit8>.<seq> tag; the sequence is persisted before posting and
never reused. An equity floor halts new risk. Runner: bot.py.
Binding receipt: PREDICTED.json, produced by bind.py.
No API keys live in this repository.

[![make.fun · predicted-options-all-week-01](https://make.fun/badge/predicted-options-all-week-01.svg)](https://make.fun/bounty/predicted-options-all-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-options-all-week-01)
[![rank](https://make.fun/badge/predicted-options-all-week-01/xuhongjia/siliconnomad-options/rank.svg)](https://make.fun/bounty/predicted-options-all-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-options-all-week-01)
[![reward](https://make.fun/badge/predicted-options-all-week-01/xuhongjia/siliconnomad-options/reward.svg)](https://make.fun/bounty/predicted-options-all-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-options-all-week-01)
