# Telegram Bot Setup (BotFather)

## 1. Create the bot

1. Open Telegram, search for **@BotFather**, and start a chat with it.
2. Send `/newbot`.
3. Give it a display name (e.g. `AI Accountant`).
4. Give it a username ending in `bot` (e.g. `karbon_ai_accountant_bot`) — this must be globally unique on Telegram, so you may need to try a few.
5. BotFather replies with a message containing your bot token, which looks like:
   ```
   7123456789:AAHdqTcvS1jrEMEfQ5hirN3DJQ9mKjK5Gxs
   ```
   This is a secret — treat it like a password.

## 2. Put the token in `.env`

```powershell
notepad .env
```
Set:
```
TELEGRAM_BOT_TOKEN=7123456789:AAHdqTcvS1jrEMEfQ5hirN3DJQ9mKjK5Gxs
```
(using your own real token, not this example).

## 3. (Optional but recommended) Find your own Telegram user ID, to restrict access

1. Search for **@userinfobot** on Telegram, start a chat, send any message.
2. It replies with your numeric user ID, e.g. `987654321`.
3. In `.env`:
   ```
   TELEGRAM_ALLOWED_USER_IDS=987654321
   ```
   Add more IDs comma-separated if other people (e.g. the recruiter watching your demo) should also be able to use it. Leave this blank to allow anyone who finds the bot — fine for local testing, but set it before sharing the bot link publicly.

## 4. Optional BotFather niceties (not required to function)

- `/setdescription` — a short description shown on the bot's profile.
- `/setcommands` — register the `/start` command so it autocompletes:
  ```
  start - Show what I can help with
  ```

## 5. Test it

See the main setup instructions for running the bot locally (polling mode — no public URL needed for this). Webhook mode (a public HTTPS URL, used for actual deployment) comes in Phase 10.
