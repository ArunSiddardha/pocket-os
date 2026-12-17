"""Briefing, snapshot and the article library."""
import datetime as dt
import hashlib
import re
import time

from . import config, files, integrations, sources
from .store import Store
from .textfmt import clip, clip_bytes, day_label, parse_time, plain

ARTICLE_BYTES = 60_000


def today_events() -> list:
    out = []
    rows = sources.cached("calendar", 120, lambda: sources.hub_get("/calendar?days=2") or [], stale=900) if sources.has_hub() else []
    for e in [*(rows if isinstance(rows, list) else []), *integrations.events()]:
        start = e.get("start")
        if isinstance(start, dict):
            start = start.get("dateTime") or start.get("date")
        end = e.get("end")
        if isinstance(end, dict):
            end = end.get("dateTime") or end.get("date")
        title = e.get("title") or e.get("summary") or "Busy"
        all_day = bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(start or "")))
        s, f = parse_time(start), parse_time(end)
        if s:
            out.append({"title": clip(title, 80), "start": s.astimezone(), "end": f.astimezone() if f else None,
                        "all_day": all_day})
    out.sort(key=lambda e: e["start"])
    return out


def open_tasks(store: Store) -> list:
    return store.rows("SELECT * FROM tasks WHERE done=0 ORDER BY due IS NULL, due, created")


def snapshot(store: Store) -> dict:
    now = dt.datetime.now().astimezone()
    hub_ok, nxt = True, None
    try:
        for e in today_events():
            if not e["all_day"] and (e["end"] or e["start"]) > now:
                nxt = {"title": e["title"], "time": e["start"].strftime("%H:%M"),
                       "day": day_label(e["start"].date().isoformat())}
                break
    except sources.HubDown:
        hub_ok = False
    ss = sources.sessions()
    count = {k: sum(s["state"] == k for s in ss) for k in ("waiting", "working", "idle")}
    due = [t for t in open_tasks(store) if t["due"] and t["due"] <= now.date().isoformat()]
    jobs = sources.cached("queue", 10, sources.queue, stale=600)
    return {"hub_ok": hub_ok, "next_event": nxt, "sessions": count, "tasks_due": len(due),
            "tasks_open": len(open_tasks(store)), "jobs_running": sum(j["state"] == "running" for j in jobs),
            "jobs_queued": sum(j["state"] == "queued" for j in jobs), "files": len(files.listing(wait=0)), "update": files.newest_update(),
            "day": f"{now:%A}", "date": f"{now.day} {now:%B}", "due_title": clip(due[0]["title"], 60) if due else "",
            "waiting_title": next((s["title"] for s in ss if s["state"] == "waiting"), "")}


def briefing(store: Store) -> dict:
    now = dt.datetime.now().astimezone()
    today = now.date()
    parts = []

    def section(title, lines, empty=None):
        if lines or empty:
            parts.append(title.upper() + "\n" + ("\n".join(f"- {x}" for x in lines) if lines else empty))

    hub_lines, pend = [], []
    try:
        own = integrations.events()
        if not sources.has_hub() and not own:
            raise LookupError
        ev = [e for e in today_events() if e["start"].date() == today]
        section("Today", [("All day" if e["all_day"] else e["start"].strftime("%H:%M")) + "  " + e["title"] for e in ev],
                "Nothing on the calendar.")
        if not sources.has_hub():
            raise LookupError
        t = sources.cached("today", 60, lambda: sources.hub_get("/today") or {}, stale=600)
        goals = [g for g in t.get("goals", []) if g.get("target") and (g.get("done") or 0) < g["target"]]
        hub_lines = [clip(f"{g.get('label') or g.get('goal')}: {g.get('done') or 0} of {g['target']}", 90) for g in goals]
        appr = sources.cached("approvals", 60, lambda: sources.hub_get("/approvals") or [], stale=600)
        pend = [clip(a.get("title") or "Untitled", 80) for a in appr if a.get("status") == "pending"]
    except LookupError:
        pass        # no Hub on this Mac, so no goals or approvals, and a calendar only from an integration
    except sources.HubDown:
        hub_lines, pend = [], []
        parts.append("HUB\nThe Hub is not answering, so calendar, goals and approvals are missing.")
    tasks = [t["title"] + (f" ({day_label(t['due'])})" if t["due"] else "") for t in open_tasks(store)[:12]]
    section("Tasks", tasks, "No open tasks.")
    wait = [s["title"] + (f": {s['detail']}" if s["detail"] else "") for s in sources.sessions() if s["state"] == "waiting"]
    section("Claude is waiting for you", wait)
    section("Waiting for approval", pend[:10])
    section("Goals still open", hub_lines)
    bad = [j["name"] for j in sources.cached("queue", 10, sources.queue, stale=600) if j["state"] == "failed"][:5]
    section("Failed jobs", bad)
    for heading, lines in integrations.sections():
        section(heading, lines)
    return {"id": today.isoformat(), "title": f"{now.strftime('%A')} {today.day} {now.strftime('%B')}",
            "text": plain("\n\n".join(parts))}


# ---- articles: things saved on purpose, plus the newest briefs in the research library
def _title(text: str, fallback: str) -> str:
    m = re.search(r"^#\s+(.+)$", text, flags=re.M) or re.search(r"^title:\s*(.+)$", text, flags=re.M | re.I)
    return clip(plain(m[1]).strip("\"'") if m else fallback.replace("-", " ").replace("_", " "), 90)


def library() -> dict:
    """Newest research briefs, keyed by an opaque id. The reader never sends a path."""
    def scan():
        root = config.LIBRARY.resolve()
        found = []
        if root.is_dir():
            for p in root.rglob("*.md"):
                try:
                    if p.is_file() and p.resolve().is_relative_to(root) and not any(x.startswith((".", "_")) for x in p.relative_to(root).parts):
                        found.append((p.stat().st_mtime, p))
                except OSError:
                    continue
        found.sort(key=lambda x: x[0], reverse=True)
        out = {}
        for mtime, p in found[:40]:
            rel = p.relative_to(root)
            with open(p, errors="replace") as f:
                head = f.read(2000)
            out["f" + hashlib.sha256(str(rel).encode()).hexdigest()[:12]] = {
                "path": p, "title": _title(head, p.stem), "source": rel.parts[0], "created": mtime}
        return out
    return sources.cached("library", 120, scan)


def articles(store: Store) -> list:
    rows = [dict(r, kind="saved") for r in store.rows("SELECT id,title,source,created,summary FROM articles")]
    rows += [{"id": k, "title": v["title"], "source": v["source"], "created": v["created"], "kind": "library"}
             for k, v in library().items()]
    rows.sort(key=lambda r: (r["kind"] != "saved", -r["created"]))
    return [{"id": r["id"], "title": r["title"], "source": clip(r["source"] or "", 40), "kind": r["kind"]} for r in rows[:80]]


def article(store: Store, aid: str):
    r = store.row("SELECT * FROM articles WHERE id=?", aid)
    if r:
        return {"id": aid, "title": r["title"], "text": clip_bytes(r["body"], ARTICLE_BYTES), "summary": r["summary"] or ""}
    v = library().get(aid)
    if not v:
        return None
    body = plain(re.sub(r"\A---\n.*?\n---\n", "", v["path"].read_text(errors="replace"), flags=re.S))
    s = store.row("SELECT result FROM jobs WHERE kind='summary' AND ref=? AND state='done' ORDER BY updated DESC", aid)
    return {"id": aid, "title": v["title"], "text": clip_bytes(body, ARTICLE_BYTES), "summary": s["result"] if s else ""}


def search(store: Store, question: str, limit: int = 4) -> list:
    """Plain word-overlap ranking over every article. Returns full articles."""
    words = {w for w in re.findall(r"\w{3,}", question.lower())} - {"what", "which", "when", "does", "the", "and", "are",
                                                                    "how", "why", "who", "was", "were", "about", "from", "with", "that", "this", "have"}
    scored = []
    for a in articles(store):
        full = article(store, a["id"])
        if full:
            low, title = full["text"].lower(), full["title"].lower()
            score = sum(min(low.count(w), 5) + 6 * (w in title) for w in words)
            if score:
                scored.append((score, full))
    scored.sort(key=lambda x: -x[0])
    return [f for _, f in scored[:limit]]


def add_article(store: Store, title: str, source: str, body: str) -> str:
    from .store import new_id
    aid = new_id()
    with store.tx() as db:
        db.execute("INSERT INTO articles VALUES(?,?,?,?,?,?)", (aid, clip(title, 120), source, plain(body), "", time.time()))
    return aid
