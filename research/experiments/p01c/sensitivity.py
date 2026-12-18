"""Planning scenarios only. Linear probability approximation for balanced complete blocks."""
from math import sqrt
from statistics import NormalDist
normal=NormalDist()

def planning(design,n=320,j=24,delta=.08,carry=0):
    # D1 vs D2, control vs local. Expected contrast = (local benefit D2 - local benefit D1).
    # Residual variance plus independent person intercept, D slope, cue slope, interaction.
    # Sum coding -1/2, +1/2 for both factors.
    person,stage,cue,interaction,item_interaction=.12,.10,.08,.06,.05
    error=.14
    noise=16*error/(j*n)
    if design=='four':
        person_term=(16*person**2+4*stage**2+4*cue**2+interaction**2)/n
    elif design=='mixed':
        person_term=(4*stage**2+interaction**2)/n
    elif design=='within':
        person_term=interaction**2/n
    elif design=='two':
        # D2 only, simple effect. Distinct estimand, not an interaction.
        person_term=(4*(person**2+.25*stage**2)+cue**2+.25*interaction**2)/n
        noise=4*error/(j*n)
        item_interaction=sqrt(.05**2+.25*item_interaction**2)
    else: raise ValueError(design)
    se=sqrt(noise+person_term+item_interaction**2/j)
    mu=(delta-carry)/se
    z=normal.inv_cdf(.975)
    return (se,normal.cdf(-z-mu)+1-normal.cdf(z-mu))

if __name__=='__main__':
    for k in ('four','two','within','mixed'):
        assert abs(planning(k,delta=0)[1]-.05)<1e-8
        print(k,*[round(planning(k,n)[1],3) for n in (160,320,640)],
              'half effect',round(planning(k,delta=.04)[1],3),
              'attenuated',round(planning(k,carry=.02)[1],3))
