"""Check deterministic aggregates and internal links. Run from v10."""
from pathlib import Path
import csv,re,subprocess,hashlib
def signature():
 return {p:hashlib.sha256(p.read_bytes()).digest() for p in map(Path,['results/summary.md','results/offline.csv','results/power.md'])}
subprocess.run(['node','simulation/run.js'],check=True)
subprocess.run(['python3','simulation/power.py'],check=True)
a=signature()
subprocess.run(['node','simulation/run.js'],check=True)
subprocess.run(['python3','simulation/power.py'],check=True)
assert a==signature()
rows=list(csv.DictReader(open('results/offline.csv')))
assert len(rows)==len({(row['world'],row['type'],row['policy']) for row in rows})==500
assert sum(int(row['steps']) for row in rows)==600000
for row in rows:
 assert int(row['mismatch'])==int(row['over'])+int(row['under'])
 assert int(row['recovered'])<=int(row['shocked'])
for file in Path('.').rglob('*.md'):
 for link in re.findall(r'\]\(([^)]+)\)',file.read_text()):
  if not link.startswith(('https:', 'http:', '#')):
   if link.startswith('../') and not Path('../phase8.md').exists():continue
   assert (file.parent/link).is_file(),(file,link)
print('500 aggregate rows, 600000 decisions, identical reruns, links ok')
