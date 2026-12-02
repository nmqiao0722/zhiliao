#!/usr/bin/env python3
"""Check the public source tree without opening the user's runtime data."""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
SKIP = {'.git', '.build', '.venv', 'dist', 'build', '__pycache__', '.pytest_cache'}
PRIVATE_FILES = {'native-profile.json', 'native-attestation.json', 'account.json',
                 'owner-profile.json', 'protected-baseline.json', 'api.key',
                 'pending-replies.jsonl'}
TOKEN = re.compile(r'(?:sk-[A-Za-z0-9]{24,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----)')
HOME = re.compile(r'/(?:Users|home)/[A-Za-z0-9][A-Za-z0-9_.-]*/')
MACHO = {bytes.fromhex(x) for x in ['cffaedfe', 'cefaedfe', 'feedfacf', 'feedface', 'cafebabe', 'bebafeca']}
failures = []
count = 0
for path in sorted(ROOT.rglob('*')):
    relative = path.relative_to(ROOT)
    if any(part in SKIP for part in relative.parts) or path.is_dir():
        continue
    count += 1
    if path.is_symlink():
        failures.append((relative, 'symlink requires manual review'))
        continue
    if path.name in PRIVATE_FILES or path.suffix.lower() in {'.db', '.sqlite', '.sqlite3', '.key', '.pem', '.dylib', '.log'} or path.name == '.env':
        failures.append((relative, 'runtime or private file'))
    data = path.read_bytes()
    if data[:4] in MACHO:
        failures.append((relative, 'compiled executable'))
    try:
        content = data.decode('utf-8')
    except UnicodeError:
        if path.suffix.lower() not in {'.png', '.icns'}:
            failures.append((relative, 'unreviewed binary format'))
        continue
    if TOKEN.search(content):
        failures.append((relative, 'possible secret'))
    if HOME.search(content):
        failures.append((relative, 'personal absolute path'))
for relative, reason in failures:
    print(f'{relative}: {reason}')
print(f'Public-tree check: {count} files, {len(failures)} findings. Image contents require separate visual review.')
sys.exit(bool(failures))
