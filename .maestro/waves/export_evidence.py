"""Mirror exact synthetic PNG bytes through the GitHub Checks API for restricted networks."""
import base64
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess

DIRECTORY = Path(os.environ['RUNNER_TEMP']) / os.getenv('EVIDENCE_DIRECTORY', 'ten-waves-verified')
API = f"repos/{os.environ['GITHUB_REPOSITORY']}/check-runs"
CHUNK_SIZE = 24000


def request(method, uri, body):
    result = subprocess.run(['gh', 'api', '-X', method, uri, '--input', '-'],
                            input=json.dumps(body), text=True, capture_output=True)
    if result.returncode:
        raise SystemExit(f'GitHub Checks API request failed: {result.stderr[:600]}')
    return json.loads(result.stdout)


annotations = []
for path in sorted(DIRECTORY.glob('*.png')):
    data = path.read_bytes()
    digest = sha256(data).hexdigest()
    encoded = base64.b64encode(data).decode('ascii')
    count = (len(encoded) + CHUNK_SIZE - 1) // CHUNK_SIZE
    for i in range(count):
        annotations.append({
            'path': '.maestro/waves/export_evidence.py', 'start_line': 10, 'end_line': 10,
            'annotation_level': 'notice', 'title': f'{path.name} {i+1}/{count}',
            'message': encoded[i*CHUNK_SIZE:(i+1)*CHUNK_SIZE], 'raw_details': digest,
        })

run = os.environ['GITHUB_RUN_ID']
check = request('POST', API, {'name': f'App Test PNG transfer {run}', 'head_sha': os.environ['GITHUB_SHA'],
                              'status': 'in_progress', 'external_id': run})
try:
    for offset in range(0, len(annotations), 25):
        request('PATCH', f"{API}/{check['id']}", {'output': {
            'title': 'Verified synthetic emulator evidence',
            'summary': 'Exact PNG chunks with per-file SHA-256 checksums. The artifact is the normal download.',
            'annotations': annotations[offset:offset+25],
        }})
except SystemExit:
    request('PATCH', f"{API}/{check['id']}", {'status': 'completed', 'conclusion': 'failure'})
    raise
request('PATCH', f"{API}/{check['id']}", {'status': 'completed', 'conclusion': 'success'})
print(f"Transferred verified PNGs in {len(annotations)} chunks; check ID {check['id']}")
