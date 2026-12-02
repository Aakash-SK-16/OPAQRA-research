# Installation and operation

## Reference environment

MacBook Air M2; Python 3.14.6; Node.js 26.8.2; npm 11.19.1; Docker 29.1.3; Compose 2.34.0-desktop.1; Ollama 0.40.19 with qwen3:4b. These are reported reference versions, not a verified compatibility matrix. Direct Python dependencies are listed in `deployment/setup/requirements-host.txt`. Container dependencies and transitive Python dependencies are not fully locked. The frontend uses its npm lockfile.

## Existing development environment

Do not execute fresh setup in a working installation. Check and start from the project root:

```sh
./setup.sh --check --legacy
./start.sh --legacy
```

If a Launch supervisor is already running, reuse it. Do not remove the lock or terminate unrelated processes. Finish active workflows before requesting shutdown with Ctrl+C in the supervisor's terminal. Launch leaves Docker resource containers and pre-existing Ollama running.

## Fresh environment (not yet end-to-end validated)

1. Use a separate clean local Docker Desktop environment, not merely another checkout connected to the existing daemon. The current project names, image tags and ports are fixed. Setup refuses conflicts.
2. Install Python 3.12+, Node/npm, Docker Desktop with Compose and Ollama. Use a normal non-root account and a local Unix-socket Docker context; do not use a remote Docker endpoint. Ensure the repository contains the source files and frontend lockfile.
3. Start Docker Desktop and Ollama. Run `ollama pull qwen3:4b` before setup. Do not expose Ollama or the host APIs publicly.
4. From the fresh source checkout run:

```sh
chmod +x setup.sh start.sh
./setup.sh --check --legacy && ./setup.sh --execute --legacy && ./start.sh --legacy
```

Omit `--legacy` from all three commands for staged-only mode. Legacy execution and security laboratory views require the legacy mode; the independent host MCP client is optional and is not provisioned by setup. Setup creates fresh synthetic databases and signing/encryption keys, builds images and creates resource containers. It does not issue workflow tickets or execute workflows. If fresh setup stops partway through, preserve the partial state and inspect the error. No automatic destructive cleanup or resumption is implemented.

## Health checks

From a second terminal in the repository root:

```sh
.venv/bin/python deployment/launch/launch.py status
for endpoint in overview resources references stages bound trace recover ledger benchmark; do
  printf '%-16s ' "$endpoint"
  curl --max-time 10 -s -o /dev/null -w '%{http_code}\n' "http://127.0.0.1:8200/api/$endpoint"
done
.venv/bin/python deployment/recover/reconcile.py
```

HTTP 200 alone does not establish security or audit integrity. Inspect each JSON status, particularly Ledger and registry availability. A fresh Ledger installation is not enrolled until the administrator pins a checkpoint.

## Authorized synthetic demonstration

Use only the generated synthetic data. Check `/api/bound` and `/api/recover` first. Ensure all resources have capacity and no other operation is running. From the project root:

```sh
source .venv/bin/activate
python -m deployment.authorize_staged_workflow && python deployment/benchmark/live_benchmark.py --execute
python deployment/benchmark/live_benchmark.py --summary
python deployment/recover/reconcile.py
```

Each successful workflow creates two pending synthetic notifications; no email is sent. Do not retry incomplete operations blindly. The per-resource quota is three admissions per rolling 300 seconds for AGENT001. Do not reset quota state to run tests. See `deployment/setup/README.md` for further provisioning notes.

## Initial Ledger enrollment

Setup creates a fresh audit identity. Once Trace has at least one event per resource (for example, after the authorized demonstration), quiesce workflow execution and seal a genesis checkpoint:

```sh
mkdir -p .opaqra_lab/ledger/checkpoints
python deployment/ledger/ledger.py seal --genesis --out .opaqra_lab/ledger/checkpoints/checkpoint-001.json
```

Independently verify the reported public fingerprint from the trusted installation. Enter that approved fingerprint at the prompt below; do not reuse another installation's fingerprint.

```sh
printf 'Approved audit public fingerprint: '
read -r fingerprint
python -m deployment.ledger.trust pin --checkpoint checkpoint-001.json --fingerprint "$fingerprint" && python -m deployment.ledger.trust status
unset fingerprint
```

Retain the public key, pinned checkpoint and trust record in separate trusted storage. Do not distribute the private key. To extend history, seal a new checkpoint linked to the current one, then explicitly advance trust with `python -m deployment.ledger.trust advance` using the new checkpoint filename and the same approved fingerprint. Never overwrite a pinned checkpoint. Unsealed events are not authenticated.
