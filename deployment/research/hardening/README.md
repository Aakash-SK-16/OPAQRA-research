# Phase 28.5.1 — SQLite connection lifecycle hardening

Target: release `v1.0.0-rc.1`, commit `ea053c9324e50651940496afe7af33a3f542371d`.

Use a separate Git worktree. The archive contains only a patch, tests and these instructions. The patch changes four context managers in `opaqra_core/proof.py` and `opaqra_core/bound.py`. `with closing(connect(...)) as conn, conn:` exits the transaction context before closing the database; normal commits and exception rollbacks are retained. No schema, policy, protocol, key, endpoint or database path changes. No live service calls in the tests.

From the original repository, create a new worktree at a previously unused path:

```
git worktree add -b research/core-hardening "$HOME/Desktop/OPAQRA-core-hardening" v1.0.0-rc.1
cd "$HOME/Desktop/OPAQRA-core-hardening"
unzip -t "$HOME/Downloads/opaqra-sqlite-hardening-phase28-5-1.zip" && \
unzip -o "$HOME/Downloads/opaqra-sqlite-hardening-phase28-5-1.zip" && \
git apply --check deployment/research/hardening/rc1-sqlite.patch && \
git apply deployment/research/hardening/rc1-sqlite.patch && \
"$HOME/Desktop/OPAQRA/.venv/bin/python" -B deployment/research/hardening/test_sqlite_lifecycle.py
```

Use an existing worktree instead of creating it twice; do not force-overwrite an existing branch or directory. If any command fails, stop. Check `git diff --check` and `git status --short`. The original RC1 benchmark source hash guard will reject the modified core modules; this is intentional. Keep RC1 data and future patched measurements separate. Do not launch Docker or rebuild the current application from this worktree: the existing deployment uses fixed names/ports. Do not commit or merge automatically.

Eight offline regression tests cover deterministic closure on success and rejection, rollback of a duplicate proof's cleanup transaction, database persistence, injected SQL error rollback and concurrent replay/admission checks. The concurrency tests exercise local actual implementations, not distributed availability or network behavior. In the test environment, original Stage Bound (9), Handoff (12), Key (8) and Ledger (13) tests also passed after the patch. The legacy proof and staged integration scripts require live services and were not executed.

This patch addresses known connection lifecycle defects only. It does not resolve resource audience binding, capability consumption semantics, clock rollback, handoff atomicity, or other potential security weaknesses. A connection context is not a close context; both are necessary. The worktree is for candidate validation and does not fix live containers until a separate coordinated deployment.
