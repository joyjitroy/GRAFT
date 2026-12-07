"""Pre-deploy checks (same logic as the CI runner stages) for the scripted-gated manual baseline."""
import io, json, os, numpy as np
from common import *


def check_unit(mdir):
    import onnxruntime as ort
    meta = json.load(open(f"{mdir}/model.json"))
    s = ort.InferenceSession(f"{mdir}/model.onnx", providers=["CPUExecutionProvider"])
    out = s.run(None, {"x": np.zeros((1, 3, meta["size"], meta["size"]), np.float32)})[0]
    assert out.shape[-1] == meta["n_classes"] and np.isfinite(out).all(), "bad output"


def check_gate(mdir, gate_dir):
    import onnxruntime as ort
    gate = json.load(open(f"{gate_dir}/gate.json")); v = dict(np.load(f"{gate_dir}/val.npz"))
    s = ort.InferenceSession(f"{mdir}/model.onnx", providers=["CPUExecutionProvider"])
    pred = np.concatenate([s.run(None, {"x": v["x"][i:i + 1]})[0].argmax(1) for i in range(len(v["x"]))])
    acc = float((pred == v["y"]).mean())
    assert acc >= gate["min_acc"], f"accuracy {acc:.3f} < gate {gate['min_acc']}"


def check_smoke(tag):
    from PIL import Image
    name = f"smoke-{tag}"
    sh(f"docker rm -f {name}", check=False)
    sh(f"docker run -d --network {NET} --name {name} -e VERSION={tag} -e MODEL_PATH=/app/model.onnx {image(tag)}")
    try:
        assert healthy(name, tag, timeout=30), "smoke: service not healthy"
        b = io.BytesIO(); Image.new("RGB", (32, 32), (120, 60, 30)).save(b, "PNG")
        assert smoke_predict(f"http://{container_ip(name)}:8000", b.getvalue()), "smoke: predict failed"
    finally:
        sh(f"docker rm -f {name}", check=False)
