# Token safety bot

A Telegram bot that checks a token contract and explains the risks in plain English. It has no npm dependencies.

Networks: Ethereum, BNB Chain, Base, Polygon, Arbitrum.

## Run

Requires Node.js 22.9 or newer.

1. Create a bot with [@BotFather](https://t.me/BotFather) and copy its token.
2. `cp .env.example .env`, then fill in `TELEGRAM_BOT_TOKEN` and `ADMIN_ID`.
3. `npm start`

Run only one copy at a time: Telegram allows one polling process per bot.

- `npm test` runs the tests offline.
- `npm run check -- base 0x…` checks one token in the terminal, without Telegram.

## Verdicts

| Verdict | Meaning |
|---|---|
| High risk | At least one serious problem was found |
| Caution | Warnings, but no serious problem |
| Not enough data | It is unknown whether the token can be sold, or at what tax |
| No major red flags found | The checks passed. This is not a promise of safety |

Missing data is listed under "Could not check" and never counts as a pass. The rules are in `src/rules.js`.

## Data

- [GoPlus](https://gopluslabs.io): contract, holder and liquidity data.
- [honeypot.is](https://honeypot.is): simulated buy and sell on Ethereum, BNB Chain and Base. Optional: if it is down, the report still works.

Check both services' rate limits and commercial terms before charging users.
