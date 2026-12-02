# Phase 28.8.2 — Leakage validation (no mitigation changes)

Run from the research worktree with the same host Python interpreter as Phase 28.8.1. Requires the installed Phase 28.8.1 sources and the complete original report `~/.opaqra-research/inference-leakage/d76b27208eff4c3087c862e9fbf525f2.json`. The displayed summary alone is insufficient. Source checks cover eleven core/adapter files and both original experiment scripts. The baseline is read-only and all original summary metrics are recomputed before analysis. Exact recomputation assumes the original interpreter's numerical behavior.

```sh
PY="$HOME/Desktop/OPAQRA/.venv/bin/python"
"$PY" -B deployment/research/leakage_validation/test_validation.py
"$PY" -B deployment/research/leakage_validation/run_validation.py --check
"$PY" -B deployment/research/leakage_validation/run_validation.py --analyze
caffeinate -i "$PY" -B deployment/research/leakage_validation/run_validation.py --execute 30
"$PY" -B deployment/research/leakage_validation/run_validation.py --summary
```

`--analyze` reuses the original thirty paired blocks without running new workloads. `--execute 30` also runs thirty fresh paired blocks (sixty groups, 180 synthetic workflows), preserving the same three-admission quota per group. It uses a different deterministic ordering seed and fresh keys/state through the unchanged original HTTP runner. The report includes the original analysis and the fresh replication separately. `--summary` removes raw replication samples from display; the saved private report keeps them. Report files are new UUID-named JSONs under `~/.opaqra-research/leakage-validation/`. No existing runtime files, Docker or Ollama are required or modified. The full original report stays local.

Primary descriptive timing measure: bit-1 minus bit-0 mean of the three observations in each paired block, averaged across blocks. Report 2,000 paired percentile bootstrap draws (95% interval) and a 9,999-draw two-sided sign randomization test (+1 correction). Four individual request-stage comparisons are exploratory, Holm-adjusted as a four-test family; the total is separate. Bootstrap resamples paired blocks, not individual requests. Classifier estimates and approximate bootstrap intervals use fixed thresholds/directions from the already reported original classifier, evaluated on the original ten held-out pairs and separately on all thirty new pairs. No retuning or pooling. AUC uses continuous direction-adjusted scores, not thresholded decisions. Small samples, skew and serial dependence can compromise intervals; these are exploratory, not guaranteed coverage. The original holdout has already been inspected. Fresh data from the same Mac is a replication, not independent external reproduction.

No equivalence margin is defined; lack of significance does not establish equivalence or absence of leakage. A near-chance classifier does not rule out other models or channels. Only synthetic HR bit, selected response metadata and client-side loopback HTTP timing are tested. No packet capture, actual LLM, Docker timing, adaptive multi-window querying or formal privacy guarantee. No delay/noise is introduced; consider mitigation only when a supported leakage signal and application latency requirements justify it. Do not upload private runtime materials.
