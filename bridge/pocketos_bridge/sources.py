"""Read-only views of what already runs on this Mac: the Hub, Claude Code sessions and the job queue."""
import itertools
import json
import re
import subprocess
import threading
import time
from pathlib import Path

import httpx

from . import attach, config
from .textfmt import ago, clip

SID = re.compile(r"^[0-9a-fA-F-]{36}$")


class HubDown(Exception):
    pass


class NeedsHub(Exception):
    """Asked for something only a Hub can do, on a Mac without one."""


def has_hub() -> bool:
    return bool(config.HUB_TOKEN_FILE)


def _headers():
    try:
        return {"Authorization": "Bearer " + Path(config.HUB_TOKEN_FILE).read_text().strip()}
    except OSError as e:
        raise HubDown("Hub token is not readable") from e


def hub_get(path: str, timeout: float = 9):
    try:
        r = httpx.get(config.HUB_URL + path, headers=_headers(), timeout=timeout)
    except httpx.HTTPError as e:
        raise HubDown(str(e)) from e
    if r.status_code == 404:
        return None
    if r.status_code != 200:
        raise HubDown(f"Hub answered {r.status_code}")
    return r.json()


def hub_post(path: str, body: dict | None = None, timeout: float = 20):
    """Returns (status, answer). Raises HubDown when the Hub was not reached."""
    try:
        r = httpx.post(config.HUB_URL + path, headers=_headers(), json=body or {}, timeout=timeout)
    except httpx.HTTPError as e:
        raise HubDown(str(e)) from e
    try:
        return r.status_code, r.json()
    except ValueError:
        return r.status_code, {}


HELD = "This chat is open on the Mac. Reply there, or use New chat."
ASKING = "Claude has a question open there. Answer it in the Claude app first."
BUSY = "Claude is working in this chat. Send it when it has finished."


def held(agent: dict) -> bool:
    """A background chat with a running process. Claude refuses messages to it from anywhere but its own window."""
    return agent.get("kind") == "background" and bool(agent.get("pid"))


def held_reason(agent: dict) -> str | None:
    """Why a held chat cannot take a message now, or None when it can be typed into its window."""
    return {"idle": None, "busy": BUSY, "waiting": ASKING}.get(agent.get("status"), HELD)


def type_in(sid: str, text: str, on_done) -> None:
    """Types the message into a held chat and follows it to the end of Claude's turn, in a thread."""
    def state():
        return agents().get(sid, {}).get("status")

    def run():
        try:
            attach.send(sid, text, lambda: state() == "idle")
        except attach.NotSent as e:
            return on_done("Not sent. " + str(e) if "may not" not in str(e) else str(e))
        except Exception as e:
            return on_done(f"The Mac could not type into the chat ({type(e).__name__}). Look at the chat before you try again.")
        end, calm = time.monotonic() + 3600, 0
        while time.monotonic() < end and calm < 2:      # idle twice running, as it is briefly idle before it starts
            time.sleep(1.5)
            calm = calm + 1 if state() != "busy" else 0
        clear_cache()
        on_done(None)
    threading.Thread(target=run, daemon=True, name="type-in").start()


def send_error(line: str) -> str | None:
    """The reason in one line of the Hub's stream, or None when the line is not an error."""
    try:
        event = json.loads(line.removeprefix("data:"))
    except ValueError:
        return None
    if not isinstance(event, dict) or event.get("type") != "error":
        return None
    why = " ".join(str(event.get("message") or "").split())
    if "running in the background" in why:
        return HELD
    return clip("Claude said: " + why.removeprefix("Error: "), 160) if why else "Claude reported an error without a reason."


def hub_send(sid: str, text: str, on_done) -> None:
    """Posts a message and follows the Hub's stream to the end in a thread. The Hub owns the Claude run."""
    def run():
        error = None
        try:
            with httpx.stream("POST", f"{config.HUB_URL}/sessions/{sid}/send", headers=_headers(), json={"text": text},
                              timeout=httpx.Timeout(15, read=3600)) as r:
                if r.status_code != 200:
                    error = f"Hub answered {r.status_code}"
                else:
                    for line in r.iter_lines():
                        error = send_error(line) or error
        except (httpx.HTTPError, HubDown) as e:
            error = f"Lost contact with the Hub ({type(e).__name__}). The message may have been sent."
        on_done(error)
    threading.Thread(target=run, daemon=True, name="hub-send").start()


_cache: dict = {}
_cache_lock = threading.Lock()


_renewing: set = set()


def cached(key: str, ttl: float, fn, stale: float = 0):
    """A value up to `ttl` seconds old. For `stale` seconds more the old one is returned at once and renewed behind it."""
    with _cache_lock:
        hit = _cache.get(key)
        age = time.monotonic() - hit[0] if hit else 0
        if hit and age < ttl:
            return hit[1]
        behind = hit and age < ttl + stale
        if behind:
            if key in _renewing:
                return hit[1]
            _renewing.add(key)

    def renew():
        value = fn()
        with _cache_lock:
            _cache[key] = (time.monotonic(), value)
        return value

    if not behind:
        return renew()

    def run():
        try:
            renew()
        except Exception:
            pass        # the old value runs out by itself, and the next caller then sees the fault
        finally:
            with _cache_lock:
                _renewing.discard(key)
    threading.Thread(target=run, daemon=True, name="renew").start()
    return hit[1]


def clear_cache() -> None:
    with _cache_lock:
        _cache.clear()


def _run(cmd, timeout=15) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def agents() -> dict:
    """Live Claude Code sessions by session id."""
    try:
        data = json.loads(_run([config.CLAUDE, "agents", "--json"]) or "[]")
    except ValueError:
        return {}
    return {a["sessionId"]: a for a in data if isinstance(a, dict) and a.get("sessionId")}


def given_name(sid: str, agent: dict) -> str:
    """The chat's name in Claude Code, or "" when this Mac has none. Placeholders such as "claude-restore-7d" do not count.

    Chats started in the Claude app keep their name on Claude's servers only. `names.json` in the data folder
    ({session id: name}) holds the ones copied from there."""
    for f in config.PROJECTS.glob(f"*/{sid}/custom-title.json"):
        try:
            name = json.loads(f.read_text()).get("customTitle")
        except (OSError, ValueError, AttributeError):
            continue
        if name:
            return str(name)
    name = agent.get("name") or ""
    folder = (agent.get("cwd") or "").rstrip("/").split("/")[-1]
    if name and not re.fullmatch(re.escape(folder) + r"-[0-9a-f]{2}", name):
        return name
    try:
        return str(json.loads((config.DATA / "names.json").read_text()).get(sid) or "")
    except (OSError, ValueError, AttributeError):
        return ""


_started: dict = {}


def automated(sid: str) -> bool:
    """Started by a script (`claude -p`), going by the start of its transcript. Unknown counts as no."""
    if sid not in _started:
        found = None
        for f in config.PROJECTS.glob(f"*/{sid}.jsonl"):
            try:
                with open(f, errors="replace") as lines:
                    for line in itertools.islice(lines, 60):
                        m = re.search(r'"entrypoint":\s*"([\w-]+)"', line)
                        if m:
                            found = m[1]
                            break
            except OSError:
                pass
        if not found:
            return False        # a new chat may not have written it yet, so look again next time
        _started[sid] = found
    return _started[sid] == "sdk-cli"


RECENT = 30         # chats looked at on a Mac without a Hub
TAIL = 400_000      # bytes read from the end of a chat's record


def _record(sid: str) -> Path | None:
    return next(config.PROJECTS.glob(f"*/{sid}.jsonl"), None)


def _said(line: str) -> dict | None:
    """What a person or Claude wrote in one line of a record. Tool calls, thinking and notes to Claude are left out."""
    try:
        e = json.loads(line)
    except ValueError:
        return None
    if not isinstance(e, dict) or e.get("type") not in ("user", "assistant") or e.get("isMeta") or e.get("isSidechain") or e.get("isCompactSummary"):
        return None
    body = (e.get("message") or {}).get("content")
    if isinstance(body, list):
        body = "\n\n".join(b.get("text") or "" for b in body if isinstance(b, dict) and b.get("type") == "text")
    text = re.sub(r"<(system-reminder|task-notification|local-command-[a-z]+|command-[a-z]+)>.*?</\1>", "", body or "", flags=re.S).strip()
    return {"role": e["type"], "text": text, "ts": e.get("timestamp")} if text else None


def local_messages(sid: str, limit: int = 14) -> list | None:
    """The last messages of a chat from Claude Code's own record, or None when this Mac has none."""
    f = _record(sid)
    if not f:
        return None
    with open(f, "rb") as r:
        size = r.seek(0, 2)
        r.seek(max(0, size - TAIL))
        lines = r.read().decode("utf-8", "replace").splitlines()
    return [m for m in map(_said, lines[1:] if size > TAIL else lines) if m][-limit:]


def _local_sessions() -> list:
    """Recent chats in the shape the Hub gives them."""
    def newest():
        for f in config.PROJECTS.glob("*/*.jsonl"):
            if SID.match(f.stem):
                try:
                    yield f.stat().st_mtime, f
                except OSError:
                    pass
    rows = []
    for mtime, f in sorted(newest(), key=lambda x: x[0], reverse=True)[:RECENT]:
        first, cwd = "", ""
        with open(f, errors="replace") as lines:
            for line in itertools.islice(lines, 60):
                m = re.search(r'"cwd":\s*("(?:[^"\\]|\\.)*")', line)
                cwd = cwd or (json.loads(m[1]) if m else "")
                said = None if first else _said(line)
                if said and said["role"] == "user":
                    first = said["text"]
        rows.append({"id": f.stem, "title": first, "project": cwd.rstrip("/").split("/")[-1],
                     "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(mtime))})
    return rows


def messages(sid: str) -> list | None:
    return hub_get(f"/sessions/{sid}/messages?limit=14") if has_hub() else local_messages(sid)


def exists(sid: str) -> bool:
    return hub_get(f"/sessions/{sid}") is not None if has_hub() else _record(sid) is not None


def sessions(limit: int = 30) -> list:
    """Sessions merged from the Hub, or Claude Code's records, and the CLI. State is one of waiting, working or idle."""
    live = cached("agents", 5, agents, stale=10)
    hub_error = False
    try:
        rows = cached("sessions", 5, lambda: (hub_get("/sessions?limit=100") or []) if has_hub() else _local_sessions(), stale=20)
    except HubDown:
        rows, hub_error = [], True
    out, seen = [], set()
    for r in rows:
        a = live.get(r["id"], {})
        seen.add(r["id"])
        name = given_name(r["id"], a)
        if not name and not r.get("created_from_phone") and not r.get("pinned") and automated(r["id"]):
            continue
        out.append(_session(r["id"], name or r.get("title") or a.get("name"), r.get("project") or "", a,
                            hub_state=r.get("status"), updated=r.get("updated_at"), full=r.get("access") == "full",
                            chat=True, last=r.get("last_text") or ""))
    for sid, a in live.items():
        if sid not in seen:
            name = given_name(sid, a)
            if not name and automated(sid):
                continue
            started = a.get("startedAt")
            iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(started / 1000)) if started else None
            out.append(_session(sid, name or a.get("name"), (a.get("cwd") or "").rstrip("/").split("/")[-1], a,
                                updated=iso, chat=not hub_error))
    out.sort(key=lambda s: s["updated"] or "", reverse=True)
    out.sort(key=lambda s: {"waiting": 0, "working": 1}.get(s["state"], 2))
    return out[:limit]


def _session(sid, title, project, agent, hub_state=None, updated=None, full=False, chat=True, last=""):
    if agent.get("status") == "waiting" or (agent.get("state") == "blocked" and agent.get("status") != "busy"):
        state = "waiting"
    elif agent.get("status") == "busy" or hub_state in ("running", "busy", "working", "thinking"):
        state = "working"
    else:
        state = "idle"
    detail = clip(agent.get("waitingFor") or "", 80) if state == "waiting" else ""
    if held(agent) and state == "waiting" and held_reason(agent):
        detail = "Answer in the Claude app" + (f" ({detail})" if detail else "")
    return {"id": sid, "title": clip(title or "Untitled session", 70), "project": clip(project, 40), "state": state,
            "detail": detail, "updated": updated, "ago": ago(updated), "full_access": full, "chat": chat,
            "last": clip(last, 100)}


def queue() -> list:
    """Jobs from `fj ls`. Only well-formed rows are kept."""
    rows = []
    for line in _run([config.FJ, "ls"] if config.FJ else ["/usr/bin/true"]).splitlines():
        m = re.match(r"^(\d+)\s+(P[123])\s+(\w+)\s+(\S+)\s+\S+\s+(\S+)\s*(.*)$", line)
        if m:
            rows.append({"id": m[1], "prio": m[2], "state": m[3], "name": m[4], "info": clip(m[6], 60)})
    order = {"running": 0, "queued": 1, "paused": 2, "failed": 3, "blocked": 3}
    rows = [r for r in rows if r["state"] in order]
    rows.sort(key=lambda r: order[r["state"]])
    return rows[:60]
