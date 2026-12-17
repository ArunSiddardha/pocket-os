"""Teleprompter pages, drawn here so the reader only has to show them. Any text file in Pocket Files is a script."""
import functools
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, features

from . import files

PANEL = (800, 480)
BYTES = PANEL[0] * PANEL[1] // 8
SIZES = {"medium": 44, "large": 60, "huge": 80}
# How the reader stands, and the turn that brings the drawn page onto its panel.
TURNS = {"upright": 90, "sideways": 0, "upside-down": 270, "other-side": 180}
# "A few words at a time": each page holds several bands, and the reader shows one band at a time in the middle.
FEW = {"medium": 56, "large": 72, "huge": 92}
BANDS = {False: 4, True: 3}         # upright 200 pixels each, sideways 160
FEW_WORDS = 3
MAX_PAGES = 100         # they all sit in the reader's memory, 48 KB each
SIDE, FOOT = 22, 40
LATIN = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
# First and last letter of a script, and the bold font that joins it. Each also holds Latin letters.
JOINED = ((0x900, 0x97F, "Kohinoor.ttc"), (0x980, 0x9FF, "KohinoorBangla.ttc"), (0xC00, 0xC7F, "KohinoorTelugu.ttc"))
EVERY_SCRIPT = "/System/Library/Fonts/Supplemental/Arial Unicode.ttf"


class TooLong(Exception):
    pass


class NotJoined(Exception):
    """The script needs joined letters and this Mac cannot draw them now."""


def scripts() -> list:
    return [f for f in files.listing() if Path(f["name"]).suffix in (".txt", ".md") and f["size"]]


def text_of(path: Path) -> str:
    """The words to say: Markdown marks go, everything else stays."""
    t = path.read_bytes().decode("utf-8-sig", "replace").replace("\r\n", "\n")
    t = re.sub(r"^\s*(#+|[-*+]|>)\s+", "", t, flags=re.M)
    t = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", t)
    return re.sub(r"(\*\*|__|\*|`)(?=\S)(.+?)(?<=\S)\1", r"\2", t).strip()


def _wrap(paragraph: str, font, width: int) -> list:
    lines, line = [], ""
    for word in paragraph.split():
        while font.getlength(word) > width:     # longer than a whole line
            n = next(n for n in range(len(word), 0, -1) if n == 1 or font.getlength(word[:n] + "-") <= width)
            if line:
                lines.append(line)
                line = ""
            lines.append(word[:n] + "-")
            word = word[n:]
        longer = f"{line} {word}".strip()
        if font.getlength(longer) <= width:
            line = longer
        else:
            lines.append(line)
            line = word
    return lines + [line] if line else lines


@functools.lru_cache(maxsize=8)
def _layout(path: Path, mtime_ns: int, size: str, wide: bool) -> tuple:
    """Pages of lines. A page ends with a sentence where it can, so a turn never cuts a thought near the bottom."""
    text = text_of(path)
    font = _font(text, size)
    width, height = PANEL if wide else PANEL[::-1]
    room = (height - SIDE - FOOT) // _step(size)
    pages, page = [], []
    lines = []
    for p in re.split(r"\n\s*\n|\n", text):
        lines += _wrap(p, font, width - 2 * SIDE)
    for line in lines:
        if len(page) == room:
            cut = next((i for i in range(room, room - max(1, room // 3) - 1, -1) if re.search(r"[.?!।][\"'”’)]?$", page[i - 1])), room)
            pages.append(page[:cut])
            page = page[cut:]
        page.append(line)
    if page:
        pages.append(page)
    if len(pages) > MAX_PAGES:
        raise TooLong
    return tuple(tuple(p) for p in pages)


def _step(size: str) -> int:
    return round(SIZES[size] * 1.22)


@functools.lru_cache(maxsize=8)
def _few(path: Path, mtime_ns: int, size: str, wide: bool) -> tuple:
    """Pages of bands, each band a few words in one to three lines. A sentence end always ends a band."""
    text = text_of(path)
    font = _font(text, FEW[size])
    width, height = PANEL if wide else PANEL[::-1]
    room = height // BANDS[wide] // _few_step(size)
    bands, now = [], []
    fits = lambda ws: len(_wrap(" ".join(ws), font, width - 2 * SIDE)) <= room
    stops = lambda w: re.search(r"[.?!,;:।][\"'”’)]?$", w)
    for p in re.split(r"\n\s*\n|\n", text):
        every = p.split()
        for i, word in enumerate(every):
            if now and not fits([*now, word]):
                bands.append(now)
                now = []
            now.append(word)
            last = every[i + 1:i + 2]       # a single word left over joins this band when it fits
            if len(now) == FEW_WORDS and last and (stops(last[0]) or i + 2 == len(every)) and not stops(word) and fits([*now, *last]):
                continue
            if len(now) >= FEW_WORDS or stops(word):
                bands.append(now)
                now = []
        if now:
            bands.append(now)
            now = []
    n = BANDS[wide]
    pages = [tuple(" ".join(b) for b in bands[i:i + n]) for i in range(0, len(bands), n)]
    if len(pages) > MAX_PAGES:
        raise TooLong
    return tuple(pages)


def _few_step(size: str) -> int:
    return round(FEW[size] * 1.08)


def _font(text: str, size):
    size = SIZES.get(size, size)
    latin = all(ord(c) < 0x370 or 0x2000 <= ord(c) < 0x2200 for c in text)
    if not latin and not features.check("raqm") and any(0x590 <= ord(c) < 0x1100 for c in text):
        raise NotJoined
    for first, last, name in JOINED:
        if any(first <= ord(c) <= last for c in text if c not in "\u0964\u0965"):
            return ImageFont.truetype("/System/Library/Fonts/" + name, round(size * 0.92), index=3)
    return ImageFont.truetype(LATIN if latin else EVERY_SCRIPT, size)


def pages(path: Path, size: str, stand: str, few: bool = False) -> tuple:
    """Every page as its lines, or as its bands with `few`."""
    return (_few if few else _layout)(path, path.stat().st_mtime_ns, size, stand in ("sideways", "other-side"))


def place(size: str) -> dict:
    """Where the first line starts and how far apart lines are, for the reader's marker."""
    return {"top": SIDE // 2, "step": _step(size)}


def _draw_few(d, bands: tuple, size: str, text: str, width: int, height: int) -> None:
    for i, words in enumerate(bands):
        px = FEW[size]
        font = _font(text, px)
        lines = _wrap(words, font, width - 2 * SIDE)
        while len(lines) * round(px * 1.08) > height and px > 24:       # one very long word
            px -= 4
            font = _font(text, px)
            lines = _wrap(words, font, width - 2 * SIDE)
        step = round(px * 1.08)
        bold = max(1, px // 40) if font.path == EVERY_SCRIPT else 0
        top = i * height + (height - len(lines) * step) // 2
        for k, line in enumerate(lines):
            d.text((width // 2, top + k * step + round(px * 0.84)), line, font=font, fill=0, anchor="ms", stroke_width=bold, stroke_fill=0)


def picture(path: Path, size: str, stand: str, mirror: bool, number: int, few: bool = False) -> bytes | None:
    """One page in the panel's own order: 100 bytes a row, the highest bit first, 1 for white."""
    every = pages(path, size, stand, few)
    if not 0 <= number < len(every):
        return None
    wide = stand in ("sideways", "other-side")
    img = Image.new("L", PANEL if wide else PANEL[::-1], 255)
    d = ImageDraw.Draw(img)
    if few:
        _draw_few(d, every[number], size, text_of(path), img.width, img.height // BANDS[wide])
        return _panel(img, stand, mirror)
    font = _font(text_of(path), size)
    bold = max(1, SIZES[size] // 40) if font.path == EVERY_SCRIPT else 0       # that font has no bold of its own
    for i, line in enumerate(every[number]):
        d.text((SIDE, SIDE // 2 + i * _step(size) + round(SIZES[size] * 0.92)), line, font=font, fill=0, anchor="ls", stroke_width=bold, stroke_fill=0)
    d.text((img.width - SIDE, img.height - 10), f"{number + 1} of {len(every)}", font=ImageFont.truetype(LATIN, 22), fill=0, anchor="rs")
    return _panel(img, stand, mirror)


def _panel(img, stand: str, mirror: bool) -> bytes:
    if mirror:
        img = img.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    return img.rotate(TURNS[stand], expand=True).point(lambda v: 255 if v > 127 else 0).convert("1").tobytes()
