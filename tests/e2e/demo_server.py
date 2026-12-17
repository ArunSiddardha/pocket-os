"""The real bridge (TLS, pairing, storage) with invented data, for simulator tests. Never contacts the Hub or Claude.

demo_server.py DATA_DIR PORT   prints the pairing code on the first line, then serves on 127.0.0.1.
DEMO_SLOW=1 makes the Hub take 10 seconds to start a chat. DEMO_CUT=1 breaks every file copy halfway. DEMO_NOSPOTIFY=1 has no Spotify.
DEMO_NEWS=1 lets Claude write in the first chat 8 seconds after it is opened.
DEMO_NOQUEUE=1 has no Spotify sign-in. DEMO_UPDATE=9.9.9 offers the update in the files folder under that version.
DEMO_ALERT=20 adds a file after 20 seconds.
DEMO_AWAY=1 also serves the internet side on localhost:18794. POCKET_SIM_AWAY=1 makes the reader believe it is on another network.
DEMO_HELD=1 has the first chat open in the background on the Mac."""
import datetime as dt
import os
import sys
import threading
import time
from pathlib import Path

data, port = sys.argv[1], sys.argv[2]
os.environ.update(POCKETOS_DATA=data, POCKETOS_PORT=port, POCKETOS_BIND="127.0.0.1", POCKETOS_LIBRARY=data + "/library", POCKETOS_FILES=data + "/files", POCKETOS_OSASCRIPT="/usr/bin/false",
                  POCKETOS_HUB_URL="http://127.0.0.1:9", POCKETOS_FJ="/usr/bin/false", POCKETOS_CLAUDE="/usr/bin/false",
                  POCKETOS_HUB_TOKEN_FILE="/dev/null")
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "bridge"))
import uvicorn  # noqa: E402
from pocketos_bridge import ai, away, files, media, sources, spotify, tls  # noqa: E402
from pocketos_bridge.app import create_app  # noqa: E402
from pocketos_bridge.store import Store, new_id  # noqa: E402

now = dt.datetime.now().astimezone()
at = lambda m: (now - dt.timedelta(minutes=m)).isoformat()
S = [f"{i:08d}-1111-4111-8111-111111111111" for i in range(1, 9)]
titles = [("Fix the build on the release branch", "pocket"), ("Plan the November video", "studio"),
          ("Clean up old renders", "studio"), ("Draft the invoice email", "office"),
          ("Compare two text to speech models and write down which one sounds better in Hindi", "voice"),
          ("Research battery chemistry", "library"), ("Rename the photo folders", "home"), ("Weekly numbers", "office")]
chats = {s: [{"role": "user", "text": f"Please help with this: {t}.", "ts": at(40)},
             {"role": "assistant", "text": "I looked at it.\n\nThe main cause is a missing file. I can add it back from the "
              "last good version and run the tests again.\n\n- It changes one file\n- It takes about two minutes\n\n" +
              ("Here is more detail on each step, so this message runs over several pages. " * 14 if i == 0 else "") +
              "\n\nShall I go ahead?", "ts": at(12)}] for i, (s, (t, _)) in enumerate(zip(S, titles))}


def hub_get(path, timeout=12):
    if path == "/sessions/workspaces":
        return [{"id": "home", "name": "Home"}, {"id": "video", "name": "Video studio"}, {"id": "pocket", "name": "Pocket OS"}]
    if path.startswith("/sessions?"):
        return [{"id": s, "title": t, "project": p, "status": "running" if i == 1 else "idle", "access": "full" if i == 0 else "ask",
                 "updated_at": at(5 + i * 37), "last_text": chats[s][-1]["text"][:90]} for i, (s, (t, p)) in enumerate(zip(S, titles)) if s in chats]
    if path.endswith("/messages?limit=14"):
        if os.environ.pop("DEMO_NEWS", ""):
            threading.Timer(8, lambda: chats[S[0]].append({"role": "assistant", "text": "News: all tests pass now.",
                                                           "ts": dt.datetime.now().astimezone().isoformat()})).start()
        return chats.get(path.split("/")[2])
    if path.startswith("/sessions/"):
        return {"id": path.split("/")[2]} if path.split("/")[2] in chats else None
    if path.startswith("/calendar"):
        return [{"title": "Call with the printer", "start": (now + dt.timedelta(minutes=50)).isoformat(),
                 "end": (now + dt.timedelta(minutes=80)).isoformat()}]
    if path == "/today":
        return {"goals": [{"goal": "ep", "label": "Episode", "target": 2, "done": 1}]}
    if path == "/approvals":
        return [{"title": "Script for episode 4", "status": "pending"}]


def hub_post(path, body=None, timeout=20):
    print("POST", path, body, flush=True)
    if path == "/sessions":
        if os.environ.get("DEMO_SLOW"):
            time.sleep(10)
        sid = "99999999-1111-4111-8111-111111111111"
        S.append(sid)
        titles.append((body["first_message"], body["workspace"]))
        chats[sid] = [{"role": "user", "text": body["first_message"], "ts": at(0)}, {"role": "assistant", "text": "Here is a plan.", "ts": at(0)}]
        return 201, {"id": sid}
    return 200, {"stopped": path.split("/")[2] == S[1]}


songs, player = ["Raga for a slow morning", "Night train"], {"i": 0, "playing": True, "volume": 40}


def osa(script, timeout=6):
    if "sound volume + 10" in script:
        player["volume"] = min(100, player["volume"] + 10)
    elif "sound volume - 10" in script:
        player["volume"] = max(0, player["volume"] - 10)
    elif "\nplaypause" in script:
        player["playing"] = not player["playing"]
    elif "set wanted to" in script:
        print("JUMP", script.split("repeat ")[1].split()[0], flush=True)
        player.update(i=1, playing=True)
    elif "\nplay track" in script:
        print("PLAY", script.split("\nplay track ")[1].splitlines()[0], flush=True)
        player.update(i=1, playing=True)
    elif "\nnext track" in script or "\nprevious track" in script:
        player["i"] ^= 1
    return f"{'playing' if player['playing'] else 'paused'}\n{player['volume']}\n{songs[player['i']]}\nThe Invented Trio\nhttps://i.scdn.co/image/{player['i']}a"


def hub_send(sid, text, done):
    def run():
        chats[sid].append({"role": "user", "text": text, "ts": dt.datetime.now().astimezone().isoformat()})
        print("SENT", sid[:8], text, flush=True)
        time.sleep(5)
        chats[sid].append({"role": "assistant", "text": "Done. I added the file back and all 25 tests pass.",
                           "ts": dt.datetime.now().astimezone().isoformat()})
        done(None)
    threading.Thread(target=run, daemon=True).start()


def start(db, device, kind, prompt, ref):
    jid = new_id()
    with db.tx() as tx:
        tx.execute("INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?)", (jid, device, kind, "working", ref, "", time.time(), time.time()))
    threading.Timer(4, lambda: ai.finish(db, jid, "done", "The article says solid state cells are close to sale, but cost "
                                         "is still the main problem. Two makers plan small runs next year.")).start()
    return jid


sources.hub_get, sources.hub_send, sources.hub_post, media._osa, ai.start = hub_get, hub_send, hub_post, osa, start


def fetch(url):
    """A drawn cover: shades from dark to light with a disc, so the simulator shows how greys come out."""
    import io
    from PIL import Image, ImageDraw
    img = Image.linear_gradient("L").resize((300, 300))
    ImageDraw.Draw(img).ellipse((70, 70, 230, 230), fill=230 if url.endswith("0a") else 30)
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


media._fetch = fetch
ipad = {"device": {"id": "ipad1", "name": "iPad", "type": "Tablet", "supports_volume": False}, "is_playing": True,
        "item": {"uri": "u1", "name": "Harbour", "artists": [{"name": "The Invented Trio"}], "album": {"images": []}}}
media._mac_name = "Studio Mac"


def tell(method, what, device="", body=None, **params):
    print("SPOTIFY", method, what, device, body, flush=True)
    if what in ("/play", "/pause"):
        ipad["is_playing"] = what == "/play"
    if what == "/next":
        ipad["item"] = {**ipad["item"], "uri": "u2", "name": "Last bus"}


spotify.can_control = lambda: False         # no looking around by itself
spotify.player, spotify.tell = lambda: ipad, tell
spotify.devices = lambda: [{"id": "mac1", "name": "Studio Mac", "type": "Computer"}, ipad["device"], {"id": "phone1", "name": "Phone in the kitchen", "type": "Smartphone"}]
if not os.environ.get("DEMO_NOQUEUE"):
    spotify.queue = lambda: [{"uri": "spotify:track:" + "q" * 22, "title": f"{t}", "artist": "The Invented Trio"} for t in
                             ("Night train", "A long song name that goes on for more than one line of the screen", "Rain on tin", "Harbour", "Last bus")]
    spotify.playlists = lambda: [{"id": c * 22, "name": n, "count": k} for c, n, k in (("a", "Morning focus", 3), ("b", "Long drives", 48), ("c", "Made by somebody else", None))]
    spotify.songs = lambda pid: ([], "Spotify shows songs only for playlists you made. This one can still be played.") if pid[0] == "c" else (
        [{"uri": "spotify:track:" + str(i) * 22, "title": t, "artist": "The Invented Trio"} for i, t in enumerate(("Night train", "Rain on tin", "Harbour"))], "")
if os.environ.get("DEMO_ALERT"):        # a file arrives a little after the start
    threading.Timer(float(os.environ["DEMO_ALERT"]), lambda: (Path(data) / "files/Opening speech.md").write_text("Good evening. " * 60)).start()
if os.environ.get("DEMO_UPDATE"):
    real_update = files.newest_update
    files.newest_update = lambda: (real_update() or {}) and {**real_update(), "version": os.environ["DEMO_UPDATE"]}
media._running = lambda: not os.environ.get("DEMO_NOSPOTIFY")
ai.poll = lambda db, device, jid: (lambda r: dict(r) if r else None)(db.row("SELECT * FROM jobs WHERE id=? AND device=?", jid, device))
sources.agents = lambda: {S[0]: {"sessionId": S[0], "status": "waiting", "waitingFor": "Run the tests?",
                                 **({"kind": "background", "pid": 1} if os.environ.get("DEMO_HELD") else {})}}
sources.queue = lambda: [{"id": "1", "prio": "P1", "state": "running", "name": "render-episode-4", "info": "run 12m rss 9.1G"},
                         {"id": "2", "prio": "P2", "state": "queued", "name": "voice-episode-5", "info": ""},
                         {"id": "3", "prio": "P3", "state": "failed", "name": "old-upload", "info": "exit code 1"}]
folder = Path(data) / "files"
if not folder.exists():
    folder.mkdir(parents=True)
    (folder / "A short history of paper.txt").write_text("Paper was first made from rags and bark.\n\n" * 9000)
    (folder / "Meeting agenda.rtf").write_text(r"{\rtf1\ansi Agenda: budget, hiring, launch.}")
    (folder / "A very long file name for a report about the third quarter of the year.md").write_text("# Report\n\nAll good.\n")
db = Store()
if not db.rows("SELECT id FROM tasks"):
    with db.tx() as tx:
        day = lambda n: (now.date() + dt.timedelta(days=n)).isoformat()
        for t, d in [("Send the invoice", day(0)), ("Book the train", day(1)), ("Buy SD cards", None)]:
            tx.execute("INSERT INTO tasks VALUES(?,?,?,0,?,?)", (new_id(), t, d, time.time(), time.time()))
        tx.execute("INSERT INTO notes VALUES(?,?,?,1,?,?)", (new_id(), "Shop list", "Shop list\nMilk\nCoffee\nAA batteries", time.time(), time.time()))
        tx.execute("INSERT INTO articles(id,title,source,body,created,summary) VALUES(?,?,?,?,?,?)",
                   (new_id(), "Solid state batteries, one year on", "example.org",
                    "Makers of solid state batteries say the first small runs are near.\n\n" +
                    "The cells hold more energy in the same space, but each one still costs far more to make than a normal cell. " * 18,
                    time.time(), ""))


def cut(app):
    async def run(scope, receive, send):
        copying = scope["type"] == "http" and scope["path"].startswith("/v1/files/")
        size = sent = 0

        async def some(m):
            nonlocal size, sent
            if copying and m["type"] == "http.response.start":
                size = int(dict(m["headers"]).get(b"content-length", 0))
            if copying and m["type"] == "http.response.body":
                if sent >= size / 2:
                    raise ConnectionError("cut on purpose")
                sent += len(m["body"])
            await send(m)
        await app(scope, receive, some)
    return run


if os.environ.get("DEMO_AWAY"):
    away.save(on=True, host="localhost:18794")
    c2, k2 = tls.ensure_server("localhost", "away")
    outside = create_app(db, outside=True)

    async def told(scope, receive, send):
        if scope["type"] == "http":
            print("OUTSIDE", scope["method"], scope["path"], flush=True)
        await outside(scope, receive, send)
    out = uvicorn.Server(uvicorn.Config(told, host="127.0.0.1", port=18794, ssl_certfile=str(c2), ssl_keyfile=str(k2), log_level="info"))
    threading.Thread(target=out.run, daemon=True).start()
else:
    away.save(on=False)
crt, key = tls.ensure_server("127.0.0.1")
print("CODE", db.start_pairing(True), flush=True)
app = create_app(db)
uvicorn.run(cut(app) if os.environ.get("DEMO_CUT") else app, host="127.0.0.1", port=int(port), ssl_certfile=str(crt), ssl_keyfile=str(key), log_level="warning", timeout_keep_alive=90)
