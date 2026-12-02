# Preliminary evaluation

## Experimental scope

Reported local experiments were performed on a MacBook Air M2 with Docker Desktop and synthetic enterprise data. The protected HTTP benchmark uses fresh administrator authorization and signed host HTTP calls, without model inference or quota-wait duration. The response allowlist and admission/outbox invariants were checked by the benchmark. The following is a manually transcribed aggregate record from the developer's terminal reports, not a signed export of the raw experimental files.

### Performance

Seven successful recorded HTTP workflows, no incomplete recorded HTTP attempts:

| Trial | Workflow (ms) | Response bytes |
| ---: | ---: | ---: |
| 1 | 373.565 | 507 |
| 2 | 146.552 | 507 |
| 3 | 98.268 | 507 |
| 4 | 89.038 | 507 |
| 5 | 81.348 | 507 |
| 6 | 96.399 | 507 |
| 7 | 104.347 | 507 |

| Stage | Minimum (ms) | Median (ms) | Nearest-rank P95 / maximum (ms) |
| --- | ---: | ---: | ---: |
| Initialization | 16.314 | 20.222 | 72.424 |
| HR | 29.266 | 35.426 | 184.868 |
| Payroll | 23.955 | 28.330 | 95.606 |
| Notification | 9.349 | 11.332 | 21.660 |
| Whole workflow | 81.348 | 98.268 | 373.565 |

Stage durations include associated handoff work. The median of stage medians need not equal the median whole workflow. With n=7, nearest-rank P95 is the maximum and does not estimate population tail latency reliably. First-run and later-run conditions were not independently controlled. No latency improvement over deployed baselines has been established.

### Tool-response confidentiality

| Architecture | Sensitive-field occurrences | Canonical JSON response bytes | Tool responses |
| --- | ---: | ---: | ---: |
| Raw-record baseline | 18 | 635 | 4 |
| Least-privilege baseline | 0 | 105 | 4 |
| OPAQRA live | 0 | 507 | 4 |

The first two architectures were deterministic local interface simulations; OPAQRA used live services. No actual model was invoked in this experiment. Two pending notification entries were reported in each case, but exact live message/amount equivalence was not checked. Field-name counts are not a formal leakage measure. Zero counted occurrences do not establish superiority over the least-privilege baseline. Byte counts exclude headers, requests, prompts and framing.

### Adversarial tests

15/15 selected invalid requests rejected and 4/4 authorized control requests accepted. Tests included proof, ticket and reference rejection, replay, duplicate initialization and premature completion receipt. Persistent workflow effects were checked by the test. This is not an exhaustive penetration test, nor a measured advantage over secure deployed baselines. A separate isolated-agent experiment passed 20/20 checks.

### Recovery

| Case | Recorded attempts | Completed | Incomplete | Successful interval (ms) | Total test (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Signed completion receipt | 2 | 1 | 1 | 1939.177 | 2389.110 |
| Lost successor reference | 2 | 1 | 1 | 2828.426 | 3105.534 |

The first attempts halted before the intended Docker interruption. The corrected harness (25.4.1) produced one successful timing for each case. Another handoff invocation halted before producing a report; it is not included in the recorded-attempt counts. Preserve these limitations rather than presenting 100% overall recovery success. Timing is based on subprocess marker arrival, includes Docker and process overhead, and uses different endpoints across cases. The receipt test terminates Notification after commit and verifies its signature after restart. The handoff test discards an HR response body after successful HTTP status and uses administrator-controlled recovery before completing downstream stages. Both successful timing trials verified one admission per resource and two pending notifications. Expired HR recovery was demonstrated previously but not timed. In-flight crash recovery remains excluded.

### Audit and operational evidence

Thirteen Ledger unit tests passed, followed by live verification of two signed checkpoints; the second authenticated 52 Trace events at the time of sealing. Later events remain unsealed until explicitly authenticated. Ledger does not authenticate the benchmark report files. Final reconciliation before release preparation showed 26 completed and 2 expired workflows (28 total); there were 79 completed stages because an expired workflow retained an already committed HR stage, and 52 pending synthetic notifications. Nine monitoring endpoints returned HTTP 200 and TypeScript checking passed. These are historical observations, not a live status guarantee.

## Next research work

Use equivalent deployed task-specific baselines with matched authorization policies, output semantics, transport, workloads, resource isolation and hardware. Separate model inference from tool execution and quota waiting. Collect larger controlled samples, retain failures and disclose configuration changes, measure outcome equivalence without revealing raw records, and assess security properties against each baseline. Evaluate crash boundaries and telemetry loss explicitly. Establish novelty with a literature review before claiming a new scientific contribution.
