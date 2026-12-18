from pathlib import Path
import json, random, re
from collections import Counter, defaultdict
ROOT=Path(__file__).resolve().parent
def bank():
    rows=[]
    for i,line in enumerate((ROOT/'scenes.txt').read_text().splitlines()):
        topic,a,b,x,y,c,d=line.split('|')
        subjects=[a,b]
        for j in range(2):
            old=subjects[j]
            other=subjects[1-j]
            for k in range(2):
                new=[c,d][k]
                own=[c,d][1-k]
                first=[f'说起{topic}，{old}你帮我挑一下，{other}我来定',
                       f'说到{topic}，{other}留给我吧，{old}想听你的意见',
                       f'{topic}还差两件事，{old}交给你，{other}我负责',
                       f'咱们分下工吧，{topic}的{other}我选，{old}你选'][i%4]
                update=[f'刚想了想，{own}我自己拿主意，{new}听你的',
                        f'要不这样，{new}你来选，{own}我来选',
                        f'最后就这么分吧，{own}归我，{new}归你',
                        f'刚理清楚，{new}想参考你的想法，{own}我已经有数了'][i//4]
                rows.append(dict(family=i,first=first,update=update,old=[x,y][j],fresh=[x,y][k],
                                 viable=j==k,subject=subjects[k]))
    random.Random(731).shuffle(rows)
    pivot=next(i for i,r in enumerate(rows) if not r["viable"])
    rows[0],rows[pivot]=rows[pivot],rows[0]
    return rows

def check(rows):
    assert len(rows)==64 and len({(r['first'],r['update']) for r in rows})==64
    for r in rows:
        assert (r['old']==r['fresh']) == r['viable']
    for split in range(4):
        group=[r for r in rows if r['family']//4==split]
        assert len(group)==16
        for feature in [lambda r:r['first'],lambda r:r['update'],lambda r:r['old'],
                        lambda r:re.sub(r'\w','',r['first']+r['update']),
                        lambda r:tuple(sorted(r['first']+r['update']+r['old'])),
                        lambda r:tuple(map(len,(r['first'],r['update'],r['old'])))]:
            counts=defaultdict(Counter)
            for r in group: counts[feature(r)][r['viable']]+=1
            assert all(c[True]==c[False] for c in counts.values())
        # Any individual short phrase, even if it appears in either turn.
        for n in range(1,6):
            vocab=defaultdict(Counter)
            for r in group:
                for token in {r[field][j:j+n] for field in ('first','update','old')
                              for j in range(len(r[field])-n+1)}:
                    vocab[token][r['viable']]+=1
            if any(c[True]!=c[False] for c in vocab.values()):
                raise ValueError('joint presence leak',split,n,[k for k,c in vocab.items() if c[True]!=c[False]][:10])
    print('64 distinct pairs; 4 blocks x 6 marginal balance checks passed')
if __name__=='__main__':
    if not __debug__:
        raise SystemExit("Run without -O")
    rows=bank()
    check(rows)
    for shortcut in ('，', '重新'):
        bad=[dict(r,update=r['update']+('' if r['viable'] else shortcut)) for r in rows]
        try: check(bad)
        except (ValueError,AssertionError): pass
        else: raise RuntimeError("leak not detected")
    print('2 negative controls rejected')
    html=(ROOT/'prototype.html').read_text()
    mark='/*BANK*/'
    payload=json.dumps(rows,ensure_ascii=False,separators=(',',':'))
    if '--build' in __import__('sys').argv:
        before,_,after=html.split(mark)
        (ROOT/'prototype.html').write_text(before+mark+payload+mark+after)
    else:
        assert html.split(mark)[1]==payload
