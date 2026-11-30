"""The brand pictures on disk and the font they are drawn with."""

from __future__ import annotations

import pytest
from PIL import Image

from bot import branding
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
