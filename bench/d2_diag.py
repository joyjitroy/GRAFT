import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_extra2 import *
class P2(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True); self.s = []; self.h = threading.Event()
    def run(self):
        pl = png()
        while not self.h.is_set():
            t = now()
            try:
                r = requests.post(f"http://localhost:{LB_PORT}/predict", files={"file": ("x.png", pl, "image/png")}, timeout=3)
                st, up = r.status_code, r.headers.get("X-Upstream", "")
            except Exception:
                st, up = 0, ""
            self.s.append((t, now(), st, up)); time.sleep(0.05)
    def stop(self): self.h.set(); self.join(3)
def summarize(pp, a, b, fip, hip):
    w = [x for x in pp.s if a <= x[0] <= b]
    f = [x for x in w if fip in x[3]]; h = [x for x in w if hip in x[3] and fip not in x[3]]
    return dict(probes=len(w), errors=sum(1 for x in w if x[2] != 200), status0=sum(1 for x in w if x[2] == 0),
                to_faulty=len(f), err_faulty=sum(1 for x in f if x[2] != 200), to_healthy=len(h), err_healthy=sum(1 for x in h if x[2] != 200),
                no_upstream=sum(1 for x in w if not x[3]), mean_probe_s=round(sum(x[1] - x[0] for x in w) / max(len(w), 1), 3))
def d2(reps=5):
    rows = []; os.environ["SELFHEAL"] = "1"
    p, B = gitops_boot(); pp = P2(); pp.start(); time.sleep(3)
    for r in range(1, reps + 1):
        ti = inject("D2", B); fip, hip = container_ip(cname(B, 0)), container_ip(cname(B, 1))
        ev = wait_event(ti, lambda x: x["event"] == "heal_done", 90); time.sleep(3)
        rows.append(dict(pipeline="gitops_selfheal", rep=r, window_s=round(ev["t"] - ti, 3) if ev else None, **summarize(pp, ti, ev["t"] if ev else ti + 5, fip, hip))); print(rows[-1], flush=True); time.sleep(3)
    pp.stop(); p.stop(); kill_procs(); os.environ["SELFHEAL"] = "0"
    reset_env(); init_repos(); p = Prober(); p.start()
    d = f"{WORK}/b"; write_model_dir(d, GOOD); gd = f"{WORK}/gate"; write_gate_dir(gd, GOOD)
    t0, _, _ = manual_deploy(d, "G0", gated=True, gate_dir=gd); wait_version(p, "G0", t0); cur = "G0"; pp = P2(); pp.start(); time.sleep(3)
    for r in range(1, reps + 1):
        ti = inject("D2", cur); fip, hip = container_ip(cname(cur, 0)), container_ip(cname(cur, 1)); time.sleep(30); tw = now(); time.sleep(4)
        rows.append(dict(pipeline="gated_manual", rep=r, window_s=30, **summarize(pp, ti, tw, fip, hip))); print(rows[-1], flush=True)
        tag = f"G{r}"; manual_deploy(d, tag, old_tag=cur, gated=True, gate_dir=gd, run=tag); cur = tag; time.sleep(3)
    pp.stop(); p.stop(); write_csv("diag_D2_attribution", rows)
d2()
