"""Booty Mamy look: colours, fonts and the pictures the bot draws itself (Pillow).

Everything here is drawn by code, no photos. Static pictures (avatars, the welcome banner,
the "Купить курс" cover) are made once with `python tools/make_assets.py` and committed;
the profile card is drawn for every user on the fly.

Drawing happens on a canvas twice the final size and gets scaled down at the end,
that's the cheap way to get smooth edges out of Pillow.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import texts

ASSETS = Path(__file__).parent / "assets"
FONT_PATH = ASSETS / "fonts" / "Manrope-Variable.ttf"

# Picked from the owner's profile mock-up
BG = (0x1F, 0x17, 0x1F)
BG2 = (0x2A, 0x1F, 0x2A)
CARD = (0x33, 0x26, 0x2F)
LINE = (0x45, 0x35, 0x40)
BERRY = (0x7D, 0x35, 0x50)
BERRY2 = (0x8E, 0x3B, 0x55)
PLUM_BTN = (0x3A, 0x2E, 0x37)
PINK = (0xF3, 0xC6, 0xD3)
PINK_TEXT = (0xF5, 0xDB, 0xE3)
WHITE = (0xFF, 0xFF, 0xFF)
DARK = (0x2A, 0x1F, 0x2A)
GREEN_BG = (0x3D, 0x5A, 0x2E)
GREEN_TEXT = (0xA6, 0xE0, 0x7A)
OFF_BG = (0x4D, 0x2A, 0x36)
OFF_TEXT = (0xF3, 0xA0, 0xB5)

SCALE = 2  # supersampling factor


@lru_cache(maxsize=64)
def font(size: int, weight: int = 700) -> ImageFont.FreeTypeFont:
    """Manrope at a given pixel size and weight (200..800, it's a variable font)."""
    f = ImageFont.truetype(str(FONT_PATH), size)
    f.set_variation_by_axes([max(200, min(800, weight))])
    return f


class Canvas:
    """Draws in final-size coordinates on a SCALE-times bigger image."""

    def __init__(self, width: int, height: int, background: Image.Image | None = None):
        self.width, self.height = width, height
        s = SCALE
        self.img = background.resize((width * s, height * s)) if background else Image.new("RGB", (width * s, height * s), BG)
        self.draw = ImageDraw.Draw(self.img)

    # --- primitives -----------------------------------------------------------------------------

    def _f(self, size: int, weight: int) -> ImageFont.FreeTypeFont:
        return font(size * SCALE, weight)

    def text_width(self, text: str, size: int, weight: int = 700) -> float:
        return self._f(size, weight).getlength(text) / SCALE

    def text(self, x: float, y: float, text: str, size: int, weight: int = 700, fill=WHITE, anchor: str = "ls") -> None:
        s = SCALE
        self.draw.text((x * s, y * s), text, font=self._f(size, weight), fill=fill, anchor=anchor)

    def spaced(self, x: float, y: float, text: str, size: int, weight: int, fill, spacing: float, anchor_center=False) -> None:
        """Text with letter spacing (Pillow has none). x is the left edge, or the centre with anchor_center."""
        widths = [self.text_width(ch, size, weight) for ch in text]
        total = sum(widths) + spacing * (len(text) - 1)
        cur = x - total / 2 if anchor_center else x
        for ch, w in zip(text, widths):
            self.text(cur, y, ch, size, weight, fill)
            cur += w + spacing

    def rect(self, x: float, y: float, w: float, h: float, radius: float, fill, outline=None, width: float = 0) -> None:
        s = SCALE
        self.draw.rounded_rectangle(
            (x * s, y * s, (x + w) * s, (y + h) * s), radius=radius * s, fill=fill,
            outline=outline, width=int(width * s),
        )

    def line(self, points, fill, width: float) -> None:
        s = SCALE
        self.draw.line([(px * s, py * s) for px, py in points], fill=fill, width=int(width * s), joint="curve")

    def circle(self, cx: float, cy: float, r: float, fill=None, outline=None, width: float = 0) -> None:
        s = SCALE
        self.draw.ellipse(((cx - r) * s, (cy - r) * s, (cx + r) * s, (cy + r) * s), fill=fill, outline=outline,
                          width=int(width * s))

    def arc(self, cx: float, cy: float, r: float, start: float, end: float, fill, width: float,
            ry: float | None = None) -> None:
        s = SCALE
        ry = r if ry is None else ry
        self.draw.arc(((cx - r) * s, (cy - ry) * s, (cx + r) * s, (cy + ry) * s), start, end, fill=fill,
                      width=int(width * s))

    def pill(self, x: float, y: float, text: str, size: int, bg, fg, weight: int = 800, pad_x: float = 0,
             height: float = 0, anchor_right: bool = False) -> float:
        """Rounded label. y is the top edge. Returns its width."""
        pad_x = pad_x or size * 0.9
        height = height or size * 2.1
        w = self.text_width(text, size, weight) + pad_x * 2
        if anchor_right:
            x -= w
        self.rect(x, y, w, height, height / 2, bg)
        self.text(x + w / 2, y + height / 2, text, size, weight, fg, anchor="mm")
        return w

    def wrap(self, text: str, size: int, weight: int, max_width: float) -> list[str]:
        lines: list[str] = []
        for paragraph in text.split("\n"):
            cur = ""
            for word in paragraph.split(" "):
                probe = f"{cur} {word}".strip()
                if cur and self.text_width(probe, size, weight) > max_width:
                    lines.append(cur)
                    cur = word
                else:
                    cur = probe
            lines.append(cur)
        return lines

    # --- line icons -----------------------------------------------------------------------------

    def icon(self, name: str, cx: float, cy: float, size: float = 40, color=PINK, width: float = 3.2) -> None:
        """Simple outline icons in the spirit of the mock-up. size is the box side."""
        h = size / 2
        if name in ("calendar", "calendar_end"):
            top = cy - h * 0.72
            self.rect(cx - h * 0.85, top, h * 1.7, h * 1.6, h * 0.28, None, outline=color, width=width)
            self.line([(cx - h * 0.85, top + h * 0.5), (cx + h * 0.85, top + h * 0.5)], color, width)
            for dx in (-0.42, 0.42):
                self.line([(cx + h * dx, top - h * 0.22), (cx + h * dx, top + h * 0.18)], color, width)
            if name == "calendar_end":
                self.line([(cx - h * 0.35, cy + h * 0.32), (cx - h * 0.08, cy + h * 0.56), (cx + h * 0.42, cy + h * 0.05)],
                          color, width)
            else:
                for dx in (-0.4, 0.0, 0.4):
                    self.circle(cx + h * dx, cy + h * 0.32, width * 0.55, fill=color)
        elif name == "status":
            self.circle(cx, cy, h * 0.85, outline=color, width=width)
            self.line([(cx - h * 0.38, cy + h * 0.02), (cx - h * 0.08, cy + h * 0.32), (cx + h * 0.42, cy - h * 0.28)],
                      color, width)
        elif name == "hourglass":
            t, b = cy - h * 0.8, cy + h * 0.8
            self.line([(cx - h * 0.6, t), (cx + h * 0.6, t)], color, width)
            self.line([(cx - h * 0.6, b), (cx + h * 0.6, b)], color, width)
            self.line([(cx - h * 0.45, t), (cx + h * 0.45, b)], color, width)
            self.line([(cx + h * 0.45, t), (cx - h * 0.45, b)], color, width)
        elif name == "kettlebell":
            # round body, and a handle wider than the top of the body - otherwise it reads as a padlock
            self.circle(cx, cy + h * 0.3, h * 0.6, outline=color, width=width)
            self.arc(cx, cy - h * 0.48, h * 0.62, 180, 360, color, width, ry=h * 0.42)
            for side in (-1, 1):
                self.line([(cx + side * h * 0.62, cy - h * 0.48), (cx + side * h * 0.5, cy - h * 0.06)], color, width)
        elif name == "clock":
            self.circle(cx, cy, h * 0.85, outline=color, width=width)
            self.line([(cx, cy - h * 0.48), (cx, cy), (cx + h * 0.36, cy + h * 0.2)], color, width)
        elif name == "home":
            self.line([(cx - h * 0.8, cy - h * 0.05), (cx, cy - h * 0.8), (cx + h * 0.8, cy - h * 0.05)], color, width)
            self.line([(cx - h * 0.58, cy - h * 0.22), (cx - h * 0.58, cy + h * 0.75), (cx + h * 0.58, cy + h * 0.75),
                       (cx + h * 0.58, cy - h * 0.22)], color, width)
        elif name == "check":
            self.line([(cx - h * 0.55, cy + h * 0.02), (cx - h * 0.15, cy + h * 0.42), (cx + h * 0.6, cy - h * 0.4)],
                      color, width)
        elif name == "heart":
            self.arc(cx - h * 0.36, cy - h * 0.2, h * 0.38, 150, 360, color, width)
            self.arc(cx + h * 0.36, cy - h * 0.2, h * 0.38, 180, 30, color, width)
            self.line([(cx - h * 0.69, cy), (cx, cy + h * 0.72), (cx + h * 0.69, cy)], color, width)
        else:
            raise ValueError(f"unknown icon {name!r}")

    # --- output ---------------------------------------------------------------------------------

    def image(self) -> Image.Image:
        return self.img.resize((self.width, self.height), Image.LANCZOS)

    def jpeg(self, quality: int = 90) -> bytes:
        buf = io.BytesIO()
        self.image().save(buf, "JPEG", quality=quality, optimize=True, progressive=True)
        return buf.getvalue()


def background(width: int, height: int, glows: list[tuple[float, float, float, tuple, int]] | None = None) -> Image.Image:
    """Dark plum gradient with soft berry glows. glows: (x, y, radius as share of width, colour, alpha)."""
    small = 8  # glows are drawn tiny, blurred and scaled up - fast and smooth
    w, h = max(1, width // small), max(1, height // small)
    img = Image.new("RGB", (w, h), BG)
    px = ImageDraw.Draw(img)
    for row in range(h):
        k = row / max(1, h - 1)
        px.line([(0, row), (w, row)], fill=tuple(int(a + (b - a) * k) for a, b in zip(BG, BG2)))
    for gx, gy, gr, colour, alpha in glows or []:
        layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        r = gr * w
        ImageDraw.Draw(layer).ellipse((gx * w - r, gy * h - r, gx * w + r, gy * h + r), fill=(*colour, alpha))
        layer = layer.filter(ImageFilter.GaussianBlur(r * 0.6))
        img = Image.alpha_composite(img.convert("RGBA"), layer).convert("RGB")
    return img.resize((width, height), Image.BICUBIC)


# --- profile card (drawn per user) -------------------------------------------------------------

PROFILE_SIZE = (1080, 1080)


@dataclass
class ProfileCard:
    active: bool
    start: str | None = None  # dates already formatted as DD.MM.YYYY
    end: str | None = None
    days_left: str | None = None  # "35 дней"
    ended: str | None = None  # inactive and there was access before: when it ended


def render_profile_card(card: ProfileCard) -> bytes:
    """The "Мой профиль" screen as a picture, like the owner's mock-up. Returns JPEG bytes."""
    W, H = PROFILE_SIZE
    c = Canvas(W, H, background(W, H, [(0.92, 0.04, 0.45, BERRY2, 150), (0.0, 1.0, 0.35, BERRY, 70)]))
    m = 64

    c.pill(m, m, texts.CARD_BRAND, 26, PINK, DARK)
    c.text(m, 222, texts.CARD_TITLE, 76, 800, WHITE)

    top = 268
    c.rect(m, top, W - 2 * m, H - top - m, 40, CARD)
    c.text(m + 48, top + 72, texts.CARD_SECTION, 34, 700, PINK_TEXT)

    rows: list[tuple[str, str, str | tuple]] = []
    if card.active:
        rows = [
            ("calendar", texts.CARD_START, card.start or "—"),
            ("calendar_end", texts.CARD_END, card.end or "—"),
            ("status", texts.CARD_STATUS, ("pill", texts.CARD_ACTIVE, GREEN_BG, GREEN_TEXT)),
            ("hourglass", texts.CARD_LEFT, card.days_left or "—"),
            ("kettlebell", texts.CARD_COURSE, texts.CARD_COURSE_VALUE),
        ]
    else:
        rows = [("status", texts.CARD_STATUS, ("pill", texts.CARD_INACTIVE, OFF_BG, OFF_TEXT))]
        if card.ended:
            rows.append(("calendar_end", texts.CARD_ENDED, card.ended))
        rows.append(("kettlebell", texts.CARD_COURSE, texts.CARD_COURSE_VALUE))

    y = top + 118
    row_h = 118
    x_icon = m + 48 + 38
    x_text = m + 48 + 100
    for i, (icon, label, value) in enumerate(rows):
        cy = y + row_h / 2
        c.circle(x_icon, cy, 38, fill=PLUM_BTN)
        c.icon(icon, x_icon, cy, 38)
        c.text(x_text, cy - 10, label, 27, 500, PINK_TEXT)
        if isinstance(value, tuple):
            _, word, bg, fg = value
            c.pill(x_text, cy + 4, word, 26, bg, fg, height=46, pad_x=22)
        else:
            c.text(x_text, cy + 38, value, 40, 800, WHITE)
        if i < len(rows) - 1:
            c.line([(x_text, y + row_h), (W - m - 48, y + row_h)], LINE, 1.5)
        y += row_h

    if not card.active:
        # Fill the empty part of the card with the way back in
        box_y = y + 36
        box_h = H - m - 40 - box_y
        c.rect(m + 40, box_y, W - 2 * m - 80, box_h, 32, BERRY)
        lines = c.wrap(texts.CARD_INACTIVE_HINT, 34, 700, W - 2 * m - 80 - 96)
        ty = box_y + box_h / 2 - (len(lines) - 1) * 24
        for line in lines:
            c.text(W / 2, ty, line, 34, 700, WHITE, anchor="mm")
            ty += 48
    return c.jpeg()


# --- static pictures (tools/make_assets.py) ---------------------------------------------------

def make_avatar(kind: str = "bot") -> bytes:
    """640x640, readable when Telegram crops it to a circle."""
    S = 640
    c = Canvas(S, S, background(S, S, [(0.5, 0.42, 0.5, BERRY2, 170), (0.15, 0.95, 0.3, BERRY, 90)]))
    c.circle(S / 2, S / 2, 262, outline=(0x5A, 0x3A, 0x4A), width=3)
    if kind == "bot":
        c.text(S / 2, 300, "BM", 230, 800, PINK, anchor="mm")
        c.spaced(S / 2, 452, "BOOTY MAMY", 38, 800, WHITE, 6, anchor_center=True)
    else:
        c.icon("kettlebell", S / 2, 262, 190, PINK, 13)
        c.spaced(S / 2, 450, "BOOTY MAMY", 40, 800, WHITE, 6, anchor_center=True)
        c.text(S / 2, 500, "тренировки", 30, 600, PINK_TEXT, anchor="ms")
    return c.jpeg(92)


def _chips(c: Canvas, x: float, y: float, items: list[tuple[str, str]], size: int = 28, gap: float = 18) -> None:
    for icon, label in items:
        w = c.text_width(label, size, 700) + 104
        c.rect(x, y, w, 76, 38, PLUM_BTN)
        c.icon(icon, x + 42, y + 38, 30, PINK, 3)
        c.text(x + 72, y + 38, label, size, 700, PINK_TEXT, anchor="lm")
        x += w + gap


def make_welcome_banner() -> bytes:
    W, H = 1280, 720
    c = Canvas(W, H, background(W, H, [(0.88, 0.1, 0.42, BERRY2, 170), (0.05, 1.0, 0.3, BERRY, 90)]))
    c.pill(80, 84, "фитнес школа для мам", 28, PINK, DARK)
    c.text(74, 330, "Booty Mamy", 150, 800, WHITE)
    c.text(80, 410, "10 минут в день для живота, ягодиц и осанки", 38, 600, PINK_TEXT)
    _chips(c, 80, 540, [("kettlebell", "20 мини-комплексов"), ("clock", "по 10 минут"), ("home", "дома или в зале")])
    return c.jpeg()


def make_buy_cover() -> bytes:
    W, H = 1280, 720
    c = Canvas(W, H, background(W, H, [(0.1, 0.0, 0.4, BERRY2, 150), (1.0, 1.0, 0.35, BERRY, 110)]))
    c.pill(80, 76, "Курс Booty Mamy", 28, PINK, DARK)
    c.text(74, 250, "Твой курс", 112, 800, WHITE)
    stats = [("20", "мини-комплексов"), ("10", "минут в день"), ("37", "дней доступа")]
    x, w, gap = 80, 352, 32
    for number, label in stats:
        c.rect(x, 318, w, 236, 36, CARD)
        c.text(x + 40, 446, number, 110, 800, PINK)
        c.text(x + 42, 506, label, 32, 700, PINK_TEXT)
        x += w + gap
    c.text(80, 640, "ягодицы  ·  пресс  ·  осанка  ·  мобильность", 32, 600, PINK_TEXT)
    return c.jpeg()


def make_post_card(tag: str, title: str, lines: list[str]) -> bytes:
    """Square picture for a channel post: tag, big title, up to 4 points with checks."""
    S = 1080
    c = Canvas(S, S, background(S, S, [(0.95, 0.05, 0.45, BERRY2, 150), (0.0, 1.0, 0.35, BERRY, 80)]))
    m = 80
    c.pill(m, m, tag, 30, PINK, DARK)
    c.spaced(S - m - c.text_width("BOOTY MAMY", 26, 800) - 9 * 5, m + 41, "BOOTY MAMY", 26, 800, PINK, 5)
    title_lines = c.wrap(title, 84, 800, S - 2 * m)[:3]
    y = 270
    for line in title_lines:
        c.text(m, y, line, 84, 800, WHITE)
        y += 100
    y += 20
    # Shrink the points until they fit above the bottom margin
    for size in (40, 36, 32, 28):
        line_h = size * 1.3
        boxes = [c.wrap(point, size, 600, S - 2 * m - 150) for point in lines[:4]]
        heights = [64 + line_h * len(w) for w in boxes]
        if y + sum(heights) + 20 * (len(heights) - 1) <= S - m:
            break
    for wrapped, box_h in zip(boxes, heights):
        c.rect(m, y, S - 2 * m, box_h, 34, CARD)
        c.circle(m + 62, y + box_h / 2, 32, fill=PLUM_BTN)
        c.icon("check", m + 62, y + box_h / 2, 34, GREEN_TEXT, 4.5)
        ty = y + box_h / 2 - (len(wrapped) - 1) * line_h / 2
        for wl in wrapped:
            c.text(m + 120, ty, wl, size, 600, PINK_TEXT, anchor="lm")
            ty += line_h
        y += box_h + 20
    return c.jpeg()


def make_complex_frame(number: int, total: int, zone: str, subtitle: str, exercises: list[tuple[str, str]]) -> Image.Image:
    """First frame of a placeholder workout video, 720x1280 (vertical, like a phone video)."""
    W, H = 720, 1280
    c = Canvas(W, H, background(W, H, [(0.9, 0.05, 0.6, BERRY2, 170), (0.0, 0.95, 0.5, BERRY, 90)]))
    m = 56
    c.pill(m, m + 10, f"Комплекс {number}/{total}", 30, PINK, DARK)
    zone_lines = c.wrap(zone, 70, 800, W - 2 * m)
    y = 260
    for line in zone_lines[:2]:
        c.text(m, y, line, 70, 800, WHITE)
        y += 82
    c.text(m, y - 18, subtitle, 32, 600, PINK_TEXT)
    y += 30
    for i, (name, reps) in enumerate(exercises[:6], start=1):
        wrapped = c.wrap(name, 30, 700, W - 2 * m - 130)
        box_h = 70 + 38 * len(wrapped)
        c.rect(m, y, W - 2 * m, box_h, 28, CARD)
        c.circle(m + 46, y + box_h / 2, 26, fill=PLUM_BTN)
        c.text(m + 46, y + box_h / 2, str(i), 28, 800, PINK, anchor="mm")
        ty = y + 46
        for wl in wrapped:
            c.text(m + 92, ty, wl, 30, 700, WHITE)
            ty += 38
        c.text(m + 92, ty + 2, reps, 26, 600, PINK_TEXT)
        y += box_h + 14
    c.pill(m, H - 196, "видео-заглушка для теста", 28, PINK, DARK, height=60)
    # the progress bar track; ffmpeg draws the moving part on top
    c.rect(m, H - 104, W - 2 * m, 14, 7, PLUM_BTN)
    return c.image()


# Where the progress bar sits on the complex frame, for ffmpeg (x, y, width, height)
COMPLEX_PROGRESS_BOX = (56, 1280 - 104, 720 - 2 * 56, 14)
