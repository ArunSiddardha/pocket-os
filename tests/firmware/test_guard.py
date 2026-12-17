"""Checks the upload guard's logic with a stand-in for PlatformIO. Runs no build tool and touches no device."""
from pathlib import Path

SRC = (Path(__file__).resolve().parents[2] / "firmware/scripts/pocketos_guard.py").read_text()


class Env:
    def __init__(self): self.vars = {}
    def Exit(self, code): raise SystemExit(code)
    def Replace(self, **kw): self.vars.update(kw)


def run(targets):
    env = Env()
    try:
        exec(compile(SRC, "guard", "exec"), {"Import": lambda *_: None, "env": env, "COMMAND_LINE_TARGETS": targets})
    except SystemExit as e:
        return e.code, env
    return 0, env


for t in ("upload", "erase", "uploadfs", "program", "bootloader"):
    assert run([t])[0] == 1, t
code, env = run([])
assert code == 0 and env.vars["UPLOADER"] == "false" and "exit 1" in env.vars["UPLOADCMD"]
print("guard ok")
