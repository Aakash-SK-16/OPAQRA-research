# Phase 28.8.1 — Synthetic inference-leakage evaluation

Run only in the research/core-hardening worktree. No Docker, Ollama or external network required. This experiment starts the unchanged 28.7.2 service on OS-assigned loopback ports with fresh temporary synthetic state and keys. It never queries the original deployment. It checks all 11 source fingerprints against the successful 28.7.2 report.

## Design

The public workload and case remain `hr_bonus` / `mixed`. The only change to business facts is R01's performance_qualified bit: 0 versus 1. Other facts and policies are identical. Both groups have independent identities and state; a pair starts them in randomized order and interleaves three authorized workflows per group in randomized order. The three-admission budget remains intact. Fresh groups are experimental replicates, not a way to circumvent a deployed quota. Exact expected outbox rows, completed stages, admissions and handoffs are checked after stopping the services. For bit 0 the expected R01 notification is absent; for bit 1 it is present. No external notification is sent.

Each observation measures four agent-facing HTTP operations including request signing, parsing overhead and internal handoffs, but not provisioning. The measured response body bytes, status and response key/stage pattern are retained; opaque references, signatures, keys, tickets and actual outbox rows are not retained in the report. It does not measure packet sizes, all HTTP headers, resource-to-resource traffic or power/cache side channels.

The fixed-seed split assigns entire paired blocks to training (two-thirds, rounded down) or held-out testing. A simple one-feature timing threshold (orientation and threshold fit on training only) predicts the synthetic bit using the first query or mean of three queries. Reported accuracy and oriented AUC are held-out group-level measures, with chance reference 0.5. Pair-level differences use all three observations per group; a 9,999-draw sign-flip randomization test provides an exploratory two-sided p-value for the mean difference (assumes exchangeability under null, not a proof of independence). No claim of absence of leakage follows from a null or chance-level result. With few test groups the estimate is noisy. The controls are synthetic numerical examples, not a demonstrated attack on the system.

## Commands

```
PY="$HOME/Desktop/OPAQRA/.venv/bin/python"
"$PY" -B deployment/research/inference_leakage/run_leakage.py --check
"$PY" -B deployment/research/inference_leakage/test_leakage.py
caffeinate -i "$PY" -B deployment/research/inference_leakage/run_leakage.py --execute 30
"$PY" -B deployment/research/inference_leakage/run_leakage.py --summary
```

30 pairs = 60 independent service groups and 180 workflows; 720 successful agent-facing HTTP requests if complete. Training 20 pairs / testing 10 pairs (20 held-out groups). Reports under `~/.opaqra-research/inference-leakage/` include raw non-secret timing observations and summary. Partial reports are saved per completed pair; do not treat an incomplete report as complete. No original source files are changed. This is a local synthetic test; no Docker or LLM inference, no adaptive attack on real data, no repeated-query test across quota windows, and no formal noninterference guarantee.
