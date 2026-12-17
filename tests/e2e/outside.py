"""Checks the internet side as a paired reader, over Tailscale Funnel's public address. Uses a temporary pairing, revoked at the end.

PYTHONPATH=bridge bridge/.venv/bin/python tests/e2e/outside.py"""
import socket
import subprocess
import time

import httpx

from pocketos_bridge import away, config
from pocketos_bridge.store import Store

db, host, ca = Store(), away.host(), str(config.DATA / "ca.pem")
ip = subprocess.run(["/usr/bin/dig", "+short", "@1.1.1.1", host, "A"], capture_output=True, text=True).stdout.split()[0]
real = socket.getaddrinfo
socket.getaddrinfo = lambda h, *a, **k: real(ip if h == host else h, *a, **k)     # not Tailscale's private shortcut
home = httpx.Client(base_url=f"https://{config.lan_ip()}:{config.PORT}", verify=ca, timeout=20)
r = home.post("/v1/pair", json={"code": db.start_pairing(False), "name": "Outside test"}).json()
head = {"Authorization": "Bearer " + r["token"]}
try:
    out = httpx.Client(base_url=f"https://{host}", verify=ca, timeout=20, headers=head)
    print("public address", ip)
    files = []
    for path in ("/v1/snapshot", "/v1/snapshot", "/v1/sessions", "/v1/files", "/v1/media", "/v1/media/queue", "/v1/media/devices", "/v1/alerts"):
        t = time.time()
        a = out.get(path)
        t1 = time.time()
        b = home.get(path, headers=head)
        print(f"{path:20} outside {a.status_code} {1000 * (t1 - t):5.0f} ms   home {b.status_code} {1000 * (time.time() - t1):5.0f} ms")
        if path == "/v1/files":
            files = b.json()["items"]
            print("  hidden outside:", sorted({f["name"] for f in files} - {f["name"] for f in a.json()["items"]}))
        if path == "/v1/media/devices":
            print("  ", [(d["name"], d["kind"], d["on"]) for d in a.json().get("items", [])] or a.json())
    for f in files:
        a = out.get("/v1/files/" + f["id"])
        print("download", f["name"], a.status_code, len(a.content) if a.status_code == 200 else a.json())
finally:
    with db.tx() as tx:
        tx.execute("UPDATE devices SET revoked=1 WHERE id=?", (r["device_id"],))
print("after revoking:", out.get("/v1/snapshot").status_code)
