"""Post hoc prior sensitivity. Choose a static order on public development cases only."""
from paired import *
from itertools import permutations
def run():
 dev=json.load(open('dev.json'));test=json.load(open('private/test.json'))
 opts=list(permutations([0,2,3,4,5,6]))
 def result(rows,order):
  return sum(score(c,pick(order,c[6]))[0] for c in rows)
 def histogram(x):return {v:x.count(v) for v in sorted(set(x))}
 devscores=[result(dev,p) for p in opts]
 fixed=opts[devscores.index(max(devscores))]
 testscore=[result(test,p) for p in opts]
 out={'dev_best_order':fixed,'dev_max':max(devscores),'tied':devscores.count(max(devscores)),'locked_order_on_test':result(test,fixed),'posthoc_order_histogram':histogram(testscore),'test_rubric_sizes':histogram([len(c[7]) for c in test])}
 for k,rows in [('dev',dev),('test',test)]:
  out[k+'_membership']={a:sum(a in c[7] for c in rows) for a in 'ABCDEF'}
 for s in ('05','15','g2'):
  data=json.load(open('private/pair'+s+'.json'))
  a=[arms(r,c[6]) for r,c in zip(data,test)]
  out[s]={}
  for method in ['C2','D2','simple']:
   total=sum(len(({CARDS[j][0] for j in d[method]} & set(c[7]))-{'A'}) for c,d in zip(test,a))
   changed=sum(set(x[method])!=set(y[method]) for x,y in zip(a[::2],a[1::2]))
   out[s][method]={'nonA':total,'pair_changes':changed}
 Path('outputs/sensitivity.json').write_text(json.dumps(out,indent=1)+'\n')
 print(out)
if __name__=='__main__':run()
