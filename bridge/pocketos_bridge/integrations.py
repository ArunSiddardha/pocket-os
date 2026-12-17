"""Your own services, as small Python files in data/integrations. How to write one is in docs/MAKE_IT_YOURS.md.

A file may define either or both:
    events()    -> [{"title": str, "start": ISO time, "end": ISO time or None}]     shown on Home and in Briefing
    briefing()  -> (heading, [lines])                                               a section in Briefing
They run on the Mac with your own rights, so use only files you have read. Nothing here comes from the reader."""
import importlib.util

from . import config, sources

KEEP = 300      # seconds an answer is used before the file is asked again


def _ask(what: str) -> list:
    """Every file's answer to `what`. One that fails is reported in the log and left out."""
    def run():
        out = []
        for f in sorted((config.DATA / "integrations").glob("*.py")):
            try:
                spec = importlib.util.spec_from_file_location("pocketos_integration_" + f.stem, f)
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                if hasattr(module, what):
                    out.append(getattr(module, what)())
            except Exception as e:
                print(f"Integration {f.name} failed in {what}(): {type(e).__name__}: {e}", flush=True)
        return out
    return sources.cached("integrations." + what, KEEP, run, stale=3600)


def events() -> list:
    return [e for got in _ask("events") if isinstance(got, (list, tuple)) for e in got if isinstance(e, dict)]


def sections() -> list:
    """(heading, lines) pairs with something in them."""
    out = []
    for got in _ask("briefing"):
        if isinstance(got, (list, tuple)) and len(got) == 2 and isinstance(got[1], (list, tuple)) and got[1]:
            out.append((str(got[0])[:60], [str(x)[:200] for x in got[1]][:12]))
    return out
