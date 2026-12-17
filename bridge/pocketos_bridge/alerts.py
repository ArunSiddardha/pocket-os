"""What happened since a reader last asked: a chat with a question, a chat that finished, a new file, a new version."""
import threading

from . import files, sources

_lock = threading.Lock()
_known: dict = {}       # device: {"chats": {id: state}, "files": {id}, "version": str}


def news(device: str, updates: bool = True) -> list:
    """`updates` is False away from home, where none can be installed."""
    offer = files.newest_update() if updates else None
    try:
        chats = {s["id"]: s for s in sources.sessions()}
    except sources.HubDown:
        chats = None
    there = {f["id"]: f["name"] for f in files.listing(wait=0) if not f["name"].endswith(files.UPDATE)}
    out = []
    with _lock:
        old = _known.get(device)
        known = _known.setdefault(device, {"chats": {}, "files": set()})
        if chats is not None:
            for sid, s in chats.items():
                before = known["chats"].get(sid)
                if s["state"] == "waiting" and before != "waiting":
                    out.append({"kind": "chat", "title": "Claude has a question", "text": s["title"]})
                elif s["state"] == "idle" and before == "working":
                    out.append({"kind": "chat", "title": "Claude has finished", "text": s["title"]})
            known["chats"] = {sid: s["state"] for sid, s in chats.items()}
        out += [{"kind": "file", "title": "New file from the Mac", "text": n} for i, n in there.items() if i not in known["files"]]
        known["files"] = set(there)
        if offer and offer["version"] != known.get("version"):
            known["version"] = offer["version"]
            out.insert(0, {"kind": "update", "title": "Version " + offer["version"] + " is ready", "text": "Tap Update on Home to install it"})
    return out[:5] if old else []       # the first time, everything would be news


def seen(device: str, sid: str, state: str) -> None:
    """The user has this chat on the reader's screen, so its state is no news."""
    with _lock:
        if device in _known:
            _known[device]["chats"][sid] = state
