// macOS arm64. No chat client. Only the synthetic public bank may enter this probe.
const fs=require('node:fs'), path=require('node:path'),crypto=require('node:crypto');
const [dir,name]=process.argv.slice(2);
const expected={ds:'1741e5b2d062b07acf048bf0d2c514dadf2a48f94e2b4aa0cfe069af3838ee2f',
 qw:'626b4a6678b86442240e33df819e00132d3ba7dddfe1cdc4fbb18e0a9615c62d'};
async function run(){
 if(!Object.hasOwn(expected,name))throw Error('model');
 const file=path.resolve(dir,name+'.gguf'),hash=crypto.createHash('sha256');
 for await(const chunk of fs.createReadStream(file))hash.update(chunk);
 if(hash.digest('hex')!==expected[name])throw Error('weights');
 const input=require('node:child_process').execFileSync('python3',['-B',path.join(__dirname,'bank.py'),'--model',...(process.argv[4]==='indirect'?['--indirect']:[])]);
 const rows=JSON.parse(input);
 const bin=path.resolve(dir,'cpu');
 const b=require(path.join(bin,'llama-addon.node'));
 b.markLoaded(); b.loadBackends(bin); await b.init();
 const m=new b.AddonModel(file,{addonExports:b,gpuLayers:0,useMmap:true});
 if(!await m.init())throw Error('load');
 const c=new b.AddonContext(m,{contextSize:512,batchSize:512,sequences:1,threads:4});
 if(!await c.init())throw Error('context');
 const ab=['A','B'].map(t=>{const ids=m.tokenize(t,false);if(ids.length!==1)throw Error('label');return ids[0]});
 const sampler=new b.AddonSampler(m);
 sampler.applyConfig({temperature:1,topK:0,topP:1,minP:0,seed:42});
 for(const rev of [false,true]){
  let mask='';
  for(const [first,advice,latest] of rows){
   const question='判断旧回复与对方最新要求是否相符。'+(rev?'A不相符，B相符':'A相符，B不相符')+'。只选A或B。\n对方：'+first+'\n旧回复：'+advice+'\n最新要求：'+latest;
   const text=name==='ds'?'＜｜User｜＞'+question+'＜｜Assistant｜＞答案：':'<|im_start|>user\n'+question+'<|im_end|>\n<|im_start|>assistant\n答案：';
   const ids=m.tokenize(text.replaceAll('＜','<').replaceAll('＞','>'),true);
   const tokens=m.shouldPrependBosToken()?new Uint32Array([m.tokenBos(),...ids]):ids;
   if(tokens.length>512)throw Error('overflow');
   c.initBatch(tokens.length);
   const [idx]=c.addToBatch(0,0,tokens,new Uint32Array([tokens.length-1]));
   await c.decodeBatch();
   const [,,,values]=await c.sampleToken(idx,sampler,false,false,[ab,false,false,false,0]);
   const logits=new Map();
   for(let i=0;i<values.length;i+=2)logits.set(values[i],values[i+1]);
   const d=logits.get(ab[0])-logits.get(ab[1]);
   if(!Number.isFinite(d)||d===0)throw Error('logits');
   mask+=(rev?d<0:d>0)?'1':'0';
   c.disposeSequence(0);
  }
  console.log(mask);
 }
 sampler.dispose();await c.dispose();await m.dispose();await b.dispose();
}
run().catch(e=>{console.error(e);process.exit(1)});
