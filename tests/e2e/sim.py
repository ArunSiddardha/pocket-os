"""Runs the simulator against the demo server.  sim.py NAME SCRIPT [--fresh] [--offline] [--unpaired] [--wrongca] [--frozen]
--frozen: the Mac accepts connections but never answers.

SCRIPT is CROSSPOINT_SIM_INPUT_SCRIPT with waits instead of times, where SHOT:x saves OUT/NAME-x.png. {CODE} becomes the pairing code's key taps."""
import json, os, re, signal, shutil, sqlite3, subprocess, sys, time, urllib.request, ssl
from pathlib import Path

R = Path(__file__).resolve().parents[2]
OUT, SD, DATA = R / "build-output/e2e/shots", R / "build-output/e2e/sd", R / "build-output/e2e/bridge"
PORT = "18793"
name, script = sys.argv[1], sys.argv[2]
flags = set(sys.argv[3:])
OUT.mkdir(parents=True, exist_ok=True)
if "--fresh" in flags:
    for d in (SD, DATA):
        if d.exists():
            d.rename(R / f"build-output/_old-{d.name}-{int(time.time())}")
(SD / ".pocketos").mkdir(parents=True, exist_ok=True)
(SD / ".crosspoint").mkdir(parents=True, exist_ok=True)
(SD / "Books").mkdir(exist_ok=True)
(SD / ".crosspoint/wifi.json").write_text(json.dumps({"lastConnectedSsid": "Simulator WiFi (fake)", "credentials": [
    {"ssid": "Simulator WiFi (fake)", "password_obf": "", "password_len": 0, "password_crc32": 0}]}))
srv, code = None, ""
log = open(R / "build-logs/demo.log", "a")
if "--offline" not in flags:
    srv = subprocess.Popen([R / "bridge/.venv/bin/python", R / "tests/e2e/demo_server.py", DATA, PORT], stdout=subprocess.PIPE,
                           stderr=log, text=True)
    code = srv.stdout.readline().split()[1]
    print("code", code)
    time.sleep(1.5)
    shutil.copyfile(DATA / "ca.pem", SD / ".pocketos/ca.pem")
if "--wrongca" in flags:
    shutil.copyfile(R / "bridge/_livetest/ca.pem", SD / ".pocketos/ca.pem")
(SD / ".pocketos/server.json").write_text(json.dumps({"host": "127.0.0.1", "port": int(PORT)}))
cfg = SD / ".pocketos/config.json"
try:
    if not cfg.exists() and "--unpaired" not in flags:
        ctx = ssl.create_default_context(cafile=str(DATA / "ca.pem"))
        req = urllib.request.Request(f"https://127.0.0.1:{PORT}/v1/pair", json.dumps({"code": code, "name": "Sim"}).encode(),
                                     {"Content-Type": "application/json"})
        got = json.load(urllib.request.urlopen(req, context=ctx))
        cfg.write_text(json.dumps({"host": "127.0.0.1", "port": int(PORT), "token": got["token"], "mac_allows_chat": True}))
    script = script.replace("{CODE}", ";".join(f"600:TAP:{33 + 46 * ((int(d) - 1) % 10)},508" for d in code))
    script = re.sub(r"SHOT:([\w-]+)", lambda m: f"SHOT:{OUT}/{name}-{m[1]}.bmp", script)
    total, steps = 0, []      # SCRIPT gives waits; the simulator wants times since launch
    for step in script.split(";"):
        wait, what = step.split(":", 1)
        total += int(wait)
        steps.append(f"{total}:{what}")
    script = ";".join(steps)
    env = dict(os.environ, CROSSPOINT_SIM_INPUT_SCRIPT=script, CROSSPOINT_SIM_SD=str(SD), CROSSPOINT_SIM_SCREEN_TEXT="1",
               CROSSPOINT_SIM_HTTP_LOG=str(R / "build-logs/sim-http.log"), CURL_CA_BUNDLE=str(SD / ".pocketos/ca.pem"))
    if "--frozen" in flags: srv.send_signal(signal.SIGSTOP)
    r = subprocess.run([R / "firmware/.pio/build/pocketos-sim/program"], env=env, capture_output=True, text=True, errors="replace",
                       timeout=180, cwd=R / "build-output/e2e")
    (R / f"build-logs/sim-{name}.log").write_text(r.stdout + r.stderr)
    print("exit", r.returncode)
    last = ""
    for line in (r.stdout + r.stderr).splitlines():
        if "SCREEN:" in line and line != last:
            print(line[line.index("SCREEN:") + 8:][:420]); last = line
finally:
    if srv:
        srv.send_signal(signal.SIGCONT)
        srv.terminate()
        rest = srv.communicate()[0]
        if rest.strip(): print("SERVER", rest.strip())
for b in OUT.glob(f"{name}-*.bmp"):
    subprocess.run(["sips", "-s", "format", "png", b, "--out", b.with_suffix(".png")], capture_output=True)
    b.with_suffix(".png").exists() and b.unlink()
