"""Measure the player on simulated runs: python -m automation.gambit.sim --levels 104 108 --runs 100"""
import argparse
import ctypes
import math
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor

from automation.gambit.engine import HERE, new_state

_lua = None


def play(job):
    global _lua
    if _lua is None:
        _lua = new_state()
        for f in ("policy.lua", "sim.lua"):
            _lua.execute((HERE / f).read_text(encoding="utf8"), name="@" + f)
    level, seed, stop, trace, params = job
    for k, v in params.items():
        _lua.globals().Params[k] = v
    t = time.time()
    r = dict(_lua.globals().PlayRun(level, seed, stop, trace))
    return {**r, "sec": time.time() - t}


def _low_priority():
    """Don't slow a game that is running."""
    k = ctypes.windll.kernel32
    k.SetPriorityClass(ctypes.c_void_p(k.GetCurrentProcess()), 0x40)  # IDLE_PRIORITY_CLASS


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--levels", type=int, nargs="+", default=[108])
    ap.add_argument("--runs", type=int, default=64)
    ap.add_argument("--seed", type=int, default=1000)
    ap.add_argument("--stop-after", type=int, help="count clearing this round as the win (default: last normal round)")
    ap.add_argument("--workers", type=int, default=10)
    ap.add_argument("--trace", action="store_true", help="play one run and print every decision")
    ap.add_argument("--set", nargs="*", default=[], metavar="PARAM=VALUE")
    a = ap.parse_args()
    params = {k: float(v) if "." in v else int(v) for k, v in (x.split("=") for x in a.set)}
    if a.trace:
        print(play((a.levels[0], a.seed, a.stop_after, True, params)))
        return
    jobs = [(lv, a.seed + i, a.stop_after, False, params) for lv in a.levels for i in range(a.runs)]
    with ProcessPoolExecutor(a.workers, initializer=_low_priority) as ex:
        res = list(ex.map(play, jobs))
    for lv in a.levels:
        rs = [r for r in res if r["level"] == lv]
        wins, n = sum(r["win"] for r in rs), len(rs)
        p = wins / n
        lost = Counter(r["round"] for r in rs if not r["win"])
        print(f"level {lv}: {wins}/{n} = {p:.0%} (+-{1.96 * math.sqrt(p * (1 - p) / n):.0%}) to round {rs[0]['last']}; "
              f"lost at {dict(sorted(lost.items()))}; {sum(r['sec'] for r in rs) / n:.1f}s/run", flush=True)


if __name__ == "__main__":
    main()
