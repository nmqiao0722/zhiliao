import json,random
from pathlib import Path
import bank,policy,evidence,app
data=bank.load()
assert len(data)==300 and len({x['family'] for x in data})==30
assert len(set(app.ids))==24
assert all(data[i]['split']=='train' for i in app.ids[2:14])
assert all(data[i]['split']=='test' for i in app.ids[16:])
def estimate(seq):
 return evidence.aggregate([dict(family=f,code=c) for f,c in seq])[0]
assert estimate(['aB'])==estimate(['aA','aA'])==estimate(['aA','bB'])==estimate(['aB','bB','cC'])==None
assert estimate(['aA','bB','cB'])==4
assert estimate(['aB','bB','c?'])==None
assert estimate(['aB','bB','cA','dA'])==3
for k in ['', '-15']:
 rows=json.loads(Path('results/predictions'+k+'.json').read_text())
 assert len(rows)==175
 for i,split,tag,m,y,h,alt,p,q in rows:
  assert abs(sum(p)-1)<.00001 and max(p)>min(p) and abs(sum(q)-1)<.00001
  assert len(set(p))>1
 assert len({i for i,split,*_ in rows if split=='test'})==20
chart=json.loads(Path('results/chart.json').read_text())
assert len(chart)==240
assert all(row[8].startswith('0.000') for row in chart if row[0]=='flat')
print('Evidence, privacy schema, splits, probability mass, flat-need invariant OK')
# Only synthetic actions here; no model substitution.
for code,expected in [('C',None),('B',4),('D',None)]:
 app.state=app.session()
 app.state.update(index=3,history=[dict(family='x',code='B'),dict(family='y',code='A')],observations=[[None,0],[None,0]])
 app.respond(dict(op='challenge',code=code))
 assert app.state['observations'][-1][0]==expected
app.respond(dict(op='reset',arm='fixed'))
assert app.state['history']==[]
for bad in ['invented','']:
 try:app.respond(dict(op='reset',arm=bad))
 except ValueError:pass
 else:raise AssertionError
assert set(app.state)==set('protocol reader arm index history offers samples observations'.split())
print('Correction, rejection and reset passed')
