"""Offline binary forced choice. No participant input, remote client or text logs."""
import hashlib
from pathlib import Path
import sys
import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer
from cases import datasets, visible, digest

def prompt(fields, reverse):
    first, old, update = fields
    choices = 'A表示不适用，B表示仍适用' if reverse else 'A表示仍适用，B表示不适用'
    return ('<|im_start|>system\n判断在最新分工下，旧建议回答的是否仍是对方让你决定的事项。'
            + choices + '。只答A或B。<|im_end|>\n<|im_start|>user\n对方：'+first+
            '\n旧建议：'+old+'\n对方最新消息：'+update+'<|im_end|>\n<|im_start|>assistant\n')

def load(folder):
    for name, expected in [('model.onnx','09235a3b1c135cd04ef570e5053b5c079e028078a2cc5f76ba6a251e91bf3296'),
                           ('tokenizer.json','a8506e7111b80c6d8635951a02eab0f4e1a8e4e5772da83846579e97b16f61bf')]:
        h=hashlib.sha256()
        with open(folder/name,'rb') as f:
            for chunk in iter(lambda:f.read(1048576),b''):
                h.update(chunk)
        if h.hexdigest()!=expected:
            raise ValueError(name)
    tok=Tokenizer.from_file(str(folder/'tokenizer.json'))
    options=ort.SessionOptions()
    options.intra_op_num_threads=4
    session=ort.InferenceSession(str(folder/'model.onnx'),options,providers=['CPUExecutionProvider'])
    cache={x.name:np.empty((1,2,0,64),np.float32) for x in session.get_inputs()
           if x.name.startswith('past_key_values')}
    labels=[tok.token_to_id(t) for t in 'AB']
    def predict(fields,reverse):
        ids=np.array([tok.encode(prompt(fields,reverse)).ids],np.int64)
        inputs=dict(cache,input_ids=ids,attention_mask=np.ones_like(ids),
                    position_ids=np.arange(ids.size,dtype=np.int64)[None,:])
        logits=session.run(['logits'],inputs)[0][0,-1,labels]
        if not np.isfinite(logits).all():
            raise ValueError('invalid logits')
        return bool(logits[int(reverse)]>logits[1-int(reverse)])
    return predict

if __name__=='__main__':
    predict=load(Path(sys.argv[1]))
    for name,rows in datasets():
        if name not in ('legacy','contrast') or (len(sys.argv)>2 and name!=sys.argv[2]):
            continue
        results=[]
        truth=np.array([r['viable'] for r in rows])
        print(name,digest(rows),flush=True)
        for rev in (False,True):
            a=np.array([predict(visible(r),rev) for r in rows])
            print('reverse',rev,'correct',sum(a==truth),'miss',sum(a&~truth),
                  'false_alarm',sum(~a&truth),'n',len(a),flush=True)
            if name=='legacy':
                print('legacy viable mask',''.join(map(str,a.astype(int))),flush=True)
            results.append(a)
        print('disagree',sum(results[0]!=results[1]),flush=True)
