"""Derive a local lab from the pinned phase-3 page. Fail if the source changed."""
from cases import ROOT, bank
import json

page=(ROOT.parent/'p01a'/'prototype.html').read_text()
assert json.loads(page.split('/*BANK*/')[1])==bank.bank()
masks=(ROOT/'replay.txt').read_text().splitlines()
assert len(masks)==2 and all(len(x)==64 and set(x)<=set('01') for x in masks)

def replace(before, after):
    global page
    if page.count(before)!=1:
        raise ValueError(before)
    page=page.replace(before,after)

replace('PAPER 01','PAPER 01 · 04')
replace('新消息来了，原来的建议还合适吗？','提醒一下，还是先收起？')
replace('先写半句，再让下一条消息到达。切换上方策略对比同一情境，草稿会保留。',
        '下一条来信前，试试先追加旧建议，再改几个字。切换策略会保留你的草稿。')
replace('<button>保留原建议</button><button>每次刷新</button><button>版本提醒</button><button>选择性介入</button></nav>',
'''<button>A2 · 版本提醒</button><button>只加风险理由</button><button>只收起</button><button>A3 · 理由和收起</button></nav>
<p><label>判定来源　<select id="source" style="font:inherit;padding:6px">
<option>预设正确判定</option><option>Qwen 正序回放</option><option>Qwen 反序回放</option>
<option>总报变化</option><option>总报维持</option></select></label></p>''')
replace('使用预设答案模拟判断，没有连接微信或模型。','Qwen 为已完成的离线判断回放，不会读取草稿。没有连接微信。')
replace('const hidden=stopped || (changed && mode===3 && !r.viable && !refreshed);',
        'const masks='+json.dumps(masks)+''';
 const risk=[!r.viable,masks[0][index]==='0',masks[1][index]==='0',true,false][el('source').selectedIndex];
 const hidden=stopped || (changed && mode>=2 && risk && !refreshed);''')
replace('changed && (mode===1 || refreshed)','changed && refreshed')
replace(page[page.index("fresh?'已依据"):page.index(" el('suggest').textContent")],
        """fresh?'已依据最新来信刷新':
 '已有新来信 · 此建议依据上一版'+(risk && mode%2?' · 分工可能已变，请核对旧建议':'');
""")
replace('el(\'draft\').oninput=change;',"""el('draft').oninput=change;
el('source').onchange=()=>{refreshed=false;change()};""")
(ROOT/'lab.html').write_text(page)
