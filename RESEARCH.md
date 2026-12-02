# Research scope and evidence

Source release documentation, not a replacement for the frozen catalog or manuscript. OPAQRA: A Resource-Owned Opaque Reference Architecture for Confidential AI Agent Workflows.

## Source provenance
The staged source archive `e5d0aba0807a2778d85dc3b378ed697f36441398e3cbc0fc46b1ad1a5299541e` contains 222 frozen entries plus five Phase 29.6.1 supplement files. Frozen manifest digest: `eaac2d67b030ddfb151a4c938443dceb3c474c36e57db001e2db918a99d90b6b`. The historical source hashes must remain intact in the separately preserved research archive. Documentation added at release time must be distinguished from original evidence. The source-only repository does not include all historical experiment drivers or raw evidence, and does not itself reproduce every result.

## Recorded results
| Experiment | Observed result |
|---|---|
| Raw / least / OPAQRA comparison (30 each) | 540 / 0 / 0 measured direct sensitive-field occurrences; API medians 7.706 / 7.787 / 125.310 ms |
| Resource-count-matched pair comparison (30 pairs) | 25.790 vs 121.391 ms API medians; paired median difference 87.374 ms |
| Reference ablation (100 pairs) | 12.499 vs 12.466 ms medians, old-reference test 200 vs 403 |
| Authentication primitives | 6,000 timed observations, independent of actual core |
| RC1 core and ledger | 17,060 timed observations; 1,000 derived paired differences separate |
| Multi-workload | 120 local + 36 HTTP executions; exact prepared outputs |
| Recovery model | 3,576 reachable states, 10,878 transitions, six negative controls detected |
| Inference leakage | 180 baseline + 180 fresh same-host workflows; tested fixed classifiers not demonstrably useful |
| Original reproducibility package | 78 regression tests and recorded leakage reanalysis passed in a fresh Python environment on the same Mac |

Historical latency excludes quota wait and inference. The resource-matched comparator is not fully security-equivalent; component costs cannot be added to infer total overhead. No production readiness, general noninterference, global atomicity, exactly-once or external reproducibility claim is made.

## Supplemental recovery comparison
Report ID `98892fdcd5404e7283c2969851e6179b.json` (not bundled). 120 paired blocks, 240 recipient-component trials, exact payload and one admission in each. No outbox effects measured. The old-reference acceptance probe was 30/30 for retrieval and 0/30 for rotation under authorized scope. Additional retained encrypted reference envelope: 81 bytes vs 0 bytes; not total storage. Recovery-operation medians (retrieval / rotation) were 0.835 / 1.077 ms for initial loss, 1.814 / 2.400 ms for repeated loss, and 0.898 / 1.186 ms for old-reference-known. Median paired overheads 0.246, 0.562 and 0.298 ms respectively. Grant creation measured separately. Simulated discarded responses and trusted predecessor attestation; not an actual network failure or complete workflow. A valid retained reference is not inherently a vulnerability. This experiment is separate from the original 78-test frozen package.

## Component validation (planned for release candidate)
From a fresh extracted root, install the exact recorded direct requirements using a new virtual environment; record all resolved versions and run pip check. These commands do not start Docker or Ollama:

```sh
python -m venv /path/to/separate/venv
# replace this path with the actual separate venv path
PY=/path/to/separate/venv/bin/python
"$PY" -m pip install -r deployment/setup/requirements-host.txt
"$PY" -m pip check
"$PY" -B deployment/research/recovery_comparison/test_comparison.py
"$PY" -B deployment/research/recovery_comparison/run_comparison.py --check
```

Use the separate portable reproduction archive, if approved for sharing, for the recorded-data reanalysis. The original portable package is separate from this source release. Do not regenerate or modify the frozen archive to add this supplement. See the per-experiment README files for requirements and exact scope.

## Research limitations
The strongest candidate contribution is the scoped, resource-owned reference lifecycle and constrained recovery of a committed but undelivered successor. Opaque handles, cryptographic signatures, transaction persistence and authorization are established mechanisms. Recovery assumes trusted quiescence and a selected predecessor/recipient relationship. Related work includes FlowFence, SecureClaw, CaMeL, Fides, RIFL and Beldi; the manuscript provides the fuller literature comparison. Independent reproduction and peer review remain pending.
