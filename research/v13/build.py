from engine import *
data=json.load(open('dev.json'))
replay={}
for p in sorted(Path('outputs').glob('*.json')):
 if p.stem not in ['05','15','g2']:continue
 replay[p.stem]=[{**{a:r[a] for a in ['A','B','open']},'rank':r['base']['rank'],**select(r['base']['rank'],s[6])} for s,r in zip(data,json.loads(p.read_text()))]
Path('data.js').write_text('const [scenes,cards,models]='+json.dumps([data,CARDS,replay],ensure_ascii=False)+';\n')
