"""Fill a channel with test content through the Bot API (the bot's own token, no user accounts).

    python tools/seed_channel.py --dry-run          # build media, print the plan, send nothing
    python tools/seed_channel.py                    # post everything that isn't posted yet
    python tools/seed_channel.py --env-file path    # BOT_TOKEN and CHANNEL_ID from another file

What it does, in order:
1. channel avatar (bot/assets/avatar_channel.jpg) and description (seed/posts.yaml);
2. the navigation post with all hashtags, pinned;
3. 20 workouts from seed/complexes.yaml as short placeholder videos with a breakdown in the caption,
   each one followed by the next four posts from seed/posts.yaml (texts, brand cards, polls).

It's safe to run again: every sent post is written to seed/state/<channel id>.json right away,
and posts that are already there are skipped. Add new posts to the END of posts.yaml - post ids
are their positions. Needs ffmpeg for the videos. The bot must be an admin of the channel
with "post messages", "pin messages" and "change channel info".
"""

from __future__ import annotations

import argparse
import asyncio
import html
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402
from aiogram import Bot  # noqa: E402
from aiogram.client.default import DefaultBotProperties  # noqa: E402
from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError, TelegramRetryAfter  # noqa: E402
from aiogram.types import FSInputFile, LinkPreviewOptions  # noqa: E402

from bot import branding  # noqa: E402
from bot.app import scrub  # noqa: E402

SEED = ROOT / "seed"
BUILD = SEED / "build"
STATE_DIR = SEED / "state"
DEFAULT_ENV = Path.home() / ".config" / "booty-mamy-bot" / "bot.env"
VIDEO_SECONDS = 12
POSTS_AFTER_EACH_COMPLEX = 4
ZONE_TAGS = [  # word in the workout title -> hashtag
    ("ягодиц", "#ягодицы"), ("пресс", "#пресс"), ("осанк", "#осанка"),
    ("мобильност", "#мобильность"), ("всё тело", "#всётело"), ("всё лучшее", "#всётело"), ("гиря", "#всётело"),
]


@dataclass
class Post:
    id: str
    kind: str  # text | card | poll | video
    text: str = ""
    media: Path | None = None
    thumb: Path | None = None
    options: list[str] = field(default_factory=list)
    pin: bool = False


# --- content -----------------------------------------------------------------------------------

def zone_tags(title: str) -> list[str]:
    low = title.lower()
    tags: list[str] = []
    for word, tag in ZONE_TAGS:
        if word in low and tag not in tags:
            tags.append(tag)
    return tags


def complex_caption(number: int, total: int, spec: dict, rest: str) -> str:
    lines = [f"<b>Комплекс {number}/{total} · {html.escape(spec['title'])}</b>", html.escape(spec["intro"]), "",
             f"⏱ {html.escape(spec['rounds'])}", ""]
    for i, ex in enumerate(spec["exercises"], start=1):
        name, reps, how = ex[0], ex[1], ", ".join(ex[2:])
        lines.append(f"{i}. <b>{html.escape(name)}</b> — {html.escape(reps)}")
        lines.append(f"<i>{html.escape(how)}</i>")
    lines += ["", html.escape(rest), "", " ".join([f"#комплекс{number}", *zone_tags(spec["title"])])]
    return "\n".join(lines)


def load_content() -> tuple[dict, dict]:
    # The support contact is not in the repo, it comes from the same .env the bot uses
    support = os.environ.get("SUPPORT_USERNAME") or "support"
    posts = yaml.safe_load((SEED / "posts.yaml").read_text(encoding="utf-8").replace("{support}", support))
    with open(SEED / "complexes.yaml", encoding="utf-8") as f:
        complexes = yaml.safe_load(f)
    return posts, complexes


def build_plan(build_media: bool = True, rebuild: bool = False) -> tuple[list[Post], str]:
    """The full list of posts in sending order, plus the channel description."""
    posts_doc, complexes_doc = load_content()
    complexes = complexes_doc["complexes"]
    if build_media:
        BUILD.mkdir(parents=True, exist_ok=True)
    total = len(complexes)

    nav = Post(id="nav", kind="text", text=posts_doc["navigation"].strip(), pin=True)
    others: list[Post] = []
    for i, spec in enumerate(posts_doc["posts"], start=1):
        post = Post(id=f"post-{i:03d}", kind=spec["kind"], text=(spec.get("text") or "").strip())
        if spec["kind"] == "poll":
            post.text = spec["question"]
            post.options = list(spec["options"])
        elif spec["kind"] == "card":
            post.media = BUILD / f"card-{i:03d}.jpg"
            if build_media and (rebuild or not post.media.exists()):
                post.media.write_bytes(branding.make_post_card(spec["tag"], spec["title"], spec["points"]))
        others.append(post)

    plan = [nav]
    for n, spec in enumerate(complexes, start=1):
        video = Post(id=f"complex-{n:02d}", kind="video", text=complex_caption(n, total, spec, complexes_doc["rest"]),
                     media=BUILD / f"complex-{n:02d}.mp4", thumb=BUILD / f"complex-{n:02d}-thumb.jpg")
        if build_media and (rebuild or not video.media.exists()):
            build_video(n, total, spec, video.media, video.thumb)
        plan.append(video)
        plan += others[(n - 1) * POSTS_AFTER_EACH_COMPLEX: n * POSTS_AFTER_EACH_COMPLEX]
    plan += others[total * POSTS_AFTER_EACH_COMPLEX:]
    return plan, " ".join(posts_doc["channel_description"].split())


def build_video(number: int, total: int, spec: dict, out: Path, thumb: Path) -> None:
    """A 12 s vertical placeholder: the workout card with a progress bar filling up. H.264 + AAC, faststart."""
    if shutil.which("ffmpeg") is None:
        raise SystemExit("ffmpeg is needed to build the workout videos (brew install ffmpeg)")
    BUILD.mkdir(parents=True, exist_ok=True)
    exercises = [(ex[0], ex[1]) for ex in spec["exercises"]]
    frame = branding.make_complex_frame(number, total, spec["zone"], spec["rounds"], exercises)
    frame_path = BUILD / f"complex-{number:02d}.png"
    frame.save(frame_path)
    frame.convert("RGB").resize((180, 320)).save(thumb, "JPEG", quality=85)

    x, y, w, h = branding.COMPLEX_PROGRESS_BOX
    track, bar = "0x3a2e37", "0xf3c6d3"
    graph = (
        f"[2:v][3:v]overlay=x='-w+w*t/{VIDEO_SECONDS}':y=0:eval=frame[progress];"
        f"[0:v][progress]overlay={x}:{y},format=yuv420p[v]"
    )
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-loop", "1", "-framerate", "24", "-i", str(frame_path),
        "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
        "-f", "lavfi", "-i", f"color=c={track}:s={w}x{h}:r=24",
        "-f", "lavfi", "-i", f"color=c={bar}:s={w}x{h}:r=24",
        "-filter_complex", graph, "-map", "[v]", "-map", "1:a",
        "-t", str(VIDEO_SECONDS), "-c:v", "libx264", "-preset", "medium", "-crf", "30", "-tune", "stillimage",
        "-profile:v", "high", "-r", "24", "-c:a", "aac", "-b:a", "32k", "-movflags", "+faststart", str(out),
    ]
    subprocess.run(cmd, check=True)


# --- sending -----------------------------------------------------------------------------------

def read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if path.exists():
        for line in path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip('"').strip("'")
    for key in ("BOT_TOKEN", "CHANNEL_ID"):
        if os.environ.get(key):
            values[key] = os.environ[key]
    return values


class State:
    def __init__(self, path: Path):
        self.path = path
        self.data = json.loads(path.read_text()) if path.exists() else {"posts": {}}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1))
        tmp.replace(self.path)  # never leave a half-written file behind

    @property
    def posts(self) -> dict[str, list[int]]:
        return self.data["posts"]


async def call(make, what: str, token: str):
    """One Bot API call with flood-wait handling. make() builds a fresh coroutine on every try."""
    for attempt in range(6):
        try:
            return await make()
        except TelegramRetryAfter as exc:
            print(f"  flood control on {what}: waiting {exc.retry_after} s")
            await asyncio.sleep(exc.retry_after + 1)
        except TelegramNetworkError as exc:
            print(f"  network error on {what} ({scrub(str(exc), token)}), retrying")
            await asyncio.sleep(5 * (attempt + 1))
    raise RuntimeError(f"gave up on {what}")


async def send_post(bot: Bot, chat_id: int, post: Post, token: str) -> list[int]:
    quiet = dict(disable_notification=True)
    if post.kind == "text":
        msg = await call(lambda: bot.send_message(chat_id, post.text, link_preview_options=LinkPreviewOptions(is_disabled=True),
                                                  **quiet), post.id, token)
    elif post.kind == "card":
        msg = await call(lambda: bot.send_photo(chat_id, FSInputFile(post.media), caption=post.text, **quiet),
                         post.id, token)
    elif post.kind == "video":
        msg = await call(lambda: bot.send_video(
            chat_id, FSInputFile(post.media), caption=post.text, duration=VIDEO_SECONDS, width=720, height=1280,
            thumbnail=FSInputFile(post.thumb), supports_streaming=True, **quiet), post.id, token)
    elif post.kind == "poll":
        msg = await call(lambda: bot.send_poll(chat_id, post.text, post.options, is_anonymous=True, **quiet),
                         post.id, token)
    else:
        raise ValueError(f"unknown post kind {post.kind!r}")
    return [msg.message_id]


async def setup_channel(bot: Bot, chat_id: int, description: str, state: State, token: str) -> None:
    if not state.data.get("channel_photo"):
        await call(lambda: bot.set_chat_photo(chat_id, FSInputFile(branding.ASSETS / "avatar_channel.jpg")),
                   "channel photo", token)
        state.data["channel_photo"] = True
        state.save()
        print("channel avatar set")
    if state.data.get("channel_description") != description:
        try:
            await call(lambda: bot.set_chat_description(chat_id, description), "channel description", token)
        except TelegramBadRequest as exc:
            if "not modified" not in exc.message:
                raise
        state.data["channel_description"] = description
        state.save()
        print("channel description set")


async def run(args: argparse.Namespace) -> int:
    plan, description = build_plan(build_media=not args.no_media, rebuild=args.rebuild)
    if args.dry_run:
        for post in plan:
            size = f"{post.media.stat().st_size // 1024} KB" if post.media and post.media.exists() else ""
            first = re.sub(r"<[^>]+>", "", post.text).split("\n", 1)[0][:60]
            print(f"{post.id:12} {post.kind:6} {len(post.text):5} chars {size:>7}  {first}")
        print(f"\n{len(plan)} posts planned, channel description {len(description)} chars. Nothing was sent (--dry-run).")
        return 0

    env = read_env(Path(args.env_file).expanduser())
    token, channel = env.get("BOT_TOKEN"), env.get("CHANNEL_ID")
    if not token or not channel:
        print(f"BOT_TOKEN and CHANNEL_ID are needed (env vars or {args.env_file})")
        return 2
    chat_id = int(channel)
    state = State(STATE_DIR / f"{chat_id}.json")
    bot = Bot(token, default=DefaultBotProperties(parse_mode="HTML"))
    try:
        chat = await bot.get_chat(chat_id)
        print(f"channel: {chat.title}")
        await setup_channel(bot, chat_id, description, state, token)

        todo = [p for p in plan if p.id not in state.posts]
        print(f"{len(plan) - len(todo)} already posted, {len(todo)} to go")
        for i, post in enumerate(todo, start=1):
            ids = await send_post(bot, chat_id, post, token)
            state.posts[post.id] = ids
            state.save()
            print(f"[{i}/{len(todo)}] {post.id} -> message {ids[0]}")
            if post.pin and not state.data.get("pinned"):
                await call(lambda: bot.pin_chat_message(chat_id, ids[0], disable_notification=True), "pin", token)
                state.data["pinned"] = ids[0]
                state.save()
                print(f"  pinned message {ids[0]}")
            await asyncio.sleep(args.delay)

        nav_id = state.posts.get("nav", [None])[0]
        if nav_id and not state.data.get("pinned"):
            await call(lambda: bot.pin_chat_message(chat_id, nav_id, disable_notification=True), "pin", token)
            state.data["pinned"] = nav_id
            state.save()

        all_ids = sorted(i for ids in state.posts.values() for i in ids)
        missing = [p.id for p in plan if p.id not in state.posts]
        print(f"\ndone: {len(all_ids)} messages in the channel from this script "
              f"(ids {all_ids[0] if all_ids else '-'}..{all_ids[-1] if all_ids else '-'}), "
              f"pinned {state.data.get('pinned')}, not posted: {missing or 'none'}")
        return 0 if not missing else 1
    except Exception as exc:  # keep the token out of whatever gets printed
        print(f"error: {scrub(f'{type(exc).__name__}: {exc}', token)}")
        return 1
    finally:
        await bot.session.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Fill the Booty Mamy test channel with posts.")
    parser.add_argument("--dry-run", action="store_true", help="build media and print the plan, send nothing")
    parser.add_argument("--no-media", action="store_true", help="with --dry-run: don't build pictures and videos")
    parser.add_argument("--rebuild", action="store_true", help="draw pictures and videos again even if they exist")
    parser.add_argument("--env-file", default=str(DEFAULT_ENV), help=f"file with BOT_TOKEN and CHANNEL_ID ({DEFAULT_ENV})")
    parser.add_argument("--delay", type=float, default=3.5, help="seconds between posts (Telegram limits channels)")
    args = parser.parse_args()
    sys.exit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
