"""GitOps reconciler (Argo CD-equivalent): polls the deploy repo, converges running replicas to desired.json with health-gated blue/green switch."""
import json, os, sys, tempfile, time, shutil
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from common import *

DEPLOY = os.path.join(ROOT, "repos", "deploy.git")
POLL = float(os.environ.get("RECON_POLL", "1.0"))
HEALTH_TIMEOUT = float(os.environ.get("HEALTH_TIMEOUT", "30"))
P = "gitops"
SELFHEAL = os.environ.get("SELFHEAL", "0") == "1"
cur = {"tag": None, "replicas": 0}


def drifted_idx(tag, n, env):
    """Indices of replicas that differ from the desired state (missing, stopped, or managed env keys changed)."""
    want = {"VERSION": tag, **{k: str(v) for k, v in env.items()}}
    bad = []
    for i in range(n):
        r = sh("docker inspect -f '{{.State.Running}}|{{json .Config.Env}}' " + cname(tag, i), check=False)
        if r.returncode != 0 or not r.stdout.startswith("true|"):
            bad.append(i); continue
        have = dict(e.split("=", 1) for e in json.loads(r.stdout.split("|", 1)[1]) if "=" in e)
        if any(have.get(k) != want.get(k) for k in set(want) | {"FAULT_RATE"}):
            bad.append(i)
    return bad


def drifted(tag, n, env):
    return bool(drifted_idx(tag, n, env))


def heal(tag, n, env):
    """Self-heal: recreate only the drifted replicas, wait for health, reload the load balancer."""
    log(P, "heal_start", tag=tag)
    try:
        envs = {"VERSION": tag, **env}
        for i in drifted_idx(tag, n, env):
            sh(f"docker rm -f {cname(tag, i)}", check=False)
            e = " ".join(f"-e {k}={v}" for k, v in envs.items())
            sh(f"docker run -d --network {NET} --cpus 1.0 --name {cname(tag, i)} {e} {image(tag)}")
        names = [cname(tag, i) for i in range(n)]
        ok = all(healthy(nm, tag, timeout=HEALTH_TIMEOUT) for nm in names)
        if ok: set_lb(names)
        log(P, "heal_done", tag=tag, ok=ok)
    except Exception as e:
        log(P, "heal_done", tag=tag, ok=False, err=str(e)[:200])


def converge(desired, sha):
    global cur
    tag, n, env = desired["tag"], desired["replicas"], desired.get("env", {})
    if cur["tag"] == tag and cur["replicas"] == n:
        return
    log(P, "sync_start", tag=tag, sha=sha)
    old = cur["tag"]
    try:
        pull_image(tag)
        log(P, "sync_pulled", tag=tag)
        stop_replicas(tag) if tag != old else None
        start_replicas(tag, n, env)
        names = [cname(tag, i) for i in range(n)]
        ok = all(healthy(nm, tag, timeout=HEALTH_TIMEOUT) for nm in names)
        log(P, "sync_health", tag=tag, ok=ok)
        if not ok:
            raise RuntimeError("new replicas unhealthy")
        set_lb(names)
        log(P, "sync_switched", tag=tag)
        if old and old != tag:
            stop_replicas(old)
        cur = {"tag": tag, "replicas": n}
        log(P, "sync_done", tag=tag, ok=True)
    except Exception as e:
        stop_replicas(tag) if tag != old else None
        log(P, "sync_done", tag=tag, ok=False, err=str(e)[:200])
        cur_fail = True


if __name__ == "__main__":
    work = tempfile.mkdtemp(prefix="recon_")
    sh(f"git clone -q {DEPLOY} {work}/d")
    # adopt whatever is currently serving
    code, v = lb_version()
    if code == 200:
        cur["tag"] = v
        cur["replicas"] = int(sh("docker ps -q --filter name=^svc-" + v + "-", check=False).stdout.split().__len__())
    last = None
    print("reconciler started; adopted", cur, flush=True)
    while True:
        sh(f"git -C {work}/d fetch -q origin && git -C {work}/d reset -q --hard origin/main", check=False)
        sha = sh(f"git -C {work}/d rev-parse HEAD").stdout.strip()
        if sha != last:
            last = sha
            log(P, "recon_detected", sha=sha)
            converge(json.load(open(f"{work}/d/desired.json")), sha)
        elif SELFHEAL and cur["tag"]:
            d = json.load(open(f"{work}/d/desired.json"))
            if d["tag"] == cur["tag"] and drifted(d["tag"], d["replicas"], d.get("env", {})):
                log(P, "drift_detected", tag=d["tag"]); heal(d["tag"], d["replicas"], d.get("env", {}))
        time.sleep(POLL)
