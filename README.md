# Discord availability bot

[![CI](https://github.com/victorxfang/discord-availability-bot/actions/workflows/ci.yml/badge.svg)](https://github.com/victorxfang/discord-availability-bot/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
![discord.py 2.x](https://img.shields.io/badge/discord.py-2.x-5865F2)
![Docker](https://img.shields.io/badge/docker-ready-2496ED)
[![License: MIT](https://img.shields.io/badge/license-MIT-lightgrey)](LICENSE)

A daily board turns each player's earliest available time into a roster for a single Discord server. Players can change their choice through a dropdown or mark themselves out. The bot keeps started slots fixed so a later response cannot rewrite an earlier roster.

## Design

Python and discord.py handle interactions. The rules engine computes rosters on a 30-minute grid. SQLite keeps settings and board state across restarts. Docker Compose mounts the database directory outside the container. For a walkthrough of the design changes, see [free-from scheduling](docs/design-free-from.md).

## Try the rules locally

From the repository root on Windows, with Python 3.12 installed:

```powershell
python -m venv .venv
.venv/Scripts/pip install -r requirements-dev.txt
.venv/Scripts/python -m pytest -q
```

Example final line from the offline suite:

```text
93 passed, 1 warning in 1.36s
```

The warning came from discord.py importing Python's deprecated audioop module.

## Set up and use a board

1. Create an application in the Discord Developer Portal. Open **Bot** and generate a bot token.
2. Replace `<application-id>` in the invite URL and open it to authorize the application. The invite requests channel viewing, messages, embeds, history, message management and application commands.

   `https://discord.com/oauth2/authorize?client_id=<application-id>&scope=bot+applications.commands&permissions=2147576832`

3. On a Linux Docker host, place the project in a directory you control. From that directory, create `data/` and assign ownership to UID/GID 10001, the container user. Copy `.env.example` to `.env` on first setup, restrict its permissions to 600 and set `DISCORD_TOKEN`. The defaults for `DB_PATH` and `BOT_TZ` are `data/avail.db` and `America/Toronto`.
4. Start with `docker compose up -d`. Check `docker compose logs` for login and command synchronization.
5. With Manage Server permission, use `/avail channel` in the board channel. Set the start range with `/avail window 18:00 01:00` (at most 25 starts), the post time with `/avail post-time` and the required players with `/avail size`. Settings apply from the next daily post. Use `/avail post-now` for an immediate board.
6. Select **I'm free from** to join that time and later starts, or **Can't today** to withdraw.

## Troubleshooting and limits

- If SQLite cannot write on first boot, check the bind mount ownership. Commit `f907480` documents the fix for Docker creating a root-owned data folder.
- A failed Discord edit could leave the visible board stale. Commit `92df31f` added retries and regression coverage. A saved roster and a successfully delivered message are separate outcomes.
- The bot targets one server. A useful next check before deployment is to restart it against a private test board and confirm the controls still respond.
