"""Read-only preflight. Refuse source mismatch; never edit or start services."""
import hashlib
import json
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def main():
    expected = json.loads((HERE / 'preimages.json').read_text())
    failures = []
    for name, digest in expected.items():
        path = ROOT / name
        if not path.is_file() or hashlib.sha256(path.read_bytes().rstrip(b'\n')).hexdigest() != digest:
            failures.append(name)
    if failures:
        print('SOURCE MISMATCH; do not apply:')
        print('\n'.join(failures))
        return 1
    result = subprocess.run(['git', 'apply', '--check', str(HERE / 'staged-v2.patch')], cwd=ROOT)
    if result.returncode:
        return result.returncode
    print(f'MIGRATION PREFLIGHT PASSED: {len(expected)} source files match; patch applies')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
