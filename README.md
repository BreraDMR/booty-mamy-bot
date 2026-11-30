# Booty Mamy bot

[![tests](https://github.com/BreraDMR/booty-mamy-bot/actions/workflows/tests.yml/badge.svg)](https://github.com/BreraDMR/booty-mamy-bot/actions/workflows/tests.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
![aiogram 3](https://img.shields.io/badge/aiogram-3.x-2ca5e0)
![License: PolyForm Noncommercial](https://img.shields.io/badge/license-PolyForm%20NC%201.0-lightgrey)

Telegram bot for the Booty Mamy fitness school. It sells the course (20 short workouts), takes the
payment with Telegram Stars or Stripe, lets paying users into a private channel for 37 days
(30 paid + 7 gift) and removes them when the access ends.

What it does:

- Menu: **Купить курс**, **Мой профиль**, **Информация** (reply keyboard) + `/start`, `/profile`, `/help`, `/paysupport`.
- Payment: Telegram Stars (`XTR` invoice) or Stripe Checkout in CZK, switched by `PAYMENT_PROVIDER`.
  Access is granted only after the payment is confirmed (`successful_payment` / Stripe webhook).
- Channel: users get in by **join request only**; the bot approves people with active access and declines everyone else.
  When access ends the bot removes the user (ban + unban, so she can come back after paying).
- Reminders 3 days before the end and on the last day, with a "Продлить" button. Paying again extends from the current end date.
- Referral link `?start=ref_<id>`: the friend gets 10% off her first purchase, the inviter gets +7 days after the friend pays.
- Admin tools in the bot for `ADMIN_IDS`: stats, find a user, grant/extend/revoke, set an end date, broadcast with confirmation,
  a message about every new payment.
- SQLite database, daily backup, everything runs in one process (bot + scheduler + Stripe webhook).

The bot talks to its users in Russian on purpose (that's the audience); code, comments and docs are in English.

All user-facing texts are in [`bot/texts.py`](bot/texts.py) — edit them there, no other code needs to change.
UI choices made where the spec was silent are listed in [`docs/ui-decisions.md`](docs/ui-decisions.md).

## Setup

### 1. Bot

1. Create a bot with [@BotFather](https://t.me/BotFather) (`/newbot`), copy the token into `BOT_TOKEN`.
2. Optional: set the name, description and avatar in BotFather. Commands are set by the bot itself on start.

### 2. Private channel

1. Create a **private** channel with the videos.
2. Add the bot as an **administrator** with at least these rights:
   - **Invite users via link** (the bot creates its own invite link that only accepts join requests),
   - **Ban users** (to remove people whose access ended).
3. Get the channel id (starts with `-100…`, e.g. forward a channel post to [@userinfobot](https://t.me/userinfobot)
   or read it from the Bot API) and put it into `CHANNEL_ID`.

On start the bot creates an invite link with "approve new members" turned on and remembers it in the database.
That's the link it gives to buyers. Forwarding it doesn't help anyone: every join request is checked.

People who were in the channel before the bot: the bot doesn't know them and doesn't touch them.
Give them an end date with `/setend <id> <DD.MM.YYYY>` in the bot.

### 3. Payments

`PAYMENT_PROVIDER=stars` — Telegram Stars:

- set `STARS_PRICE` (price in Stars). Nothing else is needed, Stars don't use a provider token.
- The referral price is `STARS_PRICE` minus 10%, rounded.

`PAYMENT_PROVIDER=stripe` — card payment in CZK via Stripe Checkout:

1. `STRIPE_SECRET_KEY` — secret key from Stripe Dashboard → Developers → API keys (`sk_test_…` while testing).
2. Create a webhook endpoint in Stripe Dashboard → Developers → Webhooks:
   - URL: `https://<your-domain>/stripe/webhook` (the bot listens on port `8080`, path `WEBHOOK_PATH`;
     put HTTPS in front of it with Caddy/nginx, the compose file binds it to `127.0.0.1:8080`),
   - events: `checkout.session.completed`, `checkout.session.async_payment_succeeded`,
     `checkout.session.async_payment_failed`, `checkout.session.expired`.
3. Copy the endpoint's signing secret (`whsec_…`) into `STRIPE_WEBHOOK_SECRET`.

The price is `PRICE_CZK` (990), with the referral discount 891. Webhooks are checked by signature and
applied once per Checkout Session id. After paying, Stripe sends the user back to the bot (`?start=paid`).

Switching provider = change `PAYMENT_PROVIDER` (and its keys) and restart. Old orders keep working:
each payment is matched to the order it was created for.

## Environment variables

Copy `.env.example` to `.env` and fill it in.

| Variable | Required | Default | What |
|---|---|---|---|
| `BOT_TOKEN` | yes | | Token from BotFather |
| `CHANNEL_ID` | yes | | Private channel id (`-100…`) |
| `ADMIN_IDS` | yes | | Admin Telegram ids, comma separated |
| `LOG_CHAT_ID` | no | | Chat for error reports |
| `SUPPORT_USERNAME` | no | `kseniamoloz` | Support contact (without @), used in texts and buttons |
| `INSTAGRAM_USERNAME` | no | `kseniamolo` | Instagram shown in the welcome text |
| `PRIVACY_POLICY_URL` | no | | Privacy policy link on the "Информация" screen |
| `PAYMENT_PROVIDER` | yes | `stripe` | `stars` or `stripe` |
| `PRICE_CZK` | no | `990` | Price for Stripe, whole crowns |
| `STARS_PRICE` | for stars | | Price in Stars |
| `STRIPE_SECRET_KEY` | for stripe | | Stripe secret key |
| `STRIPE_WEBHOOK_SECRET` | for stripe | | Stripe webhook signing secret |
| `WEBHOOK_HOST` / `WEBHOOK_PORT` / `WEBHOOK_PATH` | no | `0.0.0.0` / `8080` / `/stripe/webhook` | Where the webhook server listens |
| `PAID_DAYS` / `GIFT_DAYS` | no | `30` / `7` | Access = paid + gift days |
| `REMIND_DAYS_BEFORE` | no | `3` | First reminder, days before the end |
| `REFERRAL_DISCOUNT_PERCENT` / `REFERRAL_BONUS_DAYS` | no | `10` / `7` | Referral rules |
| `TIMEZONE` | no | `Europe/Prague` | Dates shown to users, `/setend` days |
| `DATABASE_PATH` / `BACKUP_DIR` / `BACKUP_KEEP` | no | `data/bot.sqlite3` / `data/backups` / `14` | Storage and daily backups |
| `SCHEDULER_INTERVAL_SECONDS` | no | `300` | How often reminders/removals are checked |

## Run

```bash
cp .env.example .env   # fill it in
docker compose up -d --build
docker compose logs -f bot
```

The database and backups live in the `bot-data` volume. The container restarts by itself (`restart: unless-stopped`).

Without Docker (Python 3.12):

```bash
pip install -r requirements.txt
python -m bot
```

## Admin commands

Only for ids in `ADMIN_IDS`; for everyone else they don't exist.

| Command | What |
|---|---|
| `/admin` | Payments and revenue (7 / 30 days / all time), active users, who expires in the next 3 days |
| `/find @username` or `/find 123` | User card with quick "+7 / +30 / +37 days" and "revoke" buttons |
| `/grant 123 37` | Add days (from the current end date, or from today if access is over) |
| `/setend 123 31.12.2026` | Set the end date (access until 23:59 of that day). A past date = removed on the next scheduler pass |
| `/revoke 123` | Revoke access now and remove from the channel (asks for confirmation). Refund the money in Stripe/Telegram by hand |
| `/broadcast` | Message to all / active / expired users, with a preview and confirmation |

## Tests

Tests run fully offline: a fake Telegram session records every Bot API call, the Stripe webhook is
checked with real signatures, the Stripe SDK call goes to a recording HTTP client.

```bash
docker build --target test -t booty-mamy-bot-test .
docker run --rm booty-mamy-bot-test
```

What's covered:

- `tests/test_domain.py` — dates (37 days, 23.11 → 30.12), extension from the current end, expiry, reminders, prices,
  referral protections (no self-invite, no re-assigning, bonus once), payment idempotency.
- `tests/test_flows.py` — scenarios through the aiogram Dispatcher: `/start` → buy → Stars payment → success message →
  join request approved; stranger declined; profile active/inactive; expiry → ban + unban + message;
  repeat purchase extends; referral purchase 891 Kc and +7 days for the inviter; admin commands hidden from users;
  broadcast with confirmation; owner's texts compared word for word.
- `tests/test_stripe_webhook.py` — good/bad signature, redelivery, async payments, expired session.
- `tests/test_stripe_checkout.py` — the exact Checkout Session request (CZK, amount, metadata, idempotency key).

### Manual test before launch

1. Use a test bot token and a test channel. For Stripe use `sk_test_…` keys and the test card `4242 4242 4242 4242`.
   For Stars use a bot in the Telegram test environment (see [Bot Payments for Digital Goods](https://core.telegram.org/bots/payments-stars)).
2. `/start` → **Купить курс** → **Перейти к оплате** → pay → the bot sends "🥳 Доступ… оформлен" with the channel button.
3. Tap the channel button → "Request to join" → the bot approves it within seconds.
4. Send the same channel link to another account → its join request gets declined.
5. As admin: `/setend <your id> <yesterday>` → within `SCHEDULER_INTERVAL_SECONDS` you are removed from the channel,
   get the "доступ закончился" message, and the profile says "Не активен".
6. Buy again → the end date is counted from the previous end date.
7. Open the bot from another account via your referral link → the price is 891 Kc → after paying you get +7 days.

## License

[PolyForm Noncommercial 1.0.0](LICENSE). You can read, learn from and run the code for noncommercial use.
Commercial use needs a separate license, see the end of [LICENSE](LICENSE).
