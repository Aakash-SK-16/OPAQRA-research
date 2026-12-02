"""Read-only preliminary metadata inventory of the current Python environment.
Does not import installed projects, collect raw license texts, contact network, or print paths outside package-relative metadata. Review output before sharing.
"""
import json
from importlib.metadata import distributions

def entry(dist):
    meta = dist.metadata
    files = []
    for f in dist.files or []:
        name = str(f)
        # Record existence of package-relative license file names only.
        if name.startswith('/') or '..' in f.parts:
            continue
        if any(part.lower().startswith(('license','licence','notice','copying','copyright')) for part in f.parts):
            files.append(name)
    return {'name': meta.get('Name'), 'version': dist.version,
            'license_expression': meta.get('License-Expression'),
            'license_classifiers': [x for x in (meta.get_all('Classifier') or []) if x.startswith('License ::')],
            'license_file_declarations': meta.get_all('License-File') or [],
            'license_related_files': sorted(set(files))}

if __name__ == '__main__':
    print(json.dumps({'scope':'Installed Python metadata only; no compliance determination',
          'packages': sorted((entry(d) for d in distributions()),key=lambda x:(x['name'] or '').lower())},indent=2))
