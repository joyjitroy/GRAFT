import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import *
import requests
os.environ["EVENTS"] = EVENTS
GOOD = "cifar10_mobilenetv3"


def wait_version(p, tag, t0, timeout=240):
    t_end = now() + timeout
    while now() < t_end:
        t = p.first_time(tag, t0)
        if t: return t
        time.sleep(0.1)
    return None


def gitops_boot(model=GOOD, bump=0, ci_poll=1.0, recon_poll=1.0):
    reset_env(); init_repos(); start_gitops_procs(ci_poll, recon_poll)
    p = Prober(); p.start()
    sha = commit_app(model, bump=bump); t0 = now(); push_app()
    assert wait_version(p, sha[:7], t0), "baseline never served"
    return p, sha[:7]


def stage_durs(evts, run):
    d = {}
    for r in evts:
        if r["event"] == "ci_stage_end" and r.get("run") == run: d["ci_" + r["stage"]] = r["dur"]
    return d


# ---------------- T1 deployment time ----------------
def t1(n=30):
    rows = []
    # manual
    reset_env(); init_repos(); p = Prober(); p.start()
    d0 = f"{WORK}/m_base"; write_model_dir(d0, GOOD); t0, _, rc = manual_deploy(d0, "m000"); wait_version(p, "m000", t0)
    prev = "m000"
    for i in range(1, n + 1):
        model = MODELS[i % 6]; d = f"{WORK}/m{i}"; write_model_dir(d, model); tag = f"m{i:03d}"
        t0, t1_, rc = manual_deploy(d, tag, old_tag=prev)
        te = wait_version(p, tag, t0, 60); evs = read_events(t0)
        steps = {"step_" + r["step"]: r["dur"] for r in evs if r["event"] == "step_end" and r.get("run") == tag}
        dt = p.downtime(t0, te) if te else (None, None)
        rows.append(dict(pipeline="manual", run=i, model=model, ok=bool(te and rc == 0), total_s=round(te - t0, 3) if te else None, script_s=round(t1_ - t0, 3), downtime_s=dt[0], **steps))
        prev = tag; shutil.rmtree(d, ignore_errors=True); time.sleep(1)
    p.stop(); print("manual T1 done", flush=True)
    # gitops
    p, prevtag = gitops_boot()
    for i in range(1, n + 1):
        model = MODELS[i % 6]; sha = commit_app(model, bump=i); tag = sha[:7]
        t0 = now(); push_app(); te = wait_version(p, tag, t0, 240); time.sleep(1.5); evs = read_events(t0)
        ci_trig = next((r["t"] for r in evs if r["event"] == "ci_triggered" and r.get("run") == tag), None)
        det = next((r["t"] for r in evs if r["event"] == "recon_detected" and r["t"] > t0), None)
        sd = {r["event"]: r["t"] for r in evs if r["event"] in ("sync_start", "sync_pulled", "sync_health", "sync_switched", "sync_done") and r.get("tag") == tag}
        ci_commit_end = next((r["t"] for r in evs if r["event"] == "ci_stage_end" and r.get("run") == tag and r["stage"] == "commit"), None)
        row = dict(pipeline="gitops", run=i, model=model, ok=bool(te), total_s=round(te - t0, 3) if te else None, downtime_s=(p.downtime(t0, te)[0] if te else None),
                   ci_poll_lag=round(ci_trig - t0, 3) if ci_trig else None, recon_poll_lag=round(det - ci_commit_end, 3) if (det and ci_commit_end) else None,
                   sync_total=round(sd["sync_done"] - sd["sync_start"], 3) if "sync_done" in sd and "sync_start" in sd else None, **stage_durs(evs, tag))
        rows.append(row); time.sleep(1)
    p.stop(); kill_procs(); write_csv("T1_deploy_time", rows)


# ---------------- T2 rollback ----------------
def t2(n=10):
    rows = []
    bad = dict(BASE_ENV, FAULT_RATE="1.0")
    # manual
    reset_env(); init_repos(); p = Prober(); p.start()
    d = f"{WORK}/mm"; write_model_dir(d, GOOD)
    t0, _, _ = manual_deploy(d, "v1"); wait_version(p, "v1", t0)
    t0, _, _ = manual_deploy(d, "v2", old_tag="v1"); wait_version(p, "v2", t0)
    for i in range(1, n + 1):
        t0, _, _ = manual_deploy(None, "v2", old_tag="v1", skip_build=True, env=bad, run=f"ship{i}"); wait_version(p, "v2", t0, 60); time.sleep(1)
        t0, t1_, rc = manual_deploy(None, "v1", old_tag="v2", skip_build=True, run=f"rb{i}"); te = wait_version(p, "v1", t0, 60)
        rows.append(dict(pipeline="manual", run=i, rollback_s=round(te - t0, 3) if te else None, ok=bool(te), downtime_s=p.downtime(t0, te)[0] if te else None)); time.sleep(1)
    p.stop(); print("manual T2 done", flush=True)
    # gitops
    p, v1 = gitops_boot()
    sha = commit_app(GOOD, bump=1); t0 = now(); push_app(); v2 = sha[:7]
    wait_version(p, v2, t0); time.sleep(1)                      # CI built + deployed v2
    t0 = now(); commit_deploy(tag=v1, env=dict(BASE_ENV)); wait_version(p, v1, t0, 90); time.sleep(2)   # back to v1
    for i in range(1, n + 1):
        t0 = now(); commit_deploy(tag=v2, env=bad); wait_version(p, v2, t0, 90); time.sleep(2)           # ship bad v2 (not timed)
        t0 = now(); sh(f"cd {WORK}/dep && {G} revert --no-edit HEAD && git push -q origin main")         # rollback = git revert
        te = wait_version(p, v1, t0, 90)
        rows.append(dict(pipeline="gitops", run=i, rollback_s=round(te - t0, 3) if te else None, ok=bool(te), downtime_s=p.downtime(t0, te)[0] if te else None)); time.sleep(2)
    p.stop(); kill_procs(); write_csv("T2_rollback", rows)


# ---------------- T3 fault detection ----------------
FAULTS = {"F1": "corrupt model file", "F2": "accuracy regression", "F3": "missing dependency", "F4": "wrong config value", "F5": "missing env var"}


def t3(reps=5):
    rows = []
    # ----- manual -----
    reset_env(); init_repos(); p = Prober(); p.start()
    d = f"{WORK}/mm"; write_model_dir(d, GOOD); t0, _, _ = manual_deploy(d, "mB"); wait_version(p, "mB", t0); cur = "mB"; n = 0
    for F in FAULTS:
        for r in range(1, reps + 1):
            n += 1; tag = f"mF{n}"; fd = f"{WORK}/f{n}"; env = dict(BASE_ENV)
            write_model_dir(fd, GOOD, fault=F if F in ("F1", "F2", "F3") else None)
            if os.path.exists(f"{fd}/app.py") is False and F == "F3": raise SystemExit("F3 app.py missing")
            if F == "F4": env["MODEL_PATH"] = "/app/missing.onnx"
            if F == "F5": env = {}
            t0, t1_, rc = manual_deploy(fd, tag, old_tag=cur, env=env, run=tag)
            detected = rc != 0
            te = None
            # restore baseline with standard procedure
            rt = f"mR{n}"; t2_, t3_, _ = manual_deploy(d, rt, old_tag=tag); te = wait_version(p, rt, t2_, 60); cur = rt
            rows.append(dict(pipeline="manual", fault=F, rep=r, caught_before_traffic=False, detected_by_pipeline=detected, detect_s=round(t1_ - t0, 3) if detected else None,
                             served_faulty=(not detected), outage_s=p.downtime(t0, te)[0] if (te and detected) else 0.0))
            shutil.rmtree(fd, ignore_errors=True); time.sleep(1)
    p.stop(); print("manual T3 done", flush=True)
    # ----- gated manual (same checks as CI, no Git/polling) -----
    reset_env(); init_repos(); p = Prober(); p.start()
    d = f"{WORK}/gm"; write_model_dir(d, GOOD); gd = f"{WORK}/gate"; write_gate_dir(gd, GOOD)
    t0, _, _ = manual_deploy(d, "gB"); wait_version(p, "gB", t0); cur = "gB"; n = 0
    for F in FAULTS:
        for r in range(1, reps + 1):
            n += 1; tag = f"gF{n}"; fd = f"{WORK}/gf{n}"; env = dict(BASE_ENV)
            write_model_dir(fd, GOOD, fault=F if F in ("F1", "F2", "F3") else None)
            if F == "F4": env["MODEL_PATH"] = "/app/missing.onnx"
            if F == "F5": env = {}
            t0, t1_, rc = manual_deploy(fd, tag, old_tag=cur, env=env, run=tag, gated=True, gate_dir=gd)
            fs = next((x.get("step") for x in read_events(t0) if x["event"] == "deploy_failed" and x.get("run") == tag), "none")
            rows.append(dict(pipeline="gated_manual", fault=F, rep=r, caught_before_traffic=rc != 0, detected_by_pipeline=rc != 0, detect_s=round(t1_ - t0, 3) if rc != 0 else None,
                             served_faulty=rc == 0, outage_s=p.downtime(t0, t1_)[0], caught_by=fs))
            if rc == 0:
                rt = f"gR{n}"; manual_deploy(d, rt, old_tag=tag, gated=True, gate_dir=gd, run=rt); cur = rt
            shutil.rmtree(fd, ignore_errors=True); time.sleep(1)
    p.stop(); print("gated T3 done", flush=True)
    # ----- gitops -----
    p, B = gitops_boot()
    sha = commit_app(GOOD, bump=50); t0 = now(); push_app(); B2 = sha[:7]; wait_event(t0, lambda r: r["event"] == "sync_done" and r.get("tag") == B2, 120); time.sleep(1)
    commit_deploy(tag=B, env=dict(BASE_ENV)); time.sleep(8)   # converge back to B
    n = 0
    for F in FAULTS:
        for r in range(1, reps + 1):
            n += 1
            if F in ("F1", "F2", "F3"):
                sha = commit_app(GOOD, fault=F, bump=100 + n); tag = sha[:7]; t0 = now(); push_app()
                ev = wait_event(t0, lambda x: x.get("run") == tag and x["event"] in ("ci_failed", "ci_done"), 150)
                if ev and ev["event"] == "ci_failed":
                    rows.append(dict(pipeline="gitops", fault=F, rep=r, caught_before_traffic=True, detected_by_pipeline=True, detect_s=round(ev["t"] - t0, 3), served_faulty=False, outage_s=p.downtime(t0, now())[0], caught_by=ev["stage"]))
                else:
                    sd = wait_event(t0, lambda x: x["event"] == "sync_done" and x.get("tag") == tag, 90)
                    ok = bool(sd and sd.get("ok"))
                    rows.append(dict(pipeline="gitops", fault=F, rep=r, caught_before_traffic=not ok, detected_by_pipeline=not ok, detect_s=round(sd["t"] - t0, 3) if sd else None, served_faulty=ok, outage_s=p.downtime(t0, now())[0], caught_by="reconciler" if not ok else "none"))
                    commit_deploy(tag=B, env=dict(BASE_ENV)); time.sleep(8)
            else:
                env = dict(BASE_ENV); env["MODEL_PATH"] = "/app/missing.onnx" if F == "F4" else None
                if F == "F5": env = {}
                t0 = now(); commit_deploy(tag=B2, env=env)
                sd = wait_event(t0, lambda x: x["event"] == "sync_done" and x.get("tag") == B2, 90)
                ok = bool(sd and sd.get("ok"))
                rows.append(dict(pipeline="gitops", fault=F, rep=r, caught_before_traffic=not ok, detected_by_pipeline=not ok, detect_s=round(sd["t"] - t0, 3) if sd else None, served_faulty=ok, outage_s=p.downtime(t0, now())[0], caught_by="reconciler" if not ok else "none"))
                commit_deploy(tag=B, env=dict(BASE_ENV)); time.sleep(8)
    p.stop(); kill_procs(); write_csv("T3_faults", rows)


# ---------------- T5 scaling ----------------
def load(url, conc, dur, payload):
    lat, err = [], [0]; stop = time.time() + dur; lock = threading.Lock()
    def w():
        s = requests.Session()
        while time.time() < stop:
            t = time.perf_counter()
            try:
                r = s.post(url, files={"file": ("x.png", payload, "image/png")}, timeout=30); ok = r.status_code == 200
            except Exception: ok = False
            d = (time.perf_counter() - t) * 1000
            with lock:
                if ok: lat.append(d)
                else: err[0] += 1
    th = [threading.Thread(target=w) for _ in range(conc)]
    t0 = time.time(); [x.start() for x in th]; [x.join() for x in th]; el = time.time() - t0
    return lat, err[0], el


def t5(dur=20):
    rows = []; payload = png(); reset_env(); init_repos()
    for model in ("cifar10_mobilenetv3", "cifar10_resnet18"):
        d = f"{WORK}/s_{model}"; write_model_dir(d, model); tag = "s" + model[-4:]; build_image(d, tag)
        for n in (1, 2, 4):
            stop_all_replicas(); start_replicas(tag, n, BASE_ENV)
            names = [cname(tag, i) for i in range(n)]; assert all(healthy(x, tag, 60) for x in names); set_lb(names)
            load(f"http://localhost:{LB_PORT}/predict", 4, 5, payload)  # warm-up
            for c in (1, 10, 50):
                lat, e, el = load(f"http://localhost:{LB_PORT}/predict", c, dur, payload); a = np.array(lat)
                rows.append(dict(model=model, replicas=n, concurrency=c, requests=len(lat), errors=e, throughput_rps=round(len(lat) / el, 2),
                                 mean_ms=round(a.mean(), 1), p50_ms=round(np.percentile(a, 50), 1), p95_ms=round(np.percentile(a, 95), 1)))
                print(rows[-1], flush=True)
    write_csv("T5_scaling", rows)


def t1g(n=30):
    rows = []; reset_env(); init_repos(); p = Prober(); p.start()
    d0 = f"{WORK}/m_base"; write_model_dir(d0, GOOD); t0, _, _ = manual_deploy(d0, "g000"); wait_version(p, "g000", t0); prev = "g000"
    for i in range(1, n + 1):
        model = MODELS[i % 6]; d = f"{WORK}/g{i}"; write_model_dir(d, model); gd = f"{WORK}/gate{i}"; write_gate_dir(gd, model); tag = f"g{i:03d}"
        t0, t1_, rc = manual_deploy(d, tag, old_tag=prev, gated=True, gate_dir=gd); te = wait_version(p, tag, t0, 60); evs = read_events(t0)
        steps = {"step_" + r["step"]: r["dur"] for r in evs if r["event"] == "step_end" and r.get("run") == tag}
        rows.append(dict(pipeline="gated_manual", run=i, model=model, ok=bool(te and rc == 0), total_s=round(te - t0, 3) if te else None, script_s=round(t1_ - t0, 3), downtime_s=p.downtime(t0, te)[0] if te else None, **steps))
        prev = tag; shutil.rmtree(d, ignore_errors=True); shutil.rmtree(gd, ignore_errors=True); time.sleep(1)
    p.stop(); write_csv("T1_gated_manual", rows)


def t1poll(polls=(10, 30), n=8):
    rows = []
    for poll in polls:
        p, prevtag = gitops_boot(ci_poll=poll, recon_poll=poll)
        for i in range(1, n + 1):
            model = MODELS[i % 6]; sha = commit_app(model, bump=i); tag = sha[:7]; t0 = now(); push_app(); te = wait_version(p, tag, t0, 400); time.sleep(poll + 2)
            rows.append(dict(poll_s=poll, run=i, model=model, ok=bool(te), total_s=round(te - t0, 3) if te else None))
        p.stop(); kill_procs()
    write_csv("T1_poll_sensitivity", rows)


if __name__ == "__main__":
    for name in sys.argv[1:]:
        print("=== running", name, flush=True); globals()[name]()
