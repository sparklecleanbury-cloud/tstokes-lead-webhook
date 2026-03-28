# Tstokes Digital — Meta Lead Webhook

24/7 serverless webhook deployed on Vercel.
Receives Meta Instant Form leads in real time and routes them to:
- The correct **GoHighLevel pipeline**
- The correct **Telegram group**

## Environment Variables (set in Vercel dashboard)

| Variable | Value |
|---|---|
| `META_TOKEN` | Meta System User Token |
| `GHL_API` | GoHighLevel Private Integration Token |
| `GHL_LOCATION_ID` | GHL Location ID |
| `META_VERIFY_TOKEN` | `tstokes_webhook_2026` |
| `TG_SAFARI_BOT` | Kenya Safari Telegram bot token |
| `TG_SAFARI_CHAT` | Kenya Safari Telegram chat ID |
| `TG_OMEGA_BOT` | Omega Driveways Telegram bot token |
| `TG_OMEGA_CHAT` | Omega Driveways Telegram chat ID |
| `TG_TSTOKES_BOT` | T-Stokes Digital Telegram bot token |
| `TG_TSTOKES_CHAT` | T-Stokes Digital Telegram chat ID |

## Webhook URL (after deployment)

```
https://tstokes-lead-webhook.vercel.app/api/webhook
```

## Meta Webhook Setup

1. Go to Meta Developer App → Webhooks → Subscribe to `leadgen` field
2. Callback URL: `https://tstokes-lead-webhook.vercel.app/api/webhook`
3. Verify Token: `tstokes_webhook_2026`
4. Subscribe the app to the Kenya Safari Booking page

## Adding New Clients

Edit `api/webhook.py` → `CLIENT_MAP` dict:
- Add the Meta Form ID as the key
- Add client name, GHL pipeline ID, stage ID, tags, deal value
- Add Telegram credentials to `TELEGRAM_CLIENTS`
