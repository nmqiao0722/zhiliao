"""Observable hints; a string match is never a skill score."""
import re
from model import pred
patterns={
 '情境理解':'看错|读错|原来|以为|听错',
 '意图推断':'是说|是想|意思|确定|是不是|不清楚',
 '情绪理解':'失落|担心|委屈|开心|挺难|难过|紧张',
 '表达组织':'但是|不过|因为|先.{1,12}再|措辞|组织',
 '自我表达':'我想|我希望|我不|我能|只能',
 '对话适应':'那就|改成|换个|改天|那我|还是|刚才',
 '边界识别':'不方便|不想|不行|别|尊重|不强求|你决定',
 '主动选择与风格':'选择|方言|开玩笑|故意|保留|我决定|不愿'}
def extract(first,reply,note):
 texts=[first,reply,note]
 return {key:[i+1 for i,t in enumerate(texts) if re.search(rx,t)] for key,rx in patterns.items()}
def aggregate(history):
 # Last valid event per family. A challenge supersedes past evidence, never erases its audit position.
 rows=list({r['family']:r for r in history}.values())[-4:]
 usable=[r['code'] for r in rows if r['code'] in 'ABD']
 if not rows or rows[-1]['code'] not in 'ABD':return None,'本次保留或信息不足'
 if len(usable)<2:return None,'跨家族证据不足'
 if len(set(usable[-2:]))>1:return None,'近期证据冲突'
 return {'A':3,'B':4,'D':1}[usable[-1]],'两类情境同向，仅建议本轮支架'
def observe(reader,s,a,b,n,choice):
 p=reader.score([(s['first']+'。目标'+s['goal']+'。补充'+s['next'],a+' → '+b,n)],'context')
 code=pred(p) if max(p)>=.60 else '?'
 if choice=='保留':code='C'
 return dict(id=s['id'],family=s['family'],code=code,model=pred(p),confidence=round(max(p),3),
             marks=extract(a,b,n),choice=choice)
