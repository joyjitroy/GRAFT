"""Shared primitives used by BOTH the manual and the GitOps pipeline.
Only orchestration (sequencing, gating, automation) differs between pipelines."""
import json, os, subprocess, threading, time, shutil, tempfile
import requests

ROOT = os.path.dirname(os.path.abspath(__file__))
REG = "localhost:5000"
NET = "mlops"
LB_PORT = 8080
STATE = os.path.join(ROOT, "state")
os.makedirs(STATE, exist_ok=True)
EVENTS = os.environ.get("EVENTS", os.path.join(STATE, "events.jsonl"))
PROXY = "http://127.0.0.1:43605"


def now():
    return time.time()


def log(pipeline, event, **kw):
    rec = dict(t=now(), pipeline=pipeline, event=event, **kw)
    with open(EVENTS, "a") as f:
        f.write(json.dumps(rec) + "\n")
    return rec["t"]


def sh(cmd, check=True, timeout=300, cwd=None):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout, cwd=cwd)
    if check and r.returncode != 0:
        raise RuntimeError(f"cmd failed ({r.returncode}): {cmd}\n{r.stdout[-400:]}\n{r.stderr[-400:]}")
    return r


def image(tag):
    return f"{REG}/svc:{tag}"


def build_image(ctx_src, tag):
    """ctx_src: dir containing model.onnx + model.json (+ optional app.py override). --no-cache for fairness."""
    ctx = tempfile.mkdtemp(prefix="ctx_")
    try:
        for f in ("Dockerfile", "app.py"):
            shutil.copy(os.path.join(ROOT, "service", f), ctx)
        for f in os.listdir(ctx_src):
            shutil.copy(os.path.join(ctx_src, f), os.path.join(ctx, f))
        sh(f"docker build -q --no-cache -t {image(tag)} {ctx}", timeout=300)
    finally:
        shutil.rmtree(ctx, ignore_errors=True)


def push_image(tag):
    sh(f"docker push -q {image(tag)}", timeout=300)


def pull_image(tag):
    sh(f"docker pull -q {image(tag)}", timeout=300)


def cname(tag, i):
    return f"svc-{tag}-{i}"


def start_replicas(tag, n, env=None, cpus=1.0):
    envs = {"VERSION": tag}
    envs.update(env or {})
    for i in range(n):
        e = " ".join(f"-e {k}={v}" for k, v in envs.items())
        sh(f"docker run -d --network {NET} --cpus {cpus} --name {cname(tag, i)} {e} {image(tag)}")


def container_ip(name):
    r = sh(f"docker inspect -f '{{{{(index .NetworkSettings.Networks \"{NET}\").IPAddress}}}}' {name}", check=False)
    return r.stdout.strip()


def healthy(name, version=None, timeout=60):
    """Poll container /health directly (bypassing LB). Fails fast if the container has exited (crash detection)."""
    t_end = now() + timeout
    while now() < t_end:
        r = sh("docker inspect -f '{{.State.Status}} {{(index .NetworkSettings.Networks \"%s\").IPAddress}}' %s" % (NET, name), check=False)
        parts = r.stdout.split()
        if parts and parts[0] in ("exited", "dead"):
            return False
        if len(parts) == 2 and parts[1]:
            try:
                rr = requests.get(f"http://{parts[1]}:8000/health", timeout=1)
                if rr.status_code == 200 and (version is None or rr.json().get("version") == version):
                    return True
            except Exception:
                pass
        time.sleep(0.1)
    return False


def stop_replicas(tag):
    r = sh(f"docker ps -aq --filter name=^svc-{tag}-", check=False)
    ids = r.stdout.split()
    if ids:
        sh("docker rm -f " + " ".join(ids), check=False)


def stop_all_replicas():
    r = sh("docker ps -aq --filter name=^svc-", check=False)
    ids = r.stdout.split()
    if ids:
        sh("docker rm -f " + " ".join(ids), check=False)


def lb_conf(names):
    servers = "\n".join(f"        server {n}:8000 max_fails=0;" for n in names)
    return f"""events {{ worker_connections 1024; }}
http {{
    upstream app {{
{servers}
    }}
    server {{
        listen 80;
        client_max_body_size 5m;
        location / {{ add_header X-Upstream $upstream_addr always; proxy_pass http://app; proxy_next_upstream error timeout http_502; proxy_connect_timeout 1s; }}
    }}
}}
"""


def ensure_lb():
    r = sh("docker ps -q --filter name=^lb$", check=False)
    if r.stdout.strip():
        return
    sh("docker rm -f lb", check=False)
    p = os.path.join(STATE, "nginx.conf")
    if not os.path.exists(p):
        open(p, "w").write(lb_conf(["127.0.0.1"]))
    sh(f"docker run -d --name lb --network {NET} -p {LB_PORT}:80 -v {p}:/etc/nginx/nginx.conf:ro nginx:1.27-alpine")


def set_lb(names):
    ensure_lb()
    p = os.path.join(STATE, "nginx.conf")
    open(p, "w").write(lb_conf(names))
    sh("docker exec lb nginx -s reload")


def lb_version():
    try:
        r = requests.get(f"http://localhost:{LB_PORT}/health", timeout=1)
        return r.status_code, (r.json().get("version") if r.status_code == 200 else None)
    except Exception:
        return 0, None


class Prober(threading.Thread):
    """Polls the load balancer every `period` s; records (t, status, version)."""
    def __init__(self, period=0.05):
        super().__init__(daemon=True)
        self.period, self.samples, self._halt = period, [], threading.Event()

    def run(self):
        while not self._halt.is_set():
            t = now(); st, v = lb_version()
            self.samples.append((t, st, v))
            time.sleep(self.period)

    def stop(self):
        self._halt.set(); self.join(timeout=3)

    def first_time(self, version, after):
        for t, st, v in self.samples:
            if t >= after and st == 200 and v == version:
                return t
        return None

    def downtime(self, t0, t1):
        """Seconds within [t0,t1] where the LB did not answer 200 (sample-resolution estimate)."""
        bad = [(t, st) for t, st, v in self.samples if t0 <= t <= t1 and st != 200]
        return round(len(bad) * self.period, 3), len(bad)


def smoke_predict(url_base, img_bytes):
    r = requests.post(f"{url_base}/predict", files={"file": ("x.png", img_bytes, "image/png")}, timeout=5)
    return r.status_code == 200
