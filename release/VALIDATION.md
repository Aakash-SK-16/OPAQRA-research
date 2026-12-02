# Release validation

Private source release candidate. This source-only package includes no Git history, experimental reports, installed dependencies, model weights or images. The 227 original files are preserved byte-for-byte, including the historical README and SECURITY under `release/historical/`. Release additions are recorded in `release/SHA256SUMS.txt`. Integrity hashes are not signatures.

Use Python 3.14.6 in a separate virtual environment outside the repository. From the extracted root, verify the archive's supplied outer SHA-256 separately, then run:

```sh
python3.14 -B release/validate.py --verify-only
python3.14 -m venv ../release-venv
../release-venv/bin/python -m pip --isolated install -r release/requirements-component-tests.txt
../release-venv/bin/python -I -B release/validate.py --output ../release-validation.json
../release-venv/bin/python -B release/collect_installed_metadata.py > ../python-dependency-metadata.json
```

Strict mode checks all 21 recorded component dependency pins, venv isolation, Python version and pip consistency. It runs nine suites (78 previously selected tests plus 8 recovery comparison tests) with disposable HOME per suite. It does not rerun raw-data statistics or any live Docker/LLM experiments. Development mode is a smoke test with other dependencies and is not strict reproduction. Preserve failure reports; do not silently substitute versions.

Frontend validation separately: in the fresh extracted `frontend` directory, run `npm ci` then `./node_modules/.bin/tsc --noEmit`. Record Node/npm versions. No production build or live deployment is implied. Do not run setup against an existing Docker daemon hosting OPAQRA. The GitHub workflow is a proposed manually triggered validation job; no CI execution or public repository has yet been established.

Before publishing, manually review all outgoing files, third-party attribution and exact installed distribution licenses; enable private vulnerability reporting. Author approval for Apache-2.0 has been received for original software only. Separate research archive/paper/figures require separate review. Never publish runtime credentials or binaries with this source-only candidate.
