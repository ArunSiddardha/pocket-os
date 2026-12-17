"""HTTP API for the reader. Every route except /v1/pair needs a paired device's token."""
import hashlib
import ipaddress
import json
import re
import threading
import time
from pathlib import Path
from typing import Literal

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field

from . import API_VERSION, VERSION, ai, alerts, away, content, files, media, prompter, sources, spotify
from .store import Store, new_id
from .textfmt import ago, clip, clip_bytes, day_label, parse_task, plain

MAX_BODY = 32 * 1024
OP = r"^[A-Za-z0-9_-]{6,40}$"
DATE = r"^\d{4}-\d{2}-\d{2}$"
PLAYLIST = r"^[A-Za-z0-9]{22}$"
NEW_CHAT_WAIT = 7     # seconds; the reader gives up after 12
UNKNOWN = "The Mac does not know this reader. Open Settings here to connect it again."
MAYBE = {"error": "This chat may have started already. Look in the list."}


class Pair(BaseModel):
    code: str = Field(pattern=r"^\d{6}$")
    name: str = Field("Reader", max_length=40)


class Status(BaseModel):
    firmware: str = Field("", max_length=40)
    battery: int = Field(-1, ge=-1, le=100)
    heap: int = 0
    psram: int = 0
    last_error: str = Field("", max_length=200)


class Send(BaseModel):
    op_id: str = Field(pattern=OP)
    text: str = Field(min_length=1, max_length=4000)


class NewChat(BaseModel):
    op_id: str = Field(pattern=OP)
    workspace: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,60}$")
    text: str = Field(min_length=1, max_length=4000)
    plan: bool = True


class Op(BaseModel):
    op_id: str = Field(pattern=OP)


class Media(BaseModel):
    op_id: str = Field(pattern=OP)
    action: Literal["playpause", "next", "previous", "louder", "quieter"]


class Play(BaseModel):
    op_id: str = Field(pattern=OP)
    playlist: str = Field(pattern=PLAYLIST)
    song: str = Field("", pattern=r"^(spotify:(track|episode):[A-Za-z0-9]{22})?$")


class Jump(BaseModel):
    op_id: str = Field(pattern=OP)
    song: str = Field(pattern=r"^spotify:(track|episode):[A-Za-z0-9]{22}$")
    place: int = Field(ge=0, lt=20)


class Device(BaseModel):
    op_id: str = Field(pattern=OP)
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,80}$")


class TaskNew(BaseModel):
    op_id: str = Field(pattern=OP)
    title: str = Field(min_length=1, max_length=200)
    due: str | None = Field(None, pattern=DATE)
    parse: bool = False


class TaskEdit(BaseModel):
    op_id: str = Field(pattern=OP)
    title: str | None = Field(None, min_length=1, max_length=200)
    due: str | None = Field(None, pattern=DATE)
    done: bool | None = None


class NoteNew(BaseModel):
    op_id: str = Field(pattern=OP)
    title: str = Field("", max_length=100)
    body: str = Field(min_length=1, max_length=20000)


class NoteEdit(BaseModel):
    op_id: str = Field(pattern=OP)
    rev: int
    body: str = Field(min_length=1, max_length=20000)


class Ask(BaseModel):
    op_id: str = Field(pattern=OP)
    question: str = Field(min_length=3, max_length=500)


def create_app(store: Store | None = None, outside: bool = False) -> FastAPI:
    """`outside` is the copy that the internet reaches: no pairing, no updates, and Claude only listens when allowed."""
    db = store or Store()
    limit = away.Limit()
    app = FastAPI(title="Pocket OS bridge", version=VERSION, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.store = db

    @app.middleware("http")
    async def guard(request: Request, call_next):
        host = request.client.host if request.client else ""
        try:
            local = ipaddress.ip_address(host).is_private
        except ValueError:
            local = host == "testclient"
        if not local:
            return JSONResponse({"error": "Local network only."}, 403)
        if outside and not known(request.headers.get("authorization", "")):      # before anything else is read
            if limit.wrong():
                return JSONResponse({"error": "Too many attempts."}, 429, headers={"Connection": "close"})
            return JSONResponse({"error": UNKNOWN}, 401, headers={"Connection": "close"})
        length = request.headers.get("content-length")
        if request.method in ("POST", "PATCH") and (not length or not length.isdigit() or int(length) > MAX_BODY):
            return JSONResponse({"error": "Request is too large."}, 413)
        r = await call_next(request)
        r.headers["Cache-Control"] = "no-store"
        return r

    @app.exception_handler(HTTPException)
    async def http_error(_, e):
        return JSONResponse({"error": str(e.detail)}, e.status_code)

    @app.exception_handler(RequestValidationError)
    async def bad_input(_, e):
        return JSONResponse({"error": "The reader sent something this version does not understand."}, 422)

    @app.exception_handler(sources.HubDown)
    async def hub_down(_, e):
        return JSONResponse({"error": "The Hub on the Mac is not answering."}, 503)

    @app.exception_handler(sources.NeedsHub)
    async def needs_hub(_, e):
        return JSONResponse({"error": str(e)}, 409)

    def known(authorization: str):
        return db.device_for(authorization[7:].strip()) if authorization.lower().startswith("bearer ") else None

    def device(authorization: str = Header("")):
        d = known(authorization)
        if not d:
            raise HTTPException(401, UNKNOWN)
        if outside and not away.settings()["chat"]:
            d["can_chat"] = 0
        return d

    def once(d, body, work):
        """Runs a change at most once per op_id. `work(tx)` returns (status, response)."""
        req = body.model_dump()
        with db.tx() as tx:     # the check and the change together, or two copies of a request could both pass
            old = db.replay(d["id"], body.op_id, req)
            if old:
                return JSONResponse(old[1], old[0])
            status, resp = work(tx)
            if status < 400:
                db.remember(tx, d["id"], body.op_id, req, status, resp)
        return JSONResponse(resp, status)

    def listing(items):
        return {"v": API_VERSION, "items": items}

    @app.post("/v1/pair")
    def pair(b: Pair):
        if outside:
            raise HTTPException(403, "A new reader connects on your home Wi-Fi.")
        got = db.finish_pairing(b.code, b.name)
        if not got:
            raise HTTPException(403, "Wrong or expired code. Start pairing again on the Mac.")
        d = db.row("SELECT can_chat FROM devices WHERE id=?", got[0])
        return {"v": API_VERSION, "device_id": got[0], "token": got[1], "can_chat": bool(d["can_chat"])}

    @app.get("/v1/snapshot")
    def snapshot(request: Request, d=Depends(device)):
        body = {"v": API_VERSION, **content.snapshot(db), "can_chat": bool(d["can_chat"]), "away": away.host()}
        if outside:
            body["update"] = None
        tag = '"' + hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:16] + '"'
        if request.headers.get("if-none-match") == tag:
            return JSONResponse(None, 304, headers={"ETag": tag})
        return JSONResponse({**body, "epoch": int(time.time()), "generated": time.strftime("%H:%M")}, headers={"ETag": tag})

    @app.post("/v1/device/status")
    def status(b: Status, d=Depends(device)):
        with db.tx() as tx:
            tx.execute("UPDATE devices SET status=? WHERE id=?", (b.model_dump_json(), d["id"]))
        return {"ok": True}

    # ---- Claude sessions and chats
    @app.get("/v1/sessions")
    def sessions(d=Depends(device)):
        return listing(sources.sessions())

    @app.get("/v1/sessions/{sid}/messages")
    def messages(sid: str, have: str = "", d=Depends(device)):
        if not sources.SID.match(sid):
            raise HTTPException(404, "No such session.")
        rows = sources.messages(sid)
        if rows is None:
            raise HTTPException(404, "The Mac has no messages for this session.")
        s = next((x for x in sources.sessions() if x["id"] == sid), None)
        if s:
            alerts.seen(d["id"], sid, s["state"])
        items = []
        for r in rows:
            text = plain(r.get("text") or "")
            if text and r.get("role") in ("user", "assistant"):
                items.append({"who": "You" if r["role"] == "user" else "Claude", "text": clip_bytes(text, 4000),
                              "ago": ago(r.get("ts"))})
        # `have` is the tag of what the reader shows. Ages are left out of it, or every minute would count as news.
        seen = [[(i["who"], i["text"]) for i in items], s and (s["state"], s["detail"])]
        tag = hashlib.sha256(json.dumps(seen).encode()).hexdigest()[:16]
        if have == tag:
            return {"v": API_VERSION, "same": True, "tag": tag}
        return {**listing(items), "tag": tag, "title": s["title"] if s else "Session", "state": s["state"] if s else "idle",
                "detail": s["detail"] if s else "", "full_access": bool(s and s["full_access"]),
                "can_chat": bool(d["can_chat"])}

    @app.post("/v1/sessions/{sid}/send")
    def send(sid: str, b: Send, d=Depends(device)):
        need_chat(d)
        old = db.replay(d["id"], b.op_id, b.model_dump())
        if old:
            return JSONResponse(old[1], old[0])
        if not sources.SID.match(sid) or not sources.exists(sid):
            raise HTTPException(404, "No such session.")
        text = b.text.strip()
        if not text:
            raise HTTPException(422, "The message is empty.")
        agent = sources.agents().get(sid, {})       # asked now, not from the cache: it may just have been closed
        held = sources.held(agent)
        if held and sources.held_reason(agent):
            raise HTTPException(409, sources.held_reason(agent))
        if not held and not sources.has_hub():
            raise sources.NeedsHub("Only a chat that runs in the background on the Mac can take a reply from here.")
        jid, fresh = new_id(), []

        def work(tx):
            tx.execute("INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?)",
                       (jid, d["id"], "chat", "working", sid, "", time.time(), time.time()))
            fresh.append(True)
            return 202, {"job": jid}
        resp = once(d, b, work)
        if fresh:   # recorded first, so a retry after a lost reply can never send twice
            (sources.type_in if held else sources.hub_send)(sid, text, lambda err: ai.finish(db, jid, "failed" if err else "done", err or ""))
        return resp

    def need_chat(d):
        if not d["can_chat"]:
            raise HTTPException(403, "Away from home, this reader can only read chats." if outside else
                                "Replies are turned off for this reader. Turn them on from the Mac.")

    def claim(d, body):
        """Records an op_id before its effect, so a retry after a lost reply can never repeat it."""
        with db.tx() as tx:
            if db.replay(d["id"], body.op_id, body.model_dump()):
                return False
            db.remember(tx, d["id"], body.op_id, body.model_dump(), 200, {"ok": True})
        return True

    @app.get("/v1/workspaces")
    def workspaces(d=Depends(device)):
        need_chat(d)
        if not sources.has_hub():
            raise sources.NeedsHub("Start new chats on the Mac. Doing it from here needs a Hub.")
        rows = sources.hub_get("/sessions/workspaces") or []
        return listing([{"id": w["id"], "name": clip(w.get("name") or w.get("label") or w["id"], 40)} for w in rows if w.get("id")])

    @app.post("/v1/sessions")
    def new_chat(b: NewChat, d=Depends(device)):
        need_chat(d)
        text = b.text.strip()
        if not text:
            raise HTTPException(422, "The message is empty.")
        if not sources.has_hub():
            raise sources.NeedsHub("Start new chats on the Mac. Doing it from here needs a Hub.")
        req = b.model_dump()

        def note(status, resp):
            with db.tx() as tx:
                db.remember(tx, d["id"], b.op_id, req, status, resp)

        def answer():
            row = db.row("SELECT created FROM ops WHERE device=? AND op_id=?", d["id"], b.op_id)
            status, resp = db.replay(d["id"], b.op_id, req)
            if status == 202 and row["created"] < time.time() - 60:
                return JSONResponse(MAYBE, 409)
            return JSONResponse(resp, status)

        def run():
            try:
                status, got = sources.hub_post("/sessions", {"workspace": b.workspace, "first_message": text,
                                                             "mode": "plan" if b.plan else "work"}, timeout=45)
            except sources.HubDown as e:
                never = isinstance(e.__cause__, httpx.ConnectError)
                return note(*((503, {"error": "The Hub on the Mac is not answering."}) if never else (409, MAYBE)))
            except Exception:
                return note(409, MAYBE)
            sources.clear_cache()
            if status in (200, 201) and sources.SID.match(str(got.get("id") or "")):
                return note(201, {"id": got["id"]})
            note(502, {"error": "The Hub did not start the chat."})

        with db.tx() as tx:     # claimed before the Hub is asked: a lost answer must not start a second chat
            fresh = not db.replay(d["id"], b.op_id, req)
            if fresh:
                db.remember(tx, d["id"], b.op_id, req, 202, {"starting": True})
        if fresh:
            # The Hub can take longer than the reader waits, so the reader asks again with the same op_id.
            t = threading.Thread(target=run, daemon=True, name="new-chat")
            t.start()
            t.join(NEW_CHAT_WAIT)
        return answer()

    @app.post("/v1/sessions/{sid}/stop")
    def stop(sid: str, b: Op, d=Depends(device)):
        need_chat(d)
        if not sources.has_hub():
            raise sources.NeedsHub("Stop this chat on the Mac. Doing it from here needs a Hub.")
        if not sources.SID.match(sid) or sources.hub_get(f"/sessions/{sid}") is None:
            raise HTTPException(404, "No such session.")
        status, got = sources.hub_post(f"/sessions/{sid}/stop", timeout=8)
        sources.clear_cache()
        if status != 200 or not got.get("stopped"):
            raise HTTPException(409, "This one was started on the Mac itself, so it can only be stopped there.")
        return {"ok": True}

    # ---- files and music
    @app.get("/v1/files")
    def file_list(d=Depends(device)):
        return listing([{"id": f["id"], "name": f["name"], "size": f["size"], "label": files.size_label(f["size"]) or "Preparing"}
                        for f in files.listing() if not (outside and f["name"].endswith(files.UPDATE))])

    @app.get("/v1/files/{fid}")
    def file_get(fid: str, d=Depends(device)):
        try:
            got = files.fetch(fid)
        except files.NotReady:
            raise HTTPException(409, "The Mac is still turning this into text. Try again in a minute.")
        if got and outside and got[0].endswith(files.UPDATE):
            raise HTTPException(403, "Updates are installed on your home Wi-Fi.")
        if not got:
            raise HTTPException(404, "That file is no longer in Pocket Files, or it has no text.")
        return FileResponse(got[1], media_type="application/octet-stream")

    def script(fid, size, stand, style="page"):
        if size not in prompter.SIZES or stand not in prompter.TURNS or style not in ("page", "few"):
            raise HTTPException(422, "The reader asked for a layout this Mac does not know.")
        f = next((x for x in prompter.scripts() if x["id"] == fid), None)
        if not f:
            raise HTTPException(404, "That script is no longer in Pocket Files.")
        try:
            return f["path"], prompter.pages(f["path"], size, stand, style == "few")
        except prompter.NotJoined:
            raise HTTPException(409, "The Mac cannot draw this language properly yet. It needs the fribidi library.")
        except prompter.TooLong:
            raise HTTPException(409, f"This script needs more than {prompter.MAX_PAGES} pages. Choose a smaller text size, or split it.")

    @app.get("/v1/prompter")
    def prompter_list(d=Depends(device)):
        out = []
        for f in prompter.scripts():
            n = len(prompter.text_of(f["path"]).split()) if f["size"] < 300_000 else 0
            if n:       # at 140 words a minute
                out.append({"id": f["id"], "name": Path(f["name"]).stem, "about": f"{max(1, round(n / 140))} min"})
        return listing(out)

    @app.get("/v1/prompter/{fid}")
    def prompter_open(fid: str, size: str = "large", stand: str = "upright", mirror: int = 0, style: str = "page", d=Depends(device)):
        _, every = script(fid, size, stand, style)
        # `parts` is the letters in each line or band, so the reader can share a page's time among them.
        return {"v": API_VERSION, "words": [len(" ".join(p).split()) for p in every], "parts": [[len(x) for x in p] for p in every],
                **prompter.place(size)}

    @app.get("/v1/prompter/{fid}/{number}")
    def prompter_page(fid: str, number: int, size: str = "large", stand: str = "upright", mirror: int = 0, style: str = "page",
                      d=Depends(device)):
        path, _ = script(fid, size, stand, style)
        got = prompter.picture(path, size, stand, bool(mirror), number, style == "few")
        if not got:
            raise HTTPException(404, "The script has changed. Go back and start again.")
        return Response(got, media_type="application/octet-stream")

    @app.exception_handler(media.MediaError)
    async def media_error(_, e):
        return JSONResponse({"error": str(e)}, 409)

    @app.get("/v1/media")
    def media_now(d=Depends(device)):
        return {"v": API_VERSION, **media.now()}

    @app.post("/v1/media")
    def media_act(b: Media, d=Depends(device)):
        return {"v": API_VERSION, **(media.act(b.action) if claim(d, b) else media.now())}

    @app.exception_handler(spotify.SpotifyError)
    async def spotify_error(_, e):
        return JSONResponse({"error": str(e)}, 409)

    @app.get("/v1/media/devices")
    def media_devices(d=Depends(device)):
        return listing(media.devices())

    @app.post("/v1/media/device")
    def media_device(b: Device, d=Depends(device)):
        return {"v": API_VERSION, **(media.choose(b.id) if claim(d, b) else media.now())}

    @app.get("/v1/media/queue")
    def media_queue(d=Depends(device)):
        return listing(spotify.queue())

    @app.post("/v1/media/jump")
    def media_jump(b: Jump, d=Depends(device)):
        return {"v": API_VERSION, **(media.jump(b.song, b.place) if claim(d, b) else media.now())}

    @app.get("/v1/media/playlists")
    def media_playlists(d=Depends(device)):
        return listing(spotify.playlists())

    @app.get("/v1/media/playlists/{pid}")
    def media_songs(pid: str, d=Depends(device)):
        if not re.fullmatch(PLAYLIST, pid):
            raise HTTPException(404, "No such playlist.")
        items, note = spotify.songs(pid)
        return {**listing(items), "note": note}

    @app.post("/v1/media/play")
    def media_play(b: Play, d=Depends(device)):
        return {"v": API_VERSION, **(media.play(b.playlist, b.song) if claim(d, b) else media.now())}

    @app.get("/v1/alerts")
    def alert_list(d=Depends(device)):
        return listing(alerts.news(d["id"], updates=not outside))

    @app.get("/v1/media/cover/{cid}")
    def media_cover(cid: str, d=Depends(device)):
        got = media.cover(cid)
        if not got:
            raise HTTPException(404, "No cover.")
        return Response(got, media_type="application/octet-stream")

    @app.get("/v1/queue")
    def queue(d=Depends(device)):
        return listing(sources.cached("queue", 10, sources.queue, stale=20))

    @app.get("/v1/briefing")
    def briefing(d=Depends(device)):
        return {"v": API_VERSION, **content.briefing(db)}

    @app.post("/v1/refresh")
    def refresh(d=Depends(device)):
        sources.clear_cache()
        return {"ok": True}

    # ---- tasks
    def task_json(t):
        return {"id": t["id"], "title": t["title"], "due": t["due"] or "", "label": day_label(t["due"]) if t["due"] else "",
                "done": bool(t["done"])}

    @app.get("/v1/tasks")
    def tasks(d=Depends(device)):
        done = db.rows("SELECT * FROM tasks WHERE done=1 AND updated>? ORDER BY updated DESC LIMIT 10", time.time() - 86400)
        return listing([task_json(t) for t in content.open_tasks(db)[:100] + done])

    @app.post("/v1/tasks")
    def task_new(b: TaskNew, d=Depends(device)):
        title, due = parse_task(b.title) if b.parse and not b.due else (b.title.strip(), b.due)

        def work(tx):
            t = {"id": new_id(), "title": title, "due": due, "done": 0}
            tx.execute("INSERT INTO tasks VALUES(?,?,?,0,?,?)", (t["id"], title, due, time.time(), time.time()))
            return 201, task_json(t)
        return once(d, b, work)

    @app.patch("/v1/tasks/{tid}")
    def task_edit(tid: str, b: TaskEdit, d=Depends(device)):
        def work(tx):
            r = tx.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
            if not r:
                return 404, {"error": "That task no longer exists."}
            t = dict(r)
            for k in b.model_fields_set & {"title", "due", "done"}:
                v = getattr(b, k)
                if v is not None or k == "due":
                    t[k] = int(v) if k == "done" else v
            tx.execute("UPDATE tasks SET title=?,due=?,done=?,updated=? WHERE id=?",
                       (t["title"], t["due"], t["done"], time.time(), tid))
            return 200, task_json(t)
        return once(d, b, work)

    # ---- notes
    @app.get("/v1/notes")
    def notes(q: str = "", d=Depends(device)):
        like = "%" + re.sub(r"([%_\\])", r"\\\1", q.strip()) + "%"
        rows = db.rows(r"SELECT * FROM notes WHERE title LIKE ? ESCAPE '\' OR body LIKE ? ESCAPE '\' "
                       "ORDER BY updated DESC LIMIT 60", like, like)
        return listing([{"id": n["id"], "title": n["title"], "preview": clip(n["body"], 80)} for n in rows])

    @app.get("/v1/notes/{nid}")
    def note(nid: str, d=Depends(device)):
        n = db.row("SELECT * FROM notes WHERE id=?", nid)
        if not n:
            raise HTTPException(404, "That note no longer exists.")
        return {"v": API_VERSION, "id": nid, "title": n["title"], "text": n["body"], "rev": n["rev"]}

    def insert_note(tx, title, body):
        nid = new_id()
        title = title.strip() or clip(body.strip().splitlines()[0] if body.strip() else "Note", 40)
        tx.execute("INSERT INTO notes VALUES(?,?,?,1,?,?)", (nid, title, body, time.time(), time.time()))
        return {"id": nid, "title": title, "rev": 1}

    @app.post("/v1/notes")
    def note_new(b: NoteNew, d=Depends(device)):
        return once(d, b, lambda tx: (201, insert_note(tx, b.title, b.body)))

    @app.patch("/v1/notes/{nid}")
    def note_edit(nid: str, b: NoteEdit, d=Depends(device)):
        def work(tx):
            n = tx.execute("SELECT * FROM notes WHERE id=?", (nid,)).fetchone()
            if not n or n["rev"] != b.rev:   # changed or deleted elsewhere: keep both versions
                name = clip((n["title"] if n else "Note") + " (from reader)", 100)
                return 201, {**insert_note(tx, name, b.body), "conflict": True}
            tx.execute("UPDATE notes SET body=?,rev=rev+1,updated=? WHERE id=?", (b.body, time.time(), nid))
            return 200, {"id": nid, "title": n["title"], "rev": b.rev + 1}
        return once(d, b, work)

    # ---- reading and AI
    @app.get("/v1/articles")
    def articles(d=Depends(device)):
        return listing(content.articles(db))

    @app.get("/v1/articles/{aid}")
    def article(aid: str, d=Depends(device)):
        a = content.article(db, aid)
        if not a:
            raise HTTPException(404, "That article is no longer available.")
        return {"v": API_VERSION, **a}

    def working(d, kind, ref):
        j = db.row("SELECT id FROM jobs WHERE device=? AND kind=? AND ref=? AND state='working' ORDER BY created DESC",
                   d["id"], kind, ref)
        return ai.poll(db, d["id"], j["id"]) if j else None

    @app.post("/v1/articles/{aid}/summary")
    def summary(aid: str, d=Depends(device)):
        a = content.article(db, aid)
        if not a:
            raise HTTPException(404, "That article is no longer available.")
        j = working(d, "summary", aid)
        if j and j["state"] == "working":
            return JSONResponse({"job": j["id"]}, 202)
        jid = ai.start(db, d["id"], "summary", "Summarise this article in at most 150 words. Start with the main point.\n\n"
                       + ai.source(a["title"], a["text"]), aid)
        return JSONResponse({"job": jid}, 202)

    @app.post("/v1/ask")
    def ask(b: Ask, d=Depends(device)):
        req = b.model_dump()
        old = db.replay(d["id"], b.op_id, req)
        if old:
            return JSONResponse(old[1], old[0])
        found = content.search(db, b.question)
        if not found:
            raise HTTPException(404, "None of your articles mention this.")
        share = 48_000 // len(found)
        jid = ai.start(db, d["id"], "ask", "Answer the question using only the sources. Name the source title for each "
                       "claim. At most 200 words.\n\n" + "".join(ai.source(a["title"], clip_bytes(a["text"], share)) for a in found)
                       + "Question: " + b.question, b.question)
        resp = {"job": jid, "sources": [a["title"] for a in found]}
        with db.tx() as tx:
            db.remember(tx, d["id"], b.op_id, req, 202, resp)
        return JSONResponse(resp, 202)

    @app.get("/v1/jobs/{jid}")
    def job(jid: str, d=Depends(device)):
        j = ai.poll(db, d["id"], jid) if ai.ID.match(jid) else None
        if not j:
            raise HTTPException(404, "No such request.")
        return {"v": API_VERSION, "state": j["state"], "text": clip_bytes(j["result"] or "", 20000)}

    return app
