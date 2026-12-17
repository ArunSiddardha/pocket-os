"""pocketctl: serve | install-service | pair [--allow-chat] | devices | chat on|off ID | revoke ID | away on|off|status|chat-on|chat-off | card DIR | add-article URL_OR_FILE | send FILE... | spotify CLIENT_ID | check"""
import argparse
import json
import os
import shutil
import sys
import threading
import time
from pathlib import Path

from . import VERSION, config, content, away, discovery, files, sources, tls
from .store import Store


def serve():
    import uvicorn
    from .app import create_app
    config.FILES.mkdir(parents=True, exist_ok=True)
    ip = config.lan_ip()
    crt, key = tls.ensure_server(ip)
    stop = threading.Event()
    discovery.serve(stop)
    server = uvicorn.Server(uvicorn.Config(create_app(), host=ip, port=config.PORT, ssl_certfile=str(crt), ssl_keyfile=str(key),
                                           access_log=False, log_level="warning", server_header=False, timeout_keep_alive=200))

    out = serve_outside()

    def warm():     # the calendar takes seconds when asked cold, so the reader never asks it cold
        from . import content
        from .store import Store
        db = Store()
        while True:
            try:
                content.snapshot(db)
                content.briefing(db)
            except Exception as e:
                print("Could not prepare the home screen:", type(e).__name__, flush=True)
            if stop.wait(240):
                return
    threading.Thread(target=warm, daemon=True, name="warm").start()

    def watch():   # a new address needs a new certificate, so exit and let launchd start again
        while not stop.wait(60):
            if config.lan_ip() != ip:
                print("Network address changed, restarting", flush=True)
                server.should_exit = True
                return
    threading.Thread(target=watch, daemon=True).start()
    print(f"Pocket OS bridge {VERSION} on https://{ip}:{config.PORT}", flush=True)
    server.run()
    stop.set()
    if out:
        out.should_exit = True


def serve_outside():
    """The copy for the internet, on a port only this Mac can open. Runs while `away` is on."""
    import uvicorn
    from .app import create_app
    name = away.host()
    if not name:
        return None
    crt, key = tls.ensure_server(name, "away")
    s = uvicorn.Server(uvicorn.Config(create_app(outside=True), host="127.0.0.1", port=config.AWAY_PORT, ssl_certfile=str(crt),
                                      ssl_keyfile=str(key), access_log=False, log_level="warning", server_header=False,
                                      proxy_headers=False, timeout_keep_alive=200, limit_concurrency=40))
    s.install_signal_handlers = lambda: None        # older uvicorn; newer ones leave other threads alone by themselves
    threading.Thread(target=s.run, daemon=True, name="away").start()
    return s


LABEL = "com.feynix.pocketos.bridge"


def service() -> dict:
    """What launchd needs to start this service at login and keep it running."""
    log = str(config.DATA / "bridge.log")
    path = f"{Path.home()}/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
    return {"Label": LABEL, "ProgramArguments": [str(config.ROOT / "pocketctl"), "serve"], "WorkingDirectory": str(config.ROOT),
            "EnvironmentVariables": {"PATH": path, "HOME": str(Path.home())}, "RunAtLoad": True, "KeepAlive": True,
            "ThrottleInterval": 30, "StandardOutPath": log, "StandardErrorPath": log}


def install_service():
    import plistlib
    import subprocess
    f = Path.home() / "Library/LaunchAgents" / f"{LABEL}.plist"
    if f.exists():
        sys.exit(f"{f} is already there. Restart the service with: launchctl kickstart -k gui/{os.getuid()}/{LABEL}")
    config.ensure_data()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(plistlib.dumps(service()))
    subprocess.run(["/bin/launchctl", "bootstrap", f"gui/{os.getuid()}", str(f)], check=True)
    print("The service runs now and starts again when you log in. Log:", config.DATA / "bridge.log")


def restart_service():
    import subprocess
    subprocess.run(["/bin/launchctl", "kickstart", "-k", f"gui/{os.getuid()}/{LABEL}"], check=True)


def away_command(what: str):
    try:
        if what == "on":
            name = away.open_up()
            away.save(on=True, host=name)
            restart_service()
            print("This Mac now answers on the public internet. Only a paired reader gets in, but anyone can knock.\n"
                  "Turn it off when you do not need it: pocketctl away off. For your other devices, use Tailscale's private network instead.")
            print(f"On. Readers find this Mac at {name}. They learn the name the next time they connect at home.")
        elif what == "off":
            away.save(on=False)
            restart_service()
            away.close()
            print("Off. This Mac is reachable at home only.")
        elif what in ("chat-on", "chat-off"):
            away.save(chat=what == "chat-on")
            print("Sending to Claude from outside is " + ("on." if what == "chat-on" else "off."))
        else:
            s = away.settings()
            print(f"Away access: {'on' if s['on'] else 'off'}" + (f" at {s['host']}" if s["on"] else ""))
            print("Tailscale passes it on: " + ("yes" if away.public() else "no"))
            print("Sending to Claude from outside: " + ("on" if s["chat"] else "off"))
    except away.AwayError as e:
        sys.exit(str(e))


def main():
    p = argparse.ArgumentParser(prog="pocketctl", description=__doc__)
    s = p.add_subparsers(dest="cmd", required=True)
    s.add_parser("serve")
    s.add_parser("install-service", help="start the service at login and keep it running")
    s.add_parser("pair").add_argument("--allow-chat", action="store_true", help="let this reader send messages to Claude")
    s.add_parser("devices")
    c = s.add_parser("chat")
    c.add_argument("state", choices=["on", "off"])
    c.add_argument("id")
    s.add_parser("revoke").add_argument("id")
    s.add_parser("away", help="reach this Mac from outside, through Tailscale").add_argument(
        "what", choices=["on", "off", "status", "chat-on", "chat-off"])
    s.add_parser("card", help="write the files the reader needs into DIR/.pocketos").add_argument("dir")
    s.add_parser("add-article").add_argument("source")
    s.add_parser("send", help="put files in Pocket Files for the reader").add_argument("files", nargs="+")
    s.add_parser("spotify", help="sign in to Spotify once, so the reader can show the queue and playlists").add_argument("client_id")
    s.add_parser("check")
    a = p.parse_args()
    if a.cmd == "serve":
        return serve()
    if a.cmd == "install-service":
        return install_service()
    if a.cmd == "away":
        return away_command(a.what)
    if a.cmd == "check":
        return print(json.dumps(content.snapshot(Store()), indent=1))
    if a.cmd == "spotify":
        from . import spotify
        try:
            spotify.sign_in(a.client_id)
            return print(f"Connected. {len(spotify.queue())} songs in the queue now.")
        except spotify.SpotifyError as e:
            sys.exit(str(e))
    if a.cmd == "send":
        bad = 0
        for f in a.files:
            try:
                print("Ready for the reader:", files.add(Path(f)))
            except (OSError, ValueError) as e:
                bad = 1
                print(f"Not added: {f}. {e}")
        return sys.exit(bad)
    if a.cmd == "card":
        tls.ensure_ca()
        d = Path(a.dir) / ".pocketos"
        d.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(config.DATA / "ca.pem", d / "ca.pem")
        (d / "server.json").write_text(json.dumps({"host": config.lan_ip(), "port": config.PORT}))
        return print(f"Wrote ca.pem and server.json to {d}. Neither is secret.")
    db = Store()
    if a.cmd == "pair":
        code = db.start_pairing(a.allow_chat)
        print(f"Code: {code[:3]} {code[3:]}\nEnter it on the reader within 2 minutes.")
        print("Replies to Claude: " + ("allowed" if a.allow_chat else "off (use --allow-chat to allow)"))
    elif a.cmd == "devices":
        for d in db.rows("SELECT * FROM devices ORDER BY created"):
            seen = time.strftime("%d %b %H:%M", time.localtime(d["last_seen"])) if d["last_seen"] else "never"
            print(f"{d['id']}  {d['name']}  chat {'on' if d['can_chat'] else 'off'}  seen {seen}  "
                  f"{'REVOKED' if d['revoked'] else d['status'] or ''}")
    elif a.cmd in ("chat", "revoke"):
        with db.tx() as tx:
            sql = "UPDATE devices SET revoked=1 WHERE id=?" if a.cmd == "revoke" else "UPDATE devices SET can_chat=? WHERE id=?"
            n = tx.execute(sql, (a.id,) if a.cmd == "revoke" else (int(a.state == "on"), a.id)).rowcount
        print("Done." if n else "No device with that ID.")
        return sys.exit(not n)
    elif a.cmd == "add-article":
        if a.source.startswith(("http://", "https://")):
            import trafilatura
            html = trafilatura.fetch_url(a.source)
            body = trafilatura.extract(html, output_format="markdown") if html else None
            meta = trafilatura.extract_metadata(html) if html else None
            if not body:
                sys.exit("Could not read an article from that page.")
            title, src = (meta and meta.title) or a.source, (meta and meta.sitename) or "Web"
        else:
            f = Path(a.source)
            body, src = f.read_text(errors="replace"), "File"
            title = content._title(body, f.stem)
        print("Saved", content.add_article(db, title, src, body))


if __name__ == "__main__":
    os.umask(0o077)
    main()
