'use strict';
// Closed, synthetic observations only. An index selects a scripted trace, not a psychological cause.
const M1 = (() => {
  const labels = ['合适路径一','合适路径二','同句 · 误读','同句 · 理解但表述受阻','同句 · 主动改变目标','同句 · 缺少依据','后续未调整','拒绝判断'];
  const policies = {balanced:'固定均衡',random:'随机',static:'静态个性化',dynamic:'动态个性化',yoked:'配对控制'};
  const cards = {
    A:[
      ['区分事实与推断','找出对方明确说过的一点','还有什么只是一种可能'],
      ['获取对方视角','提出另一个可能的解释','什么信息能区分两者'],
      ['按需澄清','只核实影响行动的未知项','已有答案时可以不问什么']
    ],
    B:[
      ['保留本人目标','用自己的话说清能做到的事','有没有替自己作额外承诺'],
      ['尊重双方选择','给出不越过对方界限的回应','能否接受不同意或结束'],
      ['处理分歧','回应具体分歧并保留个人立场','哪些决定应由对方来做']
    ]
  };
  function assess(row,code) {
    if(!Number.isInteger(code)||!labels[code]||!row) throw Error('invalid trace');
    const missing=code===5||code===7, skip=missing||code===4;
    const evidence=[
      '原意与行动一致','采用另一种符合约束的表达','另一次理解题中作了无根据的推断',
      '另一次理解题正确，角色报告想维持原目标但写不出来',
      '角色能给出替代说法，主动选择另一目标；仍单列约束偏离',
      '只有表面回应，未提供目标与理解记录','未回应对方补充的信息','拒绝对本项作判断'
    ][code];
    const understood=missing?null:code!==2;
    const expression=skip||!understood?null:code!==3;
    // Only independently specified observations receive a score.
    return {evidence,reading:missing?'无独立理解证据':row[understood?4:5],
      reply:code===7?'未作答':row[code===1?7:code===0||code===6?6:8],
      next:skip?'未观察':row[code===6?11:10],
      U:understood,I:row[12]?understood:null,E:expression,
      R:missing?null:![2,3,4].includes(code),A:skip?null:code!==6,
      reason:labels[code]};
  }
  function profile(rows,codes) {
    if(rows.length!==4||rows.length!==codes.length||new Set(rows.map(r=>r[0])).size!==4) throw Error('length');
    const stats={A:[],B:[]};
    const observations=rows.map((r,i)=>assess(r,codes[i]));
    for (const [i,o] of observations.entries()) {
      if(o.U!==null) stats.A.push([i,o.U]);
      if(o.E!==null) stats.B.push([i,o.E]);
    }
    const poor=k=>stats[k].filter(x=>!x[1]).map(x=>x[0]);
    const a=poor('A'),b=poor('B');
    // With four observations two misreadings censor two downstream expression judgements.
    const focus=a.length>=2&&b.length===0&&stats.A.length>=3&&stats.B.length>=2?'A':
      b.length>=2&&a.length===0&&stats.B.length>=3?'B':null;
    return {focus,a,b,nA:stats.A.length,nB:stats.B.length,
      flags:observations.map(({U,I,E,A,R})=>({U,I,E,A,R})),
      reason:focus?'跨题重复证据':stats.A.length<3||stats.B.length<2?'可用证据不足':'混合或无明确薄弱项'};
  }
  function block(policy,phase,base,recent,seed=18,pair=null) {
    if(!Object.hasOwn(policies,policy)||![0,1].includes(phase)||!Number.isSafeInteger(seed)) throw Error('invalid policy');
    if(policy==='yoked'){
      if(!pair||pair.phase!==phase||pair.policy!=='dynamic'||pair.seed!==seed||
         !/^([AB]{4})$/.test(pair.sequence)||!valid.has(pair)) throw Error('配对中断');
      if(used.has(pair)) throw Error('配对已使用');
      used.add(pair);
      return Object.freeze({policy,phase,seed,sequence:pair.sequence,reason:'复制配对者本段完整序列'});
    }
    let sequence='ABAB',reason='固定预算均分';
    if(policy==='random'){
      let x=(seed+phase*7919)>>>0;
      sequence=Array.from({length:4},()=>{x=(Math.imul(1664525,x)+1013904223)>>>0;return x>>>31?'A':'B'}).join('');
      reason='固定种子随机抽取';
    }
    if(policy==='static'||policy==='dynamic'){
      const current=policy==='dynamic'&&phase===1?recent:base;
      const flip=phase===1&&policy==='dynamic'&&base.focus&&current.focus&&base.focus!==current.focus;
      if(flip) reason='方向反转，暂停定向';
      else if(!current.focus) reason=current.reason+'，均分';
      else {
        sequence=current.focus==='A'?'AABA':'BBAB';
        reason=(policy==='static'?'基线':'当前')+'证据偏向 '+current.focus;
      }
    }
    const plan=Object.freeze({policy,phase,seed,sequence,reason});
    valid.add(plan);
    return plan;
  }
  const valid=new WeakSet(),used=new WeakSet();
  function schedule(plan) {
    const seen={A:0,B:0};
    return [...plan.sequence].map((key,i)=>({key,card:cards[key][(seen[key]++ + plan.phase)%3],
      task:4*plan.phase+i,seconds:60,attempts:1}));
  }
  return {assess,profile,block,schedule,labels,policies};
})();
if(typeof module!=='undefined') module.exports=M1;
