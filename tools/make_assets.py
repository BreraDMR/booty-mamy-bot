"""Draw the static brand pictures into bot/assets/. Run after changing bot/branding.py:

    python tools/make_assets.py

The results are committed, so the bot and the Docker image don't need to draw them on start.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bot import branding  # noqa: E402

ASSETS = {
    "avatar_bot.jpg": lambda: branding.make_avatar("bot"),
    "avatar_channel.jpg": lambda: branding.make_avatar("channel"),
    "welcome.jpg": branding.make_welcome_banner,
    "buy.jpg": branding.make_buy_cover,
}


def main() -> None:
    for name, make in ASSETS.items():
        path = branding.ASSETS / name
        path.write_bytes(make())
        print(f"{path.relative_to(ROOT)}  {path.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
