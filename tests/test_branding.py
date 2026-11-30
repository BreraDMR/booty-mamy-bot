"""The pictures the bot draws: profile card for both statuses, brand assets on disk."""

from __future__ import annotations

import io

import pytest
from PIL import Image

from bot import branding
from bot.branding import ProfileCard, render_profile_card


def jpeg(data: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(data))
    assert img.format == "JPEG"
    return img


@pytest.mark.parametrize(
    "card",
    [
        ProfileCard(active=True, start="23.11.2026", end="30.12.2026", days_left="35 дней"),
        ProfileCard(active=True, start="23.11.2026", end="30.12.2026", days_left="1 день"),
        ProfileCard(active=False),
        ProfileCard(active=False, ended="22.11.2026"),
    ],
)
def test_profile_card_is_drawn_at_full_size(card):
    img = jpeg(render_profile_card(card))
    assert img.size == branding.PROFILE_SIZE == (1080, 1080)
    # Not a blank canvas: the card and the text are there
    assert len(set(img.convert("L").resize((64, 64)).get_flattened_data())) > 20


def test_active_and_inactive_cards_look_different():
    active = jpeg(render_profile_card(ProfileCard(True, "23.11.2026", "30.12.2026", "35 дней"))).convert("RGB")
    inactive = jpeg(render_profile_card(ProfileCard(False, ended="22.11.2026"))).convert("RGB")
    # The green "Активен" pill exists only on the active card
    def greenish(img):
        return sum(1 for r, g, b in img.resize((270, 270)).get_flattened_data() if g > 180 and r < 200 and b < 150)
    assert greenish(active) > 0 and greenish(inactive) == 0


@pytest.mark.parametrize("name,size", [
    ("avatar_bot.jpg", (640, 640)), ("avatar_channel.jpg", (640, 640)),
    ("welcome.jpg", (1280, 720)), ("buy.jpg", (1280, 720)),
])
def test_committed_brand_assets(name, size):
    path = branding.ASSETS / name
    assert path.exists(), f"run python tools/make_assets.py ({name} is missing)"
    assert Image.open(path).size == size


def test_font_and_its_license_are_in_the_repo():
    assert branding.FONT_PATH.exists()
    assert "SIL Open Font License" in (branding.FONT_PATH.parent / "OFL.txt").read_text()
