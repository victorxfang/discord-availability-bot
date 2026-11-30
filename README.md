# Availability bot

A Discord bot that posts a daily availability board with a dropdown and a button. Design: `docs/design.md`.

## 1. Create the Discord application

1. Go to the Discord Developer Portal and create an application (already done: id `<application-id>`).
2. Under **Bot**, create the bot and copy its token (keep it secret).

## 2. Invite the bot

https://discord.com/oauth2/authorize?client_id=<application-id>&scope=bot+applications.commands&permissions=2147576832

Permissions requested:

- View Channel
- Send Messages
- Embed Links
- Read Message History
- Manage Messages
- Use Application Commands

## 3. Deploy

The project lives in `/opt/bots/availability` on the server.

1. SSH to the server and prepare the data folder and `.env`:

   ```
   ssh root@<server-ip>
   cd /opt/bots/availability
   mkdir -p data && chown 10001:10001 data   # the container runs as UID 10001
   [ -f .env ] || cp .env.example .env
   chmod 600 .env
   ```

   Create `data` before the first start. If it is missing, Docker creates it owned by root and the
   container crash-loops because it cannot write the database.

2. Set the token yourself:

   ```
   nano .env        # DISCORD_TOKEN=<your token>
   ```

3. Start it:

   ```
   docker compose up -d
   docker compose logs
   ```

   You should see "Logged in as" and the synced commands.

## 4. Use it

In the channel where the board should appear:

- `/avail channel` sets the board channel.
- `/avail window 18:00 01:00` sets the first and last start of the dropdown (every 30 minutes, at most 25 starts). Saved settings apply from the next daily post.
- `/avail post-time`, `/avail size` set the daily post time and the players needed.
- `/avail post-now` posts the board immediately.

Players use the board: the **I'm free from…** dropdown picks the time they are free from (they are in for every later start; pick again to change), and **Can't today** marks them out. Starts that have begun never change.

## Development

```
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt
.venv/Scripts/python -m pytest -q
```

Env vars: `DISCORD_TOKEN` (required), `DB_PATH` (default `data/avail.db`), `BOT_TZ` (default `America/Toronto`).
