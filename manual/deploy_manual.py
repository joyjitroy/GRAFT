"""Scripted version of the manual workflow (build -> push -> stop old -> run new -> configure LB -> smoke test).
Each step is timed. No automated tests, gate or rollback. Human think/typing time is NOT included (lower bound)."""
import argparse, io, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from common import *
from PIL import Image
from checks import *

P = "manual"
ap = argparse.ArgumentParser()
ap.add_argument("--model-dir"); ap.add_argument("--tag", required=True)
ap.add_argument("--replicas", type=int, default=2); ap.add_argument("--env", action="append", default=[])
ap.add_argument("--gated", action="store_true"); ap.add_argument("--gate-dir", default="")
ap.add_argument("--old-tag", default=""); ap.add_argument("--skip-build", action="store_true"); ap.add_argument("--run", default="")
a = ap.parse_args()
run = a.run or a.tag
env = dict(e.split("=", 1) for e in a.env)


def step(name, fn):
    t0 = log(P, "step_start", run=run, step=name)
    try:
        fn(); log(P, "step_end", run=run, step=name, ok=True, dur=round(now() - t0, 3)); return True
    except Exception as e:
        log(P, "step_end", run=run, step=name, ok=False, dur=round(now() - t0, 3), err=str(e)[:200]); return False


def build():
    if not a.skip_build: build_image(a.model_dir, a.tag)
def push():
    if not a.skip_build: push_image(a.tag)
    else: pull_image(a.tag)
def stop_old():
    if a.old_tag: stop_replicas(a.old_tag)
def run_new():
    stop_replicas(a.tag); start_replicas(a.tag, a.replicas, env)
def lb():
    set_lb([cname(a.tag, i) for i in range(a.replicas)])
def smoke():
    ok = healthy(cname(a.tag, 0), a.tag, timeout=20)
    assert ok, "health check failed"
    b = io.BytesIO(); Image.new("RGB", (32, 32), (120, 60, 30)).save(b, "PNG")
    assert smoke_predict(f"http://localhost:{LB_PORT}", b.getvalue()), "predict failed"

log(P, "deploy_start", run=run, tag=a.tag, gated=a.gated)
if a.gated:   # scripted pipeline with the same checks as CI, health-gated blue/green, no Git, no polling
    def run_alongside():
        stop_replicas(a.tag); start_replicas(a.tag, a.replicas, env)
    def health():
        assert all(healthy(cname(a.tag, i), a.tag, timeout=30) for i in range(a.replicas)), "new replicas unhealthy"
    def switch():
        set_lb([cname(a.tag, i) for i in range(a.replicas)])
    def finish():
        if a.old_tag and a.old_tag != a.tag: stop_replicas(a.old_tag)
    seq = [("test", lambda: check_unit(a.model_dir)), ("gate", lambda: check_gate(a.model_dir, a.gate_dir)), ("build", build), ("smoke", lambda: check_smoke(a.tag)),
           ("push", push), ("run_new", run_alongside), ("health", health), ("lb_config", switch), ("stop_old", finish)]
else:
    seq = [("build", build), ("push", push), ("stop_old", stop_old), ("run_new", run_new), ("lb_config", lb), ("smoke", smoke)]
for name, fn in seq:
    if not step(name, fn):
        if a.gated: stop_replicas(a.tag)
        log(P, "deploy_failed", run=run, step=name); sys.exit(1)
log(P, "deploy_done", run=run)
