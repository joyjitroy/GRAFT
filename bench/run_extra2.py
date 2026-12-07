"""Essential extra tests: T6 faults outside the checks' design, T7 drift with GitOps self-heal."""
import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_tests import *
import onnx, requests
from onnx import numpy_helper
MEAN = np.array([0.485, 0.456, 0.406], np.float32).reshape(1, 3, 1, 1); STD = np.array([0.229, 0.224, 0.225], np.float32).reshape(1, 3, 1, 1)
VAL = dict(np.load(f"{ROOT}/models/{GOOD}_val.npz"))


def write_model_dir2(d, fault=None):
    if fault == "F6":   # subtle accuracy drop: Gaussian noise on last Gemm weights (about 5 points, inside the 10-point tolerance)
        write_model_dir(d, GOOD)
        m = onnx.load(f"{d}/model.onnx"); g = [n for n in m.graph.node if n.op_type == "Gemm"][-1]
        inits = {i.name: i for i in m.graph.initializer}; w = numpy_helper.to_array(inits[g.input[1]])
        w2 = w + np.random.RandomState(7).randn(*w.shape).astype(np.float32) * w.std() * 2.0
        inits[g.input[1]].CopyFrom(numpy_helper.from_array(w2, g.input[1])); onnx.save(m, f"{d}/model.onnx")
    elif fault == "F7":  # preprocessing mismatch: serving code reads channels in BGR order
        write_model_dir(d, GOOD)
        s = open(f"{ROOT}/service/app.py").read()
        a = "np.asarray(img, dtype=np.float32).transpose(2, 0, 1)[None]"; assert a in s
        open(f"{d}/app.py", "w").write(s.replace(a, "np.asarray(img, dtype=np.float32)[:, :, ::-1].transpose(2, 0, 1)[None]"))
    else:
        write_model_dir(d, GOOD)


def served_acc(n=100):
    ok = 0
    for i in range(n):
        im = np.clip(((VAL["x"][i:i + 1] * STD + MEAN) * 255).round(), 0, 255).astype(np.uint8)[0].transpose(1, 2, 0)
        b = io.BytesIO(); Image.fromarray(im).save(b, "PNG")
        try:
            r = requests.post(f"http://localhost:{LB_PORT}/predict", files={"file": ("x.png", b.getvalue(), "image/png")}, timeout=5)
            ok += int(r.status_code == 200 and r.json()["class"] == int(VAL["y"][i]))
        except Exception: pass
    return ok / n


KINDS = os.environ.get("KINDS", "D1,D2").split(",")
FA = {"F6": "accuracy drop inside tolerance", "F7": "preprocessing mismatch"}


def t6(reps=5):
    rows = []
    for pipe in ("manual", "gated_manual"):
        gated = pipe == "gated_manual"
        reset_env(); init_repos(); p = Prober(); p.start()
        d = f"{WORK}/b"; write_model_dir(d, GOOD); gd = f"{WORK}/gate"; write_gate_dir(gd, GOOD)
        t0, _, _ = manual_deploy(d, "B0", gated=gated, gate_dir=gd); wait_version(p, "B0", t0); cur = "B0"; base_acc = served_acc(); n = 0
        for F in FA:
            for r in range(1, reps + 1):
                n += 1; tag = f"X{n}"; fd = f"{WORK}/x{n}"; write_model_dir2(fd, F)
                t0, t1_, rc = manual_deploy(fd, tag, old_tag=cur, gated=gated, gate_dir=gd, run=tag)
                dep = rc == 0; sa = served_acc() if dep else None
                rows.append(dict(pipeline=pipe, fault=F, rep=r, deployed=dep, served_acc=sa, baseline_acc=base_acc))
                print(rows[-1], flush=True)
                if dep:
                    cur = tag; rt = f"R{n}"; manual_deploy(d, rt, old_tag=cur, gated=gated, gate_dir=gd, run=rt); cur = rt
                shutil.rmtree(fd, ignore_errors=True); time.sleep(1)
        p.stop()
    p, B = gitops_boot(); n = 0; base_acc = served_acc()
    for F in FA:
        for r in range(1, reps + 1):
            n += 1; fd = f"{WORK}/gx{n}"; write_model_dir2(fd, F)
            w = f"{WORK}/app"
            sha = commit_app(GOOD, bump=200 + n)       # normal commit, then overlay the faulty artefacts
            shutil.rmtree(f"{w}/model", ignore_errors=True); shutil.copytree(fd, f"{w}/model")
            if os.path.exists(f"{w}/model/app.py"): shutil.move(f"{w}/model/app.py", f"{w}/app.py")
            sh(f"cd {w} && {G} add -A && {G} commit -qm 'fault-{F}-{n}'"); sha = sh(f"cd {w} && git rev-parse HEAD").stdout.strip(); tag = sha[:7]
            t0 = now(); push_app()
            ev = wait_event(t0, lambda x: x.get("run") == tag and x["event"] in ("ci_failed", "ci_done"), 150)
            if ev and ev["event"] == "ci_failed":
                rows.append(dict(pipeline="gitops", fault=F, rep=r, deployed=False, served_acc=None, baseline_acc=base_acc, caught_by=ev.get("stage")))
            else:
                sd = wait_event(t0, lambda x: x["event"] == "sync_done" and x.get("tag") == tag, 90); dep = bool(sd and sd.get("ok"))
                rows.append(dict(pipeline="gitops", fault=F, rep=r, deployed=dep, served_acc=served_acc() if dep else None, baseline_acc=base_acc))
                commit_deploy(tag=B, env=dict(BASE_ENV)); time.sleep(8)
            print(rows[-1], flush=True); shutil.rmtree(fd, ignore_errors=True)
    p.stop(); kill_procs(); write_csv("T6_beyond_checks", rows)


# ---------------- T7 drift ----------------
class PredProbe(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True); self.s = []; self.h = threading.Event()
    def run(self):
        pl = png()
        while not self.h.is_set():
            t = now()
            try: ok = requests.post(f"http://localhost:{LB_PORT}/predict", files={"file": ("x.png", pl, "image/png")}, timeout=3).status_code == 200
            except Exception: ok = False
            self.s.append((t, ok)); time.sleep(0.05)
    def stop(self): self.h.set(); self.join(3)
    def errs(self, a, b): return sum(1 for t, ok in self.s if a <= t <= b and not ok), sum(1 for t, ok in self.s if a <= t <= b)


def state_ok(tag, n, env=BASE_ENV):
    sys.path.insert(0, f"{ROOT}/gitops")
    import importlib; rc = importlib.import_module("reconciler")
    return not rc.drifted(tag, n, env)


def inject(kind, tag):
    t = now()                                                   # drift starts when the injection starts
    if kind == "D1": sh(f"docker rm -f {cname(tag, 0)}"); return t     # replica lost
    # D2: out-of-band hot-fix: a replica with an extra setting (FAULT_RATE) is swapped in and the load balancer is reloaded by hand
    sh(f"docker run -d --network {NET} --cpus 1.0 --name tmp-{tag} -e VERSION={tag} -e MODEL_PATH=/app/model.onnx -e FAULT_RATE=1.0 {image(tag)}")
    assert healthy(f"tmp-{tag}", tag, 30)
    t = now()
    sh(f"docker rm -f {cname(tag, 0)} && docker rename tmp-{tag} {cname(tag, 0)}")
    for _ in range(50):                                          # the renamed container's DNS alias appears after a short delay
        try: set_lb([cname(tag, i) for i in range(2)]); break
        except RuntimeError: time.sleep(0.1)
    return t


def t7(reps=5, window=30):
    rows = []; os.environ["SELFHEAL"] = "1"
    p, B = gitops_boot(); pp = PredProbe(); pp.start(); time.sleep(2)
    for kind in KINDS:
        for r in range(1, reps + 1):
            assert state_ok(B, 2); ti = inject(kind, B)
            ev = wait_event(ti, lambda x: x["event"] == "heal_done", 90); time.sleep(3)
            det = next((x["t"] for x in read_events(ti) if x["event"] == "drift_detected"), None)
            e, tot = pp.errs(ti, ev["t"]) if ev else (None, None)
            rows.append(dict(pipeline="gitops_selfheal", drift=kind, rep=r, repaired=bool(ev and ev.get("ok") and state_ok(B, 2)), detect_s=round(det - ti, 3) if det else None,
                             repair_s=round(ev["t"] - ti, 3) if ev else None, operator_actions=0, errors=e, probes=tot)); print(rows[-1], flush=True); time.sleep(3)
    pp.stop(); p.stop(); kill_procs(); os.environ["SELFHEAL"] = "0"
    reset_env(); init_repos(); p = Prober(); p.start()
    d = f"{WORK}/b"; write_model_dir(d, GOOD); gd = f"{WORK}/gate"; write_gate_dir(gd, GOOD)
    t0, _, _ = manual_deploy(d, "G0", gated=True, gate_dir=gd); wait_version(p, "G0", t0); cur = "G0"; pp = PredProbe(); pp.start(); time.sleep(2); n = 0
    for kind in KINDS:
        for r in range(1, reps + 1):
            n += 1; ti = inject(kind, cur); time.sleep(window)
            still = not state_ok(cur, 2); tw = now(); time.sleep(4); e, tot = pp.errs(ti, tw)
            tag = f"G{n}"; t0, t1_, rc = manual_deploy(d, tag, old_tag=cur, gated=True, gate_dir=gd, run=tag); te = wait_version(p, tag, t0, 60)
            time.sleep(4); e2, tot2 = pp.errs(ti, te or now()); cur = tag
            rows.append(dict(pipeline="gated_manual", drift=kind, rep=r, repaired=False, still_drifted_after_window=still, window_s=window, errors=e, probes=tot,
                             operator_actions=1, rerun_s=round(te - t0, 3) if te else None, errors_through_rerun=e2, probes_through_rerun=tot2)); print(rows[-1], flush=True); time.sleep(2)
    pp.stop(); p.stop(); write_csv("T7_drift" + ("" if len(KINDS) == 2 else "_" + KINDS[0]), rows)


if __name__ == "__main__":
    for name in sys.argv[1:]:
        print("=== running", name, flush=True); globals()[name]()
