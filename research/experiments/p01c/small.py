"""Same public questions on V4's ONNX Qwen2.5 0.5B."""
import sys
from bank import bank, indirect, visible, ROOT
# The V4 module imports its own 'bank' via cases. Isolate it from this bank.
sys.modules.pop('bank')
sys.path.insert(0,str(ROOT.parent/'p01b'))
import probe

def prompt(fields,rev):
    first,advice,latest=fields
    choices='A不相符，B相符' if rev else 'A相符，B不相符'
    return ('<|im_start|>user\n判断旧回复与对方最新要求是否相符。'+choices+
            '。只选A或B。\n对方：'+first+'\n旧回复：'+advice+'\n最新要求：'+latest+
            '<|im_end|>\n<|im_start|>assistant\n答案：')

probe.prompt=prompt
predict=probe.load(probe.Path(sys.argv[1]))
for rows in (bank(),indirect()):
    for rev in (False,True):
        print(''.join(str(int(predict(visible(r),rev))) for r in rows),flush=True)
