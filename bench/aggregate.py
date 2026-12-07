import pandas as pd, numpy as np, os, sys
R = "/home/claude/mlops/results"
try:
    from scipy.stats import mannwhitneyu
except Exception:
    mannwhitneyu = None
out = []
def mw(a, b):
    if mannwhitneyu is None or len(a) < 3 or len(b) < 3: return "n/a"
    return f"{mannwhitneyu(a, b, alternative='two-sided').pvalue:.2g}"
def desc(x):
    x = pd.Series(x).dropna().astype(float)
    return dict(n=len(x), mean=round(x.mean(), 2), sd=round(x.std(), 2), median=round(x.median(), 2), p95=round(np.percentile(x, 95), 2), min=round(x.min(), 2), max=round(x.max(), 2))

# ---- T1
t1 = pd.concat([pd.read_csv(f"{R}/T1_deploy_time.csv"), pd.read_csv(f"{R}/T1_gated_manual.csv")], ignore_index=True); out.append("## T1 Deployment time (commit/start to healthy endpoint, seconds)\n")
rows = []
for p, g in t1.groupby("pipeline"):
    d = desc(g[g.ok == True].total_s); d["success"] = f"{int(g.ok.sum())}/{len(g)}"; d["downtime_s_mean"] = round(g.downtime_s.astype(float).mean(), 3); rows.append(dict(pipeline=p, **d))
out.append(pd.DataFrame(rows).to_markdown(index=False))
a = t1[(t1.pipeline == "manual") & (t1.ok == True)].total_s; b = t1[(t1.pipeline == "gitops") & (t1.ok == True)].total_s
c = t1[(t1.pipeline == "gated_manual") & (t1.ok == True)].total_s
out.append(f"\nMann-Whitney U p: manual vs gitops {mw(a, b)}, gated_manual vs gitops {mw(c, b)}, manual vs gated_manual {mw(a, c)}\n")
g = t1[t1.pipeline == "gitops"]; m = t1[t1.pipeline == "manual"]
stg = {c: round(g[c].astype(float).mean(), 2) for c in g.columns if c.startswith("ci_") or c in ("recon_poll_lag", "sync_total")}
stm = {c: round(m[c].astype(float).mean(), 2) for c in m.columns if c.startswith("step_")}
gm = t1[t1.pipeline == "gated_manual"]; stg2 = {c: round(gm[c].astype(float).mean(), 2) for c in gm.columns if c.startswith("step_") and gm[c].notna().any()}
out.append("Stage means (s), gated manual: " + str(stg2))
out.append("Stage means (s), GitOps: " + str(stg)); out.append("Stage means (s), manual: " + str(stm) + "\n")
by = t1.groupby(["pipeline", "model"]).total_s.mean().round(2).unstack(0); out.append("Mean total_s by model:\n" + by.to_markdown() + "\n")

# ---- T2
t2 = pd.read_csv(f"{R}/T2_rollback.csv"); out.append("## T2 Rollback time (trigger to previous version serving, seconds)\n")
rows = [dict(pipeline=p, **desc(g.rollback_s), success=f"{int(g.ok.sum())}/{len(g)}", downtime_s_mean=round(g.downtime_s.astype(float).mean(), 3)) for p, g in t2.groupby("pipeline")]
out.append(pd.DataFrame(rows).to_markdown(index=False))
out.append(f"\nMann-Whitney U p = {mw(t2[t2.pipeline=='manual'].rollback_s, t2[t2.pipeline=='gitops'].rollback_s)}\n")

# ---- T3
t3 = pd.read_csv(f"{R}/T3_faults.csv"); out.append("## T3 Fault detection (5 runs per fault per pipeline)\n")
rows = []
for (f, p), g in t3.groupby(["fault", "pipeline"]):
    rows.append(dict(fault=f, pipeline=p, caught_before_traffic=f"{int(g.caught_before_traffic.sum())}/{len(g)}", detected=f"{int(g.detected_by_pipeline.sum())}/{len(g)}",
                     served_faulty=f"{int(g.served_faulty.sum())}/{len(g)}", detect_s_median=g.detect_s.astype(float).median(), outage_s_mean=round(g.outage_s.astype(float).mean(), 2),
                     caught_by=",".join(sorted(set(g.get("caught_by", pd.Series([""] * len(g))).fillna("").astype(str)) - {""}))))
out.append(pd.DataFrame(rows).to_markdown(index=False))
tot = t3.groupby("pipeline").agg(caught_pre=("caught_before_traffic", "sum"), detected=("detected_by_pipeline", "sum"), served_faulty=("served_faulty", "sum"), n=("fault", "count"))
out.append("\nTotals:\n" + tot.to_markdown() + "\n")
def wilson(k, n, z=1.96):
    p = k / n; d = 1 + z * z / n; c = (p + z * z / (2 * n)) / d; h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return f"{k}/{n} [{100*(c-h):.0f}, {100*(c+h):.0f}]%"
out.append("Pre-traffic interception with 95% Wilson interval: " + "; ".join(f"{p}: {wilson(int(g.caught_before_traffic.sum()), len(g))}" for p, g in t3.groupby("pipeline")) + "\n")
tp = pd.read_csv(f"{R}/T1_poll_sensitivity.csv"); base = t1[(t1.pipeline == "gitops") & (t1.ok == True)].total_s.astype(float)
rows = [dict(poll_s=1, n=len(base), mean=round(base.mean(), 2), median=round(base.median(), 2))] + [dict(poll_s=int(k), n=len(g), mean=round(g.total_s.mean(), 2), median=round(g.total_s.median(), 2)) for k, g in tp.groupby("poll_s")]
out.append("## T1b GitOps polling sensitivity (CI poll = reconciler poll, seconds)\n"); out.append(pd.DataFrame(rows).to_markdown(index=False) + "\n")

# ---- T5
t5 = pd.read_csv(f"{R}/T5_scaling.csv"); out.append("## T5 Inference latency and throughput (CPU, shared 2-core host, load generator on same host)\n")
out.append(t5.to_markdown(index=False) + "\n")
try:
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    fig, ax = plt.subplots(1, 2, figsize=(7.2, 2.8), sharey=False)
    for i, m_ in enumerate(["cifar10_mobilenetv3", "cifar10_resnet18"]):
        for c, ls in ((1, "-o"), (10, "--s"), (50, ":^")):
            s = t5[(t5.model == m_) & (t5.concurrency == c)].sort_values("replicas")
            ax[i].plot(s.replicas, s.p95_ms, ls, label=f"{c} users")
        ax[i].set_title(m_.split("_")[1], fontsize=9); ax[i].set_xlabel("replicas"); ax[i].set_xticks([1, 2, 4]); ax[i].set_yscale("log")
    ax[0].set_ylabel("P95 latency (ms)"); ax[0].legend(fontsize=7); plt.tight_layout(); plt.savefig(f"{R}/fig_latency_scaling.png", dpi=200)
except Exception as e:
    out.append(f"(figure failed: {e})")

# ---- T4 effort (counted, not measured)
out.append("## T4 Operator effort (counted from the scripted workflows)\n")
out.append(pd.DataFrame([
    dict(metric="Operator actions per deployment", manual="8 (build, push, stop old, run new, edit LB conf, reload LB, health check, predict check)", gitops="1 (git push)"),
    dict(metric="Operator actions per rollback", manual="5 (identify old tag, pull, stop new, run old, reload LB)", gitops="1 (git revert + push)"),
    dict(metric="Automated checks before traffic", manual="0", gitops="4 (unit, accuracy gate, container smoke, replica health)"),
]).to_markdown(index=False))
open(f"{R}/summary.md", "w").write("\n".join(out)); print("\n".join(out))
