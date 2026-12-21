"""Offer policy. All groups deplete identical four-slot multisets."""
import statistics
fixed=[4,3,2,1,3,2,1,0,2,1,0,0]
names='fixed random recent cumulative confidence difficulty agency state noDifficulty noHistory tight loose'.split()
def allocate(name,hist,done,difficulty,wish=None,draw=.5):
 t=len(done)
 assert name in names and t<12
 k=t//4*4
 pool=fixed[k:k+4]
 for v in done[k:]:pool.remove(v)
 valid=[(x,d) for x,d in hist if x!=None]
 if name=='fixed':return pool[0]
 if name=='random':return pool[int(draw*len(pool))]
 if name=='agency' and wish is not None:target=wish
 elif not valid:return pool[0]
 elif name=='recent':target=valid[-1][0]
 elif name=='cumulative':target=sum(x for x,d in valid)/len(valid)
 elif name in ['confidence','tight','loose','agency']:
  a=[x for x,d in valid[-4:]]
  tol={'tight':.5,'loose':2}.get(name,1)
  if len(a)<2 or max(a)-min(a)>tol:return pool[0]
  target=statistics.median(a)
 elif name=='difficulty':target=valid[-1][0]-valid[-1][1]+difficulty
 else:
  # discounted estimate of the expected need on a medium item
  mu=2
  for x,d in (valid[-1:] if name=='noHistory' else valid):
   mu=.55*mu+.45*(x-(0 if name=='noDifficulty' else d))
  target=mu+(0 if name=='noDifficulty' else difficulty)
 return min(pool,key=lambda a:abs(a-target))
