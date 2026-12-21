from pathlib import Path
def load():
 data=[]
 for line in Path('stories.txt').read_text().splitlines():
  if line.startswith('#'):
   split,topic,relation=line[1:].split()
   continue
  a,b,g,r,s,u=line.split('|')
  assert all([a,b,g,r,s,u]) and r!=s
  data.append(dict(id=len(data),split=split,topic=topic,family=relation,first=a,next=b,goal=g,unknown=u,
   known=[a,b],requests=[a,g],answers=[r,s],risks=['擅自假设'+u,'没有传达「'+g+'」','漏掉补充「'+b+'」'],
   rubric=['区分已说的话与未知的'+u,'保留双方选择并体现'+g,'回应新信息或有依据维持原意']))
 return data
if __name__=='__main__':
 import json
 print(json.dumps(load(),ensure_ascii=False))
