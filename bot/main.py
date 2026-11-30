"""Entry point: reads DISCORD_TOKEN from the environment (or .env) and runs the bot."""
import logging
import os
import sys


def _load_env_file(path: str = ".env") -> None:
    """Tiny .env reader: KEY=VALUE lines; real environment variables win."""
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                os.environ.setdefault(key.strip(), value.strip().strip("'\""))
    except FileNotFoundError:
        pass


def main() -> int:
    _load_env_file()
    token = os.environ.get("DISCORD_TOKEN", "").strip()
    if not token:
        print(
            "DISCORD_TOKEN is not set. Put DISCORD_TOKEN=... in .env or the environment.",
            file=sys.stderr,
        )
        return 1
    from bot.app import make_bot

    logging.basicConfig(level=logging.INFO, stream=sys.stdout)
    make_bot().run(token, log_handler=None)
    return 0


if __name__ == "__main__":
    sys.exit(main())
