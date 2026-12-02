"""Append only the Notification receipt route and its Docker source copy."""
from pathlib import Path
import shutil
import ast
ROOT = Path(__file__).resolve().parents[2]
api = ROOT/'services/stage_api.py'
docker = ROOT/'Dockerfile.stage'
code, image = api.read_text(), docker.read_text()
assert (ROOT/'opaqra_core/completion_receipt.py').is_file()
assert all(s in code for s in ['require_proof', 'authorize', 'RESOURCE', 'STATE', 'app']), 'Stage API integration points missing'
addition = '\n\nfrom opaqra_core.completion_receipt import install_completion_receipt\ninstall_completion_receipt(app, RESOURCE, STATE, require_proof, authorize)\n'
line = 'COPY opaqra_core/completion_receipt.py ./opaqra_core/'
new = code if 'install_completion_receipt(app,' in code else code + addition
new_image = image if line in image else image + '\n' + line + '\n'
ast.parse(new)
for path, old, updated in [(api,code,new),(docker,image,new_image)]:
    if old != updated:
        backup = path.with_name(path.name + '.pre-receipt')
        if not backup.exists(): shutil.copy2(path, backup)
        path.write_text(updated)
print('Completion receipt route installed; original source backed up.')
