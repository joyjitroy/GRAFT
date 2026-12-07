# GRAFT: GitOps and manual deployment of vision models

Code, raw measurements and aggregated results for the study of manual, gated manual and GitOps-style deployment of ONNX vision services.

## Figures
![Architecture](figures/Fig1_Architecture.png)

![Deployment time by stage](figures/Fig2_Deployment_Time_by_Stage.png)

![Polling cost and serving throughput](figures/Fig3_Polling_Serving.png)

## Contents
- `train/` trains 3 datasets x 2 architectures and exports ONNX models.
- `service/` FastAPI and ONNX Runtime inference service and Dockerfile.
- `common.py`, `checks.py` shared primitives and the four automated checks (unit, accuracy gate, container smoke, replica health).
- `manual/` scripted manual and gated manual pipelines.
- `gitops/` polling CI runner and pull-based reconciler.
- `bench/` test harness, test runner and aggregation script.
- `results/` raw CSVs, aggregated tables (`summary.md`), the scaling figure and drift attribution diagnostics (`diag_D2_attribution.csv`, from `bench/d2_diag.py`).
- `figures/` paper figures (architecture, deployment time by stage, polling cost and serving throughput) and the scripts that draw them.
- `results_v1/` earlier three-repetition fault results, kept for reference.

## Experiments
| Test | Content |
|:--|:--|
| T1 | Deployment time, 30 runs per pipeline over 6 models |
| T1b | GitOps polling sensitivity (1, 10 and 30 s) |
| T2 | Rollback, 10 runs per pipeline |
| T3 | Fault injection, 5 faults x 5 runs x 3 pipelines |
| T4 | Operator effort, counted from the scripted workflows |
| T5 | Latency and throughput, 1, 2 and 4 replicas, 1, 10 and 50 concurrent users |
| T6 | Faults outside the checks (F6 accuracy drop within tolerance, F7 BGR channel order) |
| T7 | Drift (D1 replica removed, D2 replica replaced by a faulty copy), GitOps self-heal versus gated manual |

## Scope and limits
- The CI runner and reconciler are custom polling stand-ins on Docker. Kubernetes, Argo CD and Jenkins were not used.
- Host was a shared 2 vCPU machine without GPU. The load generator, nginx and replicas shared it.
- Models are small (5,000 training images, 3 epochs, 64x64 input).
- Operator effort is an action count and was not timed with human operators.
- Faults are synthetic and cover five classes.

## Rerun
```
python3 train/train.py
bench/run_all.sh
bench/run_extra.sh
python3 bench/aggregate.py
```
Docker must stay running for the whole run. The base image `mlops-base:1` must be built first (see `service/Dockerfile`). A local registry on `localhost:5000` is expected.
