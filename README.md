# GRAFT: Separating Automated Checks from GitOps in Vision Model Deployment

![Python](https://img.shields.io/badge/Python-3.12-blue)
![License](https://img.shields.io/badge/License-MIT-green)
![Status](https://img.shields.io/badge/Status-Research%20Artifact-orange)
![Docker](https://img.shields.io/badge/Runtime-Docker-2496ED)

Code, raw measurements and aggregated results for a controlled study of how vision models are released. Three pipelines are compared on the same build, registry and serving primitives: **manual** (scripted, in-place, no checks), **gated manual** (the same four automated checks, no Git) and **GitOps** (Git-driven CI plus a pull-based reconciler). The gated manual pipeline separates the effect of the checks from the effect of Git.

## Project Overview

Vision models are often released through scripted manual steps or pull-based GitOps delivery, yet safety and cost are seldom measured together. This repository holds the full experimental harness. It trains six small models (3 datasets x 2 architectures), serves them through ONNX Runtime and FastAPI, injects seven fault classes and two drift types, and records deployment time, rollback time, fault interception, drift repair and serving behavior.

### Pipelines

![Architecture](figures/Fig1_Architecture.png)

| Pipeline | Checks before traffic | Delivery | Release record |
|:--|:--|:--|:--|
| Manual | None | Stop old, run new (in place) | None |
| Gated manual | Unit, accuracy gate, container smoke, replica health | Blue/green script | None |
| GitOps | Same four checks | Git, polling CI runner, reconciler, blue/green | Commit per release and rollback |

The four automated checks are a model unit test, an accuracy gate on 200 held-out samples (tolerance 0.10), a container smoke test and a replica health check.

## Key Results

| Question | Finding |
|:--|:--|
| Deployment time (30 releases per pipeline) | Manual 3.24 s, gated manual 5.20 s, GitOps 8.29 s at a 1 s poll |
| Fault interception before traffic (F1 to F5, 25 runs per pipeline) | Manual 0/25, gated manual 25/25, GitOps 25/25 |
| Cost of polling | GitOps deployment time grows about 0.86 s per second of poll interval (8.3, 16.9 and 33.4 s at 1, 10 and 30 s) |
| Rollback | GitOps 1.83 s (git revert), manual 1.49 s |
| Faults outside the checks (F6, F7) | Passed every pipeline and were served |
| Replica drift (D1, D2) | GitOps with self-heal repaired every case in 1.3 to 1.6 s. Gated manual did not repair without an operator rerun |
| Operator actions per deployment | Manual 8, GitOps 1 |

![Deployment time by stage](figures/Fig2_Deployment_Time_by_Stage.png)

![Polling cost and serving throughput](figures/Fig3_Polling_Serving.png)

The checks, not Git, account for fault interception. Git adds a release record, one-command rollback and drift repair, and costs polling delay.

## Repository Layout

```
graft/
├── train/            trains 3 datasets x 2 architectures, exports ONNX models
├── service/          FastAPI + ONNX Runtime inference service and Dockerfile
├── common.py         shared primitives (build, push, replicas, load balancer, prober)
├── checks.py         the four automated checks
├── manual/           manual and gated manual pipelines
├── gitops/           polling CI runner and pull-based reconciler (with self-heal)
├── bench/            harness, test runner, aggregation, drift diagnostics
├── results/          raw CSVs, summary.md, scaling figure, drift attribution
├── results_v1/       earlier three-repetition fault results, kept for reference
└── figures/          paper figures and the scripts that draw them
```

## Experiments

| Test | Content |
|:--|:--|
| T1 | Deployment time, 30 runs per pipeline over 6 models |
| T1b | GitOps polling sensitivity (1, 10 and 30 s) |
| T2 | Rollback, 10 runs per pipeline |
| T3 | Fault injection, F1 to F5, 5 faults x 5 runs x 3 pipelines |
| T4 | Operator effort, counted from the scripted workflows |
| T5 | Latency and throughput at 1, 2 and 4 replicas and 1, 10 and 50 concurrent users |
| T6 | Faults outside the checks: F6 (accuracy drop within tolerance), F7 (BGR channel order) |
| T7 | Drift: D1 (replica removed), D2 (replica replaced by a faulty copy). GitOps self-heal versus gated manual |

Fault classes: F1 corrupt model file, F2 accuracy regression, F3 missing dependency, F4 wrong config value, F5 missing environment variable.

## How This Repository Maps to the Paper

| Paper element | Source |
|:--|:--|
| Deployment time table and stage chart | `results/T1_deploy_time.csv`, `results/T1_gated_manual.csv` |
| Polling cost | `results/T1_poll_sensitivity.csv` |
| Rollback | `results/T2_rollback.csv` |
| Fault interception | `results/T3_faults.csv` |
| Beyond-checks faults | `results/T6_beyond_checks.csv` |
| Drift repair and attribution | `results/T7_drift*.csv`, `results/diag_D2_attribution.csv` |
| Throughput | `results/T5_scaling.csv` |
| All aggregated tables | `results/summary.md` |

## Reproducing the Results

Requirements: Linux, Docker, Python 3.10 or newer, about 7 GB RAM. No GPU is needed.

```bash
pip install -r requirements.txt
python3 train/train.py              # train and export the six models
docker build -t mlops-base:1 -f service/Dockerfile.base service   # base image
docker run -d -p 5000:5000 --name registry registry:2
bench/run_all.sh                    # T1, T2, T3, T5
bench/run_extra.sh                  # gated manual T1 and T1b polling sensitivity
python3 bench/run_extra2.py t6 t7   # beyond-checks faults and drift
python3 bench/aggregate.py          # writes results/summary.md
```

Docker must stay running for the whole run. A local registry on `localhost:5000` is expected.

## Scope and Limits

- The CI runner and reconciler are custom polling stand-ins on Docker. Kubernetes, Argo CD and Jenkins were not used, and self-heal was not validated against Argo CD.
- Polling was set to 1 s. Argo CD polls every 3 minutes by default unless webhooks are used.
- The host was a shared 2 vCPU machine without a GPU. The load generator, nginx and replicas shared it.
- Models are small (5,000 training images, 3 epochs, 64x64 input).
- Operator effort is an action count and was not timed with human operators.
- Faults are synthetic and injected into a single MobileNetV3-Small classifier.

## Author

**Joyjit Roy**, IEEE Senior Member, Austin, Texas
[Google Scholar](https://scholar.google.com/citations?hl=en&user=66qcSP8AAAAJ) | [LinkedIn](https://www.linkedin.com/in/royjoyjit/) | [GitHub](https://github.com/joyjitroy)

## Citation

```bibtex
@misc{roy2026graft,
  author = {Roy, Joyjit},
  title  = {{GRAFT}: Separating Automated Checks from {GitOps} in Vision Model Deployment},
  year   = {2026},
  note   = {Manuscript under review. Code and data: https://github.com/joyjitroy/GRAFT}
}
```

## License

Released under the MIT License. See `LICENSE`.
