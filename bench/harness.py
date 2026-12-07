import json, os, sys, shutil, subprocess, time, io, random, csv, threading, statistics
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from common import *
import numpy as np
from PIL import Image

REPOS = os.path.join(ROOT, "repos"); WORK = os.path.join(ROOT, "work"); RES = os.path.join(ROOT, "results")
APP = os.path.join(REPOS, "app.git"); DEP = os.path.join(REPOS, "deploy.git")
MODELS = ["cifar10_mobilenetv3", "cifar10_resnet18", "pathmnist_mobilenetv3", "pathmnist_resnet18", "gtsrb_mobilenetv3", "gtsrb_resnet18"]
BASE_ENV = {"MODEL_PATH": "/app/model.onnx"}
G = "git -c user.email=b@x -c user.name=bench"
procs = []


def png():
    b = io.BytesIO(); Image.new("RGB", (64, 64), (90, 120, 40)).save(b, "PNG"); return b.getvalue()


def kill_procs():
    for p in procs:
        p.terminate()
    for p in procs:
        try: p.wait(5)
        except Exception: p.kill()
    procs.clear()


def reset_env():
    kill_procs()
    stop_all_replicas()
    sh("docker rm -f lb", check=False)
    ids = sh("docker images localhost:5000/svc -q", check=False).stdout.split()
    if ids: sh("docker rmi -f " + " ".join(set(ids)), check=False)
    for d in (REPOS, WORK):
        shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
    open(os.path.join(STATE, "nginx.conf"), "w").write(lb_conf(["127.0.0.1"]))


def init_repos():
    sh(f"git init -q --bare -b main {APP}"); sh(f"git init -q --bare -b main {DEP}")
    sh(f"git clone -q {APP} {WORK}/app 2>/dev/null"); sh(f"git clone -q {DEP} {WORK}/dep 2>/dev/null")
    json.dump({"tag": "none", "replicas": 2, "env": BASE_ENV}, open(f"{WORK}/dep/desired.json", "w"), indent=1)
    sh(f"cd {WORK}/dep && git checkout -q -B main && {G} add -A && {G} commit -qm init && git push -q origin main")


def write_model_dir(d, model, fault=None, bump=0):
    """Populate directory d with model.onnx/model.json (+ fault variants)."""
    os.makedirs(d, exist_ok=True)
    shutil.copy(f"{ROOT}/models/{model}.onnx", f"{d}/model.onnx"); shutil.copy(f"{ROOT}/models/{model}.json", f"{d}/model.json")
    if fault == "F1":   # corrupt/truncated model file
        b = open(f"{d}/model.onnx", "rb").read(); open(f"{d}/model.onnx", "wb").write(b[: int(len(b) * 0.6)])
    elif fault == "F2":  # real accuracy regression: permute output units of the last Gemm (label-mapping bug)
        import onnx
        from onnx import numpy_helper
        m = onnx.load(f"{d}/model.onnx"); g = [n for n in m.graph.node if n.op_type == "Gemm"][-1]
        inits = {i.name: i for i in m.graph.initializer}
        w = numpy_helper.to_array(inits[g.input[1]]); bias = numpy_helper.to_array(inits[g.input[2]])
        axis0 = w.shape[0] if w.shape[0] == bias.shape[0] else None
        p = np.random.RandomState(1).permutation(bias.shape[0])
        w2 = w[p] if axis0 else w[:, p]
        inits[g.input[1]].CopyFrom(numpy_helper.from_array(w2, g.input[1])); inits[g.input[2]].CopyFrom(numpy_helper.from_array(bias[p], g.input[2]))
        onnx.save(m, f"{d}/model.onnx")
    elif fault == "F3":  # missing dependency
        s = open(f"{ROOT}/service/app.py").read(); open(f"{d}/app.py", "w").write("import cv2\n" + s)


def commit_app(model, fault=None, bump=0):
    """Commit a model version into the app repo and push; returns sha."""
    w = f"{WORK}/app"
    shutil.rmtree(f"{w}/model", ignore_errors=True)
    for f in ("app.py", "gate.json", "val.npz", "BUMP"):
        if os.path.exists(f"{w}/{f}"): os.remove(f"{w}/{f}")
    write_model_dir(f"{w}/model", model, fault, bump)
    if os.path.exists(f"{w}/model/app.py"): shutil.move(f"{w}/model/app.py", f"{w}/app.py")
    meta = json.load(open(f"{ROOT}/models/{model}.json"))
    json.dump({"min_acc": round(meta["val_acc"] - 0.10, 2)}, open(f"{w}/gate.json", "w"))
    shutil.copy(f"{ROOT}/models/{model}_val.npz", f"{w}/val.npz"); open(f"{w}/BUMP", "w").write(str(bump) + str(time.time()))
    sh(f"cd {w} && git checkout -q -B main && {G} add -A && {G} commit -qm 'model-{model}-{fault}-{bump}'")
    sha = sh(f"cd {w} && git rev-parse HEAD").stdout.strip()
    return sha


def push_app():
    sh(f"cd {WORK}/app && git push -q origin main")


def commit_deploy(tag=None, env=None, replicas=None):
    w = f"{WORK}/dep"
    sh(f"cd {w} && git fetch -q origin && git reset -q --hard origin/main")
    d = json.load(open(f"{w}/desired.json"))
    if tag is not None: d["tag"] = tag
    if env is not None: d["env"] = env
    if replicas is not None: d["replicas"] = replicas
    json.dump(d, open(f"{w}/desired.json", "w"), indent=1)
    sh(f"cd {w} && {G} commit -qam 'set-{d[chr(116)+chr(97)+chr(103)]}' && git push -q origin main")


def start_gitops_procs(ci_poll=1.0, recon_poll=1.0):
    global POLLS; POLLS = (ci_poll, recon_poll)
    env = dict(os.environ, CI_POLL=str(ci_poll), RECON_POLL=str(recon_poll), EVENTS=EVENTS)
    for s in ("ci_runner", "reconciler"):
        procs.append(subprocess.Popen([sys.executable, f"{ROOT}/gitops/{s}.py"], env=env, stdout=open(f"{STATE}/{s}.log", "w"), stderr=subprocess.STDOUT))
    time.sleep(2)


def read_events(since):
    out = []
    for l in open(EVENTS):
        r = json.loads(l)
        if r["t"] >= since: out.append(r)
    return out


def wait_event(since, pred, timeout=180):
    t_end = now() + timeout
    while now() < t_end:
        for r in read_events(since):
            if pred(r): return r
        time.sleep(0.2)
    return None


def manual_deploy(model_dir, tag, old_tag="", replicas=2, env=None, skip_build=False, run="", gated=False, gate_dir=""):
    env = BASE_ENV if env is None else env
    cmd = [sys.executable, f"{ROOT}/manual/deploy_manual.py", "--tag", tag, "--replicas", str(replicas), "--run", run or tag]
    if model_dir: cmd += ["--model-dir", model_dir]
    if old_tag: cmd += ["--old-tag", old_tag]
    if skip_build: cmd += ["--skip-build"]
    if gated: cmd += ["--gated", "--gate-dir", gate_dir]
    for k, v in env.items(): cmd += ["--env", f"{k}={v}"]
    t0 = now(); r = subprocess.run(cmd, capture_output=True, text=True, env=dict(os.environ, EVENTS=EVENTS))
    return t0, now(), r.returncode


def write_csv(name, rows):
    if not rows: return
    p = f"{RES}/{name}.csv"
    with open(p, "w", newline="") as f:
        cols = []
        [cols.append(k) for r in rows for k in r if k not in cols]
        w = csv.DictWriter(f, fieldnames=cols, restval=''); w.writeheader(); w.writerows(rows)
    print("wrote", p, len(rows), "rows", flush=True)


def write_gate_dir(d, model):
    os.makedirs(d, exist_ok=True)
    meta = json.load(open(f"{ROOT}/models/{model}.json"))
    json.dump({"min_acc": round(meta["val_acc"] - 0.10, 2)}, open(f"{d}/gate.json", "w"))
    shutil.copy(f"{ROOT}/models/{model}_val.npz", f"{d}/val.npz")
