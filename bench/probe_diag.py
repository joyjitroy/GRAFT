import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_tests import *
def diag(n=30):
    p, prev = gitops_boot(); rows = []
    for i in range(1, n + 1):
        model = MODELS[i % 6]; sha = commit_app(model, bump=300 + i); tag = sha[:7]; t0 = now(); push_app(); te = wait_version(p, tag, t0, 240); time.sleep(2)
        ev = {r["event"]: r["t"] for r in read_events(t0) if r.get("tag") == tag and r["event"].startswith("sync_")}
        fails = [t for t, st, v in p.samples if t0 <= t <= now() and st != 200]
        sw, done = ev.get("sync_switched"), ev.get("sync_done")
        rows.append(dict(run=i, model=model, fails=len(fails), rel_to_switch=[round(t - sw, 3) for t in fails] if sw else None, switch_to_done=round(done - sw, 3) if sw and done else None))
        print(rows[-1], flush=True); time.sleep(1)
    p.stop(); kill_procs(); write_csv("diag_probe_failures", rows)
diag()
