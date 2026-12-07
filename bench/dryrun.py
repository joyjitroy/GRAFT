import sys, os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import *
os.environ["EVENTS"] = EVENTS
reset_env(); init_repos(); sh("docker rm -f registry_x", check=False)
# baseline via manual
d = f"{WORK}/m0"; write_model_dir(d, "cifar10_mobilenetv3")
t0, t1, rc = manual_deploy(d, "m000"); print("manual rc", rc, round(t1 - t0, 1), flush=True)
print(lb_version())
# gitops
start_gitops_procs()
sha = commit_app("cifar10_mobilenetv3", bump=1); t0 = now(); push_app()
tag = sha[:7]; p = Prober(); p.start()
t_end = None
for _ in range(900):
    t_end = p.first_time(tag, t0)
    if t_end: break
    time.sleep(0.2)
p.stop(); print("gitops total", t_end and round(t_end - t0, 2), flush=True)
for r in read_events(t0): print(r["event"], r.get("stage") or r.get("step") or "", r.get("dur", ""), r.get("ok", ""), round(r["t"] - t0, 2))
kill_procs()
