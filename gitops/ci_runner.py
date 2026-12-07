"""CI runner (Jenkins-equivalent): polls the app repo, runs test -> gate -> build -> smoke -> push, then commits the new tag to the deploy repo."""
import json, os, shutil, sys, tempfile, time
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from common import *

APP = os.path.join(ROOT, "repos", "app.git")
DEPLOY = os.path.join(ROOT, "repos", "deploy.git")
POLL = float(os.environ.get("CI_POLL", "1.0"))
P = "gitops"


def head():
    return sh(f"git --git-dir={APP} rev-parse main", check=False).stdout.strip()


def stage(run, name, fn):
    t0 = log(P, "ci_stage_start", run=run, stage=name)
    try:
        out = fn()
        log(P, "ci_stage_end", run=run, stage=name, ok=True, dur=round(now() - t0, 3))
        return True, out
    except Exception as e:
        log(P, "ci_stage_end", run=run, stage=name, ok=False, dur=round(now() - t0, 3), err=str(e)[:200])
        return False, str(e)


def run_pipeline(sha):
    tag = sha[:7]; run = tag
    log(P, "ci_triggered", run=run, sha=sha)
    wd = tempfile.mkdtemp(prefix="ci_")
    try:
        sh(f"git clone -q {APP} {wd}/src && git -C {wd}/src checkout -q {sha}")
        mdir = f"{wd}/src/model"

        def t_unit():
            import onnxruntime as ort
            meta = json.load(open(f"{mdir}/model.json"))
            s = ort.InferenceSession(f"{mdir}/model.onnx", providers=["CPUExecutionProvider"])
            out = s.run(None, {"x": np.zeros((1, 3, meta["size"], meta["size"]), np.float32)})[0]
            assert out.shape[-1] == meta["n_classes"] and np.isfinite(out).all(), "bad output"

        def t_gate():
            import onnxruntime as ort
            gate = json.load(open(f"{wd}/src/gate.json"))
            v = dict(np.load(f"{wd}/src/val.npz"))   # load arrays once (NpzFile re-decompresses on every access)
            s = ort.InferenceSession(f"{mdir}/model.onnx", providers=["CPUExecutionProvider"])
            pred = np.concatenate([s.run(None, {"x": v["x"][i:i + 1]})[0].argmax(1) for i in range(len(v["x"]))])
            acc = float((pred == v["y"]).mean())
            assert acc >= gate["min_acc"], f"accuracy {acc:.3f} < gate {gate['min_acc']}"

        def t_build():
            shutil.copy(f"{wd}/src/app.py", mdir) if os.path.exists(f"{wd}/src/app.py") else None
            build_image(mdir, tag)

        def t_smoke():
            name = f"smoke-{tag}"
            sh(f"docker rm -f {name}", check=False)
            sh(f"docker run -d --network {NET} --name {name} -e VERSION={tag} -e MODEL_PATH=/app/model.onnx {image(tag)}")
            try:
                assert healthy(name, tag, timeout=30), "smoke: service not healthy"
                from PIL import Image; import io
                b = io.BytesIO(); Image.new("RGB", (32, 32), (120, 60, 30)).save(b, "PNG")
                assert smoke_predict(f"http://{container_ip(name)}:8000", b.getvalue()), "smoke: predict failed"
            finally:
                sh(f"docker rm -f {name}", check=False)

        def t_push():
            push_image(tag)

        def t_commit():
            d = f"{wd}/deploy"
            sh(f"git clone -q {DEPLOY} {d}")
            cur = json.load(open(f"{d}/desired.json"))
            cur["tag"] = tag
            json.dump(cur, open(f"{d}/desired.json", "w"), indent=1)
            sh(f"git -C {d} -c user.email=ci@x -c user.name=ci commit -qam 'deploy {tag}' && git -C {d} push -q origin HEAD:main")

        for name, fn in [("test", t_unit), ("gate", t_gate), ("build", t_build), ("smoke", t_smoke), ("push", t_push), ("commit", t_commit)]:
            ok, _ = stage(run, name, fn)
            if not ok:
                log(P, "ci_failed", run=run, stage=name)
                return
        log(P, "ci_done", run=run)
    finally:
        shutil.rmtree(wd, ignore_errors=True)


if __name__ == "__main__":
    last = head()
    print("CI watching from", last, flush=True)
    while True:
        h = head()
        if h and h != last:
            last = h
            run_pipeline(h)
        time.sleep(POLL)
