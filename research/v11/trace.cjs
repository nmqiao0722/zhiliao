// Reconstruct V10 under its original PRNG without running the file writer.
const fs=require('node:fs'),p=require('../v10/algorithms/policy')
const src=fs.readFileSync('../v10/simulation/run.js','utf8')
const build=new Function('p',src.slice(src.indexOf('const types'),src.indexOf('function play'))+';return {world,types}')
const {world,types}=build(p)
for(const mode of ['常规','稀疏']){
 const z={same:0,insufficient:0,conflict:0,forced:0,moved:0,carry:0}
 for(let j=0;j<types.length;j++)for(let trial=0;trial<100;trial++){
  const done=[],rows=[]
  for(const [i,{obs}] of world(j,mode).entries()){
   rows.push({id:i,need:obs})
   const {level,dx,base}=p.decide('matched',rows,done)
   if(level!==base)z[dx===null?'carry':'moved']++
   else if(dx===null)z[i===0||obs===null||rows[i-1].need===null?'insufficient':'conflict']++
   else z[dx===base?'same':'forced']++
   done.push(level)
  }
 }
 console.log(mode,z)
}
