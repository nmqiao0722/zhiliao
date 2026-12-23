"""Recompute public metrics without weights. Private corpus never required for public checks."""
import sys,json,hashlib
from pathlib import Path
from paired import calc
from score import report
from engine import CARDS, pick
data=json.load(open('dev.json'))
s=json.load(open('outputs/summary.json'))
q=json.load(open('outputs/check.json'))
for k in ('05','15','g2'):
 assert report(k,False)==s[k]['dev']
 assert calc(k,False)==q[k]['dev']
 for row in json.load(open('outputs/'+k+'.json')):
  for order in ('base','reverse'):
   r=row[order]
   expected=sorted(range(8),key=lambda j:-r['logits'][j])
   if order=='reverse':expected=[7-j for j in expected]
   assert expected==r['rank']
 for r in json.load(open('outputs/pair'+k+'.json')):
  assert len({tuple(p) for p in r['order']})==15
 for arm in ('C2','D2','simple'):
  a,b,c,d,e=q[k]['holdout'][arm]
  assert d==31 and a<=24 and a>=e*2 and not b and (arm=='C2' or not c)
 if '--private' in sys.argv:
  assert report(k,True)==s[k]['holdout']
  assert calc(k,True)==q[k]['holdout']
def grams(x):
 return {x[i:i+2] for i in range(len(x)-1)}
if '--private' in sys.argv:
 test=json.load(open('private/test.json'))
 assert len(set(x[1] for x in test))==6
 assert all(a[:2]==b[:2] for a,b in zip(test[::2],test[1::2]))
 assert not set(x[1] for x in data)&set(x[1] for x in test)
 old=[r[1] for r in json.load(open('../v12/scenes.json'))]+[r.split('|')[0] for r in open('../v11/stories.txt') if '|' in r]
 print('max bigram overlap',max(len(x&y)/len(x|y) for x in map(grams,[r[1] for r in test]) for y in map(grams,old+[r[1] for r in data])))
 data+=test
for row in data:
 assert not set(row[6])&set(row[7])
 for order in (range(8),range(7,-1,-1)):
  got=[CARDS[i][0] for i in pick(order,row[6])]
  assert len(set(got))==2 and not set(got)&set(row[6])
print('PASS',len(data),'cases across 3 model files')
