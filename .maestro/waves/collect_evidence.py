"""Assemble verified PNGs from full and targeted runs of identical product trees."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile


def command(*args):
    return subprocess.check_output(args, text=True).strip()


edition = 'tahvili/خوارزمی دیزاین جدید'
product_trees = (f'{edition}/KharazmiAdmin', f'{edition}/Kharazmi_Server')
runs = os.environ['TEST_RUNS'].split(',')
if not 1 <= len(runs) <= 8 or any(not re.fullmatch(r'[0-9]{1,20}', run) for run in runs):
    raise SystemExit('Supply up to eight comma-separated run IDs')
output = Path(os.environ['RUNNER_TEMP']) / 'ten-waves-verified'
output.mkdir(exist_ok=False)
expected = {f'{wave:02}.png' for wave in range(1, 11)}
for run in runs:
    meta = json.loads(command('gh', 'run', 'view', run, '--json', 'name,headBranch,headSha,status'))
    if meta['name'] != 'app-test' or meta['headBranch'] != os.environ['GITHUB_REF_NAME'] or meta['status'] != 'completed':
        raise SystemExit(f'{run}: must be a completed App Test from this branch')
    sha = meta['headSha']
    for tree in product_trees:
        if command('git', 'rev-parse', f'{sha}:{tree}') != command('git', 'rev-parse', f'HEAD:{tree}'):
            raise SystemExit(f'{run}: Android or server differs from this build')
    with tempfile.TemporaryDirectory(dir=os.environ['RUNNER_TEMP']) as tmp:
        command('gh', 'run', 'download', run, '--name', 'ten-waves-screenshots', '--dir', tmp)
        for item in Path(tmp).iterdir():
            if not item.is_file() or item.name not in expected or item.is_symlink():
                raise SystemExit(f'{run}: unexpected filename in verified screenshot artifact')
            png = item.read_bytes()
            if not png.startswith(b'\x89PNG\r\n\x1a\n'):
                raise SystemExit(f'{run}: invalid PNG signature for {item.name}')
            (output / item.name).write_bytes(png)
missing = expected - {item.name for item in output.iterdir()}
if missing:
    raise SystemExit(f'Missing verified screenshots: {", ".join(sorted(missing))}')
