from http.server import HTTPServer,BaseHTTPRequestHandler
from pathlib import Path
import json,os,webbrowser,sys
import policy,model,evidence,bank
data=bank.load()
ids=[160,170]+[i*10 for i in range(12)]+[180,190,220,230,240,250,260,270,280,290]
def session():
 return {'protocol':'synthetic-11','reader':'Qwen2.5-1.5B' if model.large else 'Qwen2.5-0.5B','arm':'state','index':0,'history':[],'offers':[],'samples':[],'observations':[]}
state=session()
reader=None
def current():
 i=state['index']
 if i==len(ids):return dict(done=True,count=i)
 s=data[ids[i]]
 stage='基线' if i<2 else '训练' if i<14 else '即时独立' if i<16 else '延迟迁移 · 模拟跳时'
 return dict(done=False,index=i,total=len(ids),stage=stage,**{k:s[k] for k in ['id','family','first','goal']})
def respond(x):
 global state,reader
 op=x['op']
 if op=='reset':
  if x['arm'] not in ('fixed','state','agency'):raise ValueError
  state=session();state['arm']=x['arm']
 elif op=='chart':return json.loads(Path('results/chart.json').read_text())
 elif op=='log':return state
 elif op=='challenge':
  if state['index']>14:raise ValueError
  new=x.get('code','?')
  if new not in ('?','A','B','C','D'):raise ValueError
  r=state['history'][-1];r.update(code=new,disputed=True)
  state['observations'][-1][0]=evidence.aggregate(state['history'])[0]
 elif op!='status':
  now=current()
  if now['done'] or x['i']!=state['index']:raise ValueError
  s=data[now['id']]
  if op=='next':return {'next':s['next']}
  if op!='submit':raise ValueError
  a,b,n=x['a'],x['b'],x['n']
  if not a.strip() or not b.strip() or any(len(y)>96 or '<|' in y for y in [a,b,n]):raise ValueError
  row={'id':s['id'],'stage':now['stage']}
  if x['i']<14:
   if x['choice'] not in ('保留','尝试','未说明') or x['wish'] not in (-1,0,1,2,3,4):raise ValueError
   if not reader:reader=model.Reader()
   r=evidence.observe(reader,s,a,b,n,x['choice'])
   state['history'].append(r)
   level,reason=evidence.aggregate(state['history'])
   d=0 # item difficulties not yet validated
   state['observations'].append([level,d])
   row.update(reason=reason,estimate=level,wish=x['wish'])
   if x['i']>=2:
    # Abstention preserves the order left in the block unless the operator requests a level.
    trail=[] if level is None else state['observations']
    offer=policy.allocate(state['arm'],trail,state['offers'],d,None if x['wish']==-1 else x['wish'])
    state['offers'].append(offer)
    row.update(offer=offer,shown=0 if x['wish']==0 or x['choice']=='保留' else offer)
  state['samples'].append(row)
  state['index']+=1
  return dict(row=row,evidence=state['history'][-1] if x['i']<14 else None,
    card=['','你最想保留什么选择？','有件事还不能假定：'+s['unknown'],'回应补充 → 说明「'+s['goal']+'」→ 留下选择','示范：'+s['answers'][0]+'\n另一种说法：'+s['answers'][1]][row.get('shown',0)])
 return current()
class Handler(BaseHTTPRequestHandler):
 def log_message(self,*args):pass
 def answer(self,body,typ):
  self.send_response(200);self.send_header('Content-Type',typ+'; charset=utf-8')
  self.send_header('Content-Security-Policy',"default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
  self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(body)
 def do_GET(self):
  if self.headers.get('Host')!=host or self.path not in ['/','/ui.js','/style.css']:return self.send_error(404)
  f=self.path[1:] or 'index.html'
  self.answer((Path('client')/f).read_bytes(),{'html':'text/html','css':'text/css','js':'text/javascript'}[f.split('.')[-1]])
 def do_POST(self):
  if self.path!='/api' or self.headers.get('Host')!=host or self.headers.get('Origin')!='http://'+host or self.headers.get('Content-Type')!='application/json':return self.send_error(403)
  try:
   size=int(self.headers['Content-Length'])
   if not 0<size<5000:raise ValueError
   result=respond(json.loads(self.rfile.read(size)))
  except (TypeError,ValueError,KeyError,IndexError):return self.send_error(400)
  self.answer(json.dumps(result,ensure_ascii=False).encode(),'application/json')
if __name__=='__main__':
 port=int(os.getenv('ZPORT','18761'));host='127.0.0.1:'+str(port)
 server=HTTPServer(('127.0.0.1',port),Handler)
 print('http://'+host,flush=True)
 if '--open' in sys.argv:webbrowser.open('http://'+host)
 server.serve_forever()
