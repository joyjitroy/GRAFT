## T1 Deployment time (commit/start to healthy endpoint, seconds)

| pipeline     |   n |   mean |   sd |   median |   p95 |   min |   max | success   |   downtime_s_mean |
|:-------------|----:|-------:|-----:|---------:|------:|------:|------:|:----------|------------------:|
| gated_manual |  30 |   5.2  | 1.54 |      5.6 |  7.14 |  3.22 |  7.33 | 30/30     |             0     |
| gitops       |  30 |   8.29 | 2.07 |      9   | 10.76 |  4.93 | 11.17 | 30/30     |             0.005 |
| manual       |  30 |   3.24 | 1.11 |      3.2 |  4.66 |  2    |  4.88 | 30/30     |             0.195 |

Mann-Whitney U p: manual vs gitops 3e-11, gated_manual vs gitops 2e-05, manual vs gated_manual 0.00027

Stage means (s), gated manual: {'step_build': np.float64(1.56), 'step_push': np.float64(0.28), 'step_stop_old': np.float64(0.32), 'step_run_new': np.float64(0.46), 'step_lb_config': np.float64(0.12), 'step_smoke': np.float64(1.17), 'step_test': np.float64(0.1), 'step_gate': np.float64(0.55), 'step_health': np.float64(0.74)}
Stage means (s), GitOps: {'ci_poll_lag': np.float64(2.0), 'recon_poll_lag': np.float64(0.51), 'sync_total': np.float64(1.86), 'ci_test': np.float64(0.04), 'ci_gate': np.float64(0.54), 'ci_build': np.float64(1.79), 'ci_smoke': np.float64(1.18), 'ci_push': np.float64(0.29), 'ci_commit': np.float64(0.13)}
Stage means (s), manual: {'step_build': np.float64(1.55), 'step_push': np.float64(0.26), 'step_stop_old': np.float64(0.3), 'step_run_new': np.float64(0.45), 'step_lb_config': np.float64(0.19), 'step_smoke': np.float64(0.42), 'step_test': nan, 'step_gate': nan, 'step_health': nan}

Mean total_s by model:
| model                 |   gated_manual |   gitops |   manual |
|:----------------------|---------------:|---------:|---------:|
| cifar10_mobilenetv3   |           3.7  |     6.1  |     2.1  |
| cifar10_resnet18      |           6.42 |    10.53 |     4.23 |
| gtsrb_mobilenetv3     |           3.88 |     6.23 |     2.17 |
| gtsrb_resnet18        |           6.74 |     9.79 |     4.4  |
| pathmnist_mobilenetv3 |           3.65 |     6.8  |     2.26 |
| pathmnist_resnet18    |           6.79 |    10.26 |     4.3  |

## T2 Rollback time (trigger to previous version serving, seconds)

| pipeline   |   n |   mean |   sd |   median |   p95 |   min |   max | success   |   downtime_s_mean |
|:-----------|----:|-------:|-----:|---------:|------:|------:|------:|:----------|------------------:|
| gitops     |  10 |   1.83 | 0.55 |     1.64 |  2.65 |  1.53 |  3.37 | 10/10     |             0     |
| manual     |  10 |   1.49 | 0.09 |     1.45 |  1.64 |  1.4  |  1.67 | 10/10     |             0.135 |

Mann-Whitney U p = 0.0036

## T3 Fault detection (5 runs per fault per pipeline)

| fault   | pipeline     | caught_before_traffic   | detected   | served_faulty   |   detect_s_median |   outage_s_mean | caught_by   |
|:--------|:-------------|:------------------------|:-----------|:----------------|------------------:|----------------:|:------------|
| F1      | gated_manual | 5/5                     | 5/5        | 0/5             |             0.306 |            0    | test        |
| F1      | gitops       | 5/5                     | 5/5        | 0/5             |             0.841 |            0    | test        |
| F1      | manual       | 0/5                     | 5/5        | 0/5             |             2.444 |            0.5  |             |
| F2      | gated_manual | 5/5                     | 5/5        | 0/5             |             0.516 |            0    | gate        |
| F2      | gitops       | 5/5                     | 5/5        | 0/5             |             0.966 |            0    | gate        |
| F2      | manual       | 0/5                     | 0/5        | 5/5             |           nan     |            0    |             |
| F3      | gated_manual | 5/5                     | 5/5        | 0/5             |             1.611 |            0    | smoke       |
| F3      | gitops       | 5/5                     | 5/5        | 0/5             |             2.271 |            0    | smoke       |
| F3      | manual       | 0/5                     | 5/5        | 0/5             |             1.939 |            0.2  |             |
| F4      | gated_manual | 5/5                     | 5/5        | 0/5             |             3.58  |            0    | health      |
| F4      | gitops       | 5/5                     | 5/5        | 0/5             |             2.572 |            0    | reconciler  |
| F4      | manual       | 0/5                     | 5/5        | 0/5             |             2.41  |            0.44 |             |
| F5      | gated_manual | 5/5                     | 5/5        | 0/5             |             3.791 |            0    | health      |
| F5      | gitops       | 5/5                     | 5/5        | 0/5             |             2.456 |            0    | reconciler  |
| F5      | manual       | 0/5                     | 5/5        | 0/5             |             2.362 |            0.29 |             |

Totals:
| pipeline     |   caught_pre |   detected |   served_faulty |   n |
|:-------------|-------------:|-----------:|----------------:|----:|
| gated_manual |           25 |         25 |               0 |  25 |
| gitops       |           25 |         25 |               0 |  25 |
| manual       |            0 |         20 |               5 |  25 |

Pre-traffic interception with 95% Wilson interval: gated_manual: 25/25 [87, 100]%; gitops: 25/25 [87, 100]%; manual: 0/25 [0, 13]%

## T1b GitOps polling sensitivity (CI poll = reconciler poll, seconds)

|   poll_s |   n |   mean |   median |
|---------:|----:|-------:|---------:|
|        1 |  30 |   8.29 |     9    |
|       10 |   8 |  16.9  |    19.25 |
|       30 |   8 |  33.43 |    29.75 |

## T5 Inference latency and throughput (CPU, shared 2-core host, load generator on same host)

| model               |   replicas |   concurrency |   requests |   errors |   throughput_rps |   mean_ms |   p50_ms |   p95_ms |
|:--------------------|-----------:|--------------:|-----------:|---------:|-----------------:|----------:|---------:|---------:|
| cifar10_mobilenetv3 |          1 |             1 |       7850 |        0 |           392.46 |       2.5 |      2.5 |      3.1 |
| cifar10_mobilenetv3 |          1 |            10 |      10760 |        0 |           537.42 |      18.6 |     17.7 |     25.2 |
| cifar10_mobilenetv3 |          1 |            50 |       9563 |        0 |           475.98 |     104.6 |    103.2 |    123.6 |
| cifar10_mobilenetv3 |          2 |             1 |       7204 |        0 |           360.16 |       2.8 |      2.7 |      3.4 |
| cifar10_mobilenetv3 |          2 |            10 |      13787 |        0 |           688.93 |      14.5 |     14   |     26.5 |
| cifar10_mobilenetv3 |          2 |            50 |      13501 |        0 |           672.81 |      73.7 |     74.6 |    131.7 |
| cifar10_mobilenetv3 |          4 |             1 |       6445 |        0 |           322.19 |       3.1 |      3   |      3.8 |
| cifar10_mobilenetv3 |          4 |            10 |      14136 |        0 |           706.36 |      14.1 |     13.3 |     26.3 |
| cifar10_mobilenetv3 |          4 |            50 |      14231 |        0 |           708.97 |      70.1 |     65.1 |    145.9 |
| cifar10_resnet18    |          1 |             1 |       2870 |        0 |           143.48 |       7   |      7   |      8.4 |
| cifar10_resnet18    |          1 |            10 |       3986 |        0 |           198.85 |      50.2 |     49.2 |     58.5 |
| cifar10_resnet18    |          1 |            50 |       4287 |        0 |           211.97 |     233.9 |    236.1 |    267.2 |
| cifar10_resnet18    |          2 |             1 |       2695 |        0 |           134.72 |       7.4 |      7.3 |      9.2 |
| cifar10_resnet18    |          2 |            10 |       5546 |        0 |           276.81 |      36.1 |     35.3 |     65.3 |
| cifar10_resnet18    |          2 |            50 |       5879 |        0 |           290.79 |     170.8 |    171.7 |    332.4 |
| cifar10_resnet18    |          4 |             1 |       2430 |        0 |           121.49 |       8.2 |      8.2 |      9.7 |
| cifar10_resnet18    |          4 |            10 |       4931 |        0 |           246.1  |      40.6 |     37.4 |     79.7 |
| cifar10_resnet18    |          4 |            50 |       5056 |        0 |           250.71 |     198.4 |    177.6 |    399.9 |

## T4 Operator effort (counted from the scripted workflows)

| metric                          | manual                                                                                   | gitops                                                   |
|:--------------------------------|:-----------------------------------------------------------------------------------------|:---------------------------------------------------------|
| Operator actions per deployment | 8 (build, push, stop old, run new, edit LB conf, reload LB, health check, predict check) | 1 (git push)                                             |
| Operator actions per rollback   | 5 (identify old tag, pull, stop new, run old, reload LB)                                 | 1 (git revert + push)                                    |
| Automated checks before traffic | 0                                                                                        | 4 (unit, accuracy gate, container smoke, replica health) |