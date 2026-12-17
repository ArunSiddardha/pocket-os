"""Turns Markdown and chat text into plain text the reader's fonts can draw."""
import datetime as dt
import re
import unicodedata

SWAP = {"→": "->", "←": "<-", "⇒": "=>", "✓": "yes", "✔": "yes", "✅": "yes",
        "❌": "no", "✗": "no", " ": " ", "​": "", "️": "", "•": "-", "●": "-",
        "─": "-", "│": "|"}


def plain(text: str) -> str:
    t = (text or "").replace("\r\n", "\n").replace("\t", "  ")
    t = re.sub(r"^```.*$", "", t, flags=re.M)
    t = re.sub(r"^[ ]*\|?[ :|-]*-{3,}[ :|-]*\|?[ ]*$", "", t, flags=re.M)      # table rules and dividers
    t = re.sub(r"^[ ]*\|(.+)\|[ ]*$", lambda m: "; ".join(c.strip() for c in m[1].split("|") if c.strip()), t, flags=re.M)
    t = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"[image: \1]", t)
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"^#{1,6}[ ]+", "", t, flags=re.M)
    t = re.sub(r"^([ ]*)[*+][ ]+", r"\1- ", t, flags=re.M)
    t = re.sub(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1", r"\2", t)
    t = re.sub(r"(?<![\w*])\*(?=\S)([^*\n]+?)(?<=\S)\*(?![\w*])", r"\1", t)
    t = re.sub(r"`([^`\n]+)`", r"\1", t)
    out = []
    for ch in t:
        ch = SWAP.get(ch, ch)
        if len(ch) == 1 and ch != "\n" and (ord(ch) > 0xFFFF or unicodedata.category(ch) in ("Cc", "Cf", "So", "Cs", "Co", "Cn")):
            continue
        out.append(ch)
    t = re.sub(r"[ ]+\n", "\n", "".join(out))
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def clip(text: str, limit: int) -> str:
    """Cut at a word so the result, including the dots, is at most `limit` characters."""
    t = re.sub(r"\s+", " ", text or "").strip()
    if len(t) <= limit:
        return t
    cut = t[:limit - 3]
    space = cut.rfind(" ")
    return (cut[:space] if space > limit // 2 else cut).rstrip() + "..."


def clip_bytes(text: str, limit: int) -> str:
    b = text.encode()
    return text if len(b) <= limit else b[:limit].decode(errors="ignore") + "\n\n[Shortened. The rest is on the Mac.]"


def parse_time(value):
    try:
        t = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return t if t.tzinfo else t.astimezone()
    except (TypeError, ValueError):
        return None


def ago(value) -> str:
    t = parse_time(value)
    if not t:
        return ""
    s = max(0, (dt.datetime.now(dt.timezone.utc) - t).total_seconds())
    if s < 60:
        return "just now"
    if s < 3600:
        return f"{int(s // 60)} min ago"
    if s < 86400:
        return f"{int(s // 3600)} h ago"
    d = int(s // 86400)
    return "yesterday" if d == 1 else f"{d} days ago"


def day_label(day: str) -> str:
    try:
        d = dt.date.fromisoformat(day)
    except (TypeError, ValueError):
        return ""
    n = (d - dt.date.today()).days
    if n == 0:
        return "today"
    if n == 1:
        return "tomorrow"
    if n < 0:
        return "overdue"
    return d.strftime("%A") if n < 7 else f"{d.day} {d.strftime('%b')}"


DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def parse_task(text: str, today: dt.date | None = None):
    """Rule-based: pulls a due date off a plain sentence. Returns (title, due or None)."""
    today = today or dt.date.today()
    t = re.sub(r"\s+", " ", text).strip()
    t = re.sub(r"^(remind me to|remember to|add a task to|i need to|todo:?)\s+", "", t, flags=re.I)
    rules = [
        (r"\b(?:by |on |due )?(\d{4}-\d{2}-\d{2})\b", lambda m: dt.date.fromisoformat(m[1])),
        (r"\b(?:by |due )?(?:today|tonight)\b", lambda m: today),
        (r"\b(?:by |due )?tomorrow\b", lambda m: today + dt.timedelta(days=1)),
        (r"\bin (\d{1,3}) days?\b", lambda m: today + dt.timedelta(days=int(m[1]))),
        (r"\bin (\d{1,2}) weeks?\b", lambda m: today + dt.timedelta(weeks=int(m[1]))),
        (r"\bnext week\b", lambda m: today + dt.timedelta(days=7 - today.weekday())),
        (r"\b(?:by |on |due |next )(" + "|".join(DAYS) + r")\b",
         lambda m: today + dt.timedelta(days=(DAYS.index(m[1].lower()) - today.weekday() - 1) % 7 + 1)),
        (r"\b(" + "|".join(DAYS) + r")$",
         lambda m: today + dt.timedelta(days=(DAYS.index(m[1].lower()) - today.weekday() - 1) % 7 + 1)),
    ]
    for pattern, fn in rules:
        m = re.search(pattern, t, flags=re.I)
        if m:
            try:
                due = fn(m)
            except ValueError:
                continue
            title = re.sub(r"\s+", " ", t[:m.start()] + " " + t[m.end():]).strip(" ,.-")
            if title:
                return title[0].upper() + title[1:], due.isoformat()
    return (t[:1].upper() + t[1:], None)
