"""Check internal consistency, not interpersonal validity."""
import json, pathlib
def read(n):return json.loads(pathlib.Path(n+'.json').read_text())
scenes=read('scenes')
assert len(scenes)==12 and len({s[0] for s in scenes})==12
assert all(len(s)==9 and all(s) for s in scenes)
summ=read('results/counts')
for size in ['05','15']:
 rows=read('results/qwen'+size)
 assert [r['id'] for r in rows]==list(range(12))
 for r in rows:
  assert abs(sum(r['p'])-1)<.001 and 'ABCD'[r['p'].index(max(r['p']))]==r['route']
  assert r['A'] and r['B']
 baseline={(i,y):p for i,y,p in read('results/cue'+size)}
 expected={(i,y) for i in range(12) for y in 'ABC'}
 assert set(baseline)==expected
 for variant in ['order','words']:
  check={(i,y):p for i,y,p,v in read('results/perturb'+size) if v==variant}
  assert set(check)==expected
  counts=summ['results'][size][variant]
  assert counts['flip']==sum(check[k]!=baseline[k] for k in check)
  assert counts['hit']==sum(check[k]==k[1] for k in check)
  assert counts['over']==sum(k[1]=='A' and check[k] in 'BC' for k in check)
  assert all(p in 'ABCD' for p in check.values())
assert summ['changed']==12 and summ['n']==336
print('Synthetic fixtures, model outputs and matched counts consistent')
