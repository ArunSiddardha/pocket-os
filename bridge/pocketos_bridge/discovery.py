"""Answers the reader's UDP broadcast with the port only. The certificate decides whether the reader trusts it."""
import ipaddress
import json
import socket
import threading

from . import config

ASK = b"POCKETOS?1"


def serve(stop: threading.Event, host: str = "0.0.0.0", port: int | None = None, api_port: int | None = None):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind((host, config.DISCOVERY_PORT if port is None else port))
    s.settimeout(0.5)

    def loop():
        answer = json.dumps({"pocketos": 1, "port": api_port or config.PORT}).encode()
        while not stop.is_set():
            try:
                data, addr = s.recvfrom(64)
            except (TimeoutError, OSError):
                continue
            if data.strip() == ASK and ipaddress.ip_address(addr[0]).is_private:
                try:
                    s.sendto(answer, addr)
                except OSError:
                    pass
        s.close()
    t = threading.Thread(target=loop, daemon=True, name="discovery")
    t.start()
    return s.getsockname()[1]
