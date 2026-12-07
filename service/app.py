import io, os, json, time, random
import numpy as np
from PIL import Image
import onnxruntime as ort
from fastapi import FastAPI, File, UploadFile, HTTPException

MODEL_PATH = os.environ["MODEL_PATH"]            # required: missing var -> startup crash (fault F5)
META_PATH = os.environ.get("META_PATH", MODEL_PATH.replace(".onnx", ".json"))
VERSION = os.environ.get("VERSION", "unknown")
so = ort.SessionOptions(); so.intra_op_num_threads = 1; so.inter_op_num_threads = 1
sess = ort.InferenceSession(MODEL_PATH, so, providers=["CPUExecutionProvider"])   # corrupt file -> crash (F1)
meta = json.load(open(META_PATH))
S = meta["size"]
MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32).reshape(1, 3, 1, 1)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32).reshape(1, 3, 1, 1)
FAULT_RATE = float(os.environ.get("FAULT_RATE", "0"))
app = FastAPI()

@app.get("/health")
def health():
    return {"status": "ok", "model": meta["name"], "version": VERSION}

@app.post("/predict")
async def predict(file: UploadFile = File(...)):
    if FAULT_RATE and random.random() < FAULT_RATE:
        raise HTTPException(status_code=500, detail="injected runtime fault")
    img = Image.open(io.BytesIO(await file.read())).convert("RGB").resize((S, S))
    x = (np.asarray(img, dtype=np.float32).transpose(2, 0, 1)[None] / 255.0 - MEAN) / STD
    logits = sess.run(None, {"x": x})[0][0]
    p = np.exp(logits - logits.max()); p /= p.sum()
    k = int(p.argmax())
    return {"class": k, "confidence": float(p[k]), "version": VERSION}
