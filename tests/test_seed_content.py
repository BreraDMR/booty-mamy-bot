"""The test channel content (seed/*.yaml) fits Telegram limits and the navigation post covers every hashtag."""

from __future__ import annotations

import importlib.util
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("seed_channel", ROOT / "tools" / "seed_channel.py")
seed = importlib.util.module_from_spec(spec)
sys.modules["seed_channel"] = seed  # dataclasses look the module up while the class is being made
spec.loader.exec_module(seed)

PLAN, DESCRIPTION = seed.build_plan(build_media=False)


class TagCheck(HTMLParser):
    """Only <b> and <i>, every tag closed - otherwise Telegram rejects the message."""

    def __init__(self):
        super().__init__()
        self.stack: list[str] = []

    def handle_starttag(self, tag, attrs):
        assert tag in ("b", "i"), tag
        self.stack.append(tag)

    def handle_endtag(self, tag):
        assert self.stack and self.stack.pop() == tag, tag


def visible(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text)


def test_about_a_hundred_posts_navigation_first_and_pinned():
    assert 95 <= len(PLAN) <= 110
    assert PLAN[0].id == "nav" and PLAN[0].pin
    assert sum(p.pin for p in PLAN) == 1
    assert len({p.id for p in PLAN}) == len(PLAN), "ids must be unique, the state file relies on them"
    videos = [p for p in PLAN if p.kind == "video"]
    assert [p.id for p in videos] == [f"complex-{n:02d}" for n in range(1, 21)]
    assert sum(p.kind == "poll" for p in PLAN) >= 2 and sum(p.kind == "card" for p in PLAN) >= 3


@pytest.mark.parametrize("post", PLAN, ids=lambda p: p.id)
def test_post_fits_telegram_limits(post):
    if post.kind == "poll":
        assert 1 <= len(post.text) <= 300 and 2 <= len(post.options) <= 10
        assert all(1 <= len(o) <= 100 for o in post.options)
        return
    limit = 4096 if post.kind == "text" else 1024  # captions are shorter
    assert 0 < len(visible(post.text)) <= limit
    checker = TagCheck()
    checker.feed(post.text)
    assert not checker.stack


def test_every_hashtag_is_in_the_navigation_post():
    nav = PLAN[0].text
    used = {tag for p in PLAN[1:] for tag in re.findall(r"#\w+", p.text)}
    listed = set(re.findall(r"#\w+", nav))
    assert used <= listed, used - listed
    assert {f"#комплекс{n}" for n in range(1, 21)} <= listed


def test_workout_caption_lists_exercises_and_tags():
    first = next(p for p in PLAN if p.id == "complex-01")
    assert first.text.startswith("<b>Комплекс 1/20 · Ягодицы: база</b>")
    assert "1. <b>Ягодичный мостик</b> — 15 повторов" in first.text
    assert first.text.rstrip().endswith("#комплекс1 #ягодицы")


def test_channel_description_says_it_is_a_test_and_fits():
    assert "Тестовый канал" in DESCRIPTION and len(DESCRIPTION) <= 255
