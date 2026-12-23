import test from 'node:test'
import assert from 'node:assert/strict'
import {plan} from '../site/adaptive.mjs'

const slots=Array.from({length:12},(_,i)=>i)
const ref=(...patterns)=>({
  groups:patterns.map((s,i)=>({name:'ABCDEF'[i],values:[...s.padEnd(12,'0')].map(Number)})),
  sets:[slots.slice()]
})
const obs=n=>slots.slice(0,n).map(slot=>({slot,count:10}))
const run=(r,n)=>plan(r,0,10,obs(n))
function check(p,status,requests,slot=null,group=null){
  assert.deepEqual({...p,rows:undefined},{status,requests,slot,group,rows:undefined})
}

test('invalid inputs',()=>{
  const r=ref('','1')
  for(const args of [[],[r],[r,0],[r,0,10],[null,0,10,[]],
    ...[-1,1,.5,'0'].map(i=>[r,i,10,[]]),
    ...[-1,1e9+1,.5,NaN].map(b=>[r,0,b,[]]),
    ...[null,{},Array(1),[null],obs(1).concat(obs(1)),
      ...[-1,12,.5,'1'].map(slot=>[{slot,count:10}]),
      ...[-1,1e9+1,.5,'10'].map(count=>[{slot:0,count}])
    ].map(o=>[r,0,10,o])]) assert.throws(()=>plan(...args))
  for(const change of [
    r=>r.groups.pop(),r=>delete r.groups[0],r=>r.groups[0].name='',
    r=>r.groups[1].name='A',r=>r.groups[0].values={},
    r=>delete r.groups[1].values[3],r=>r.groups[0].values.pop(),
    r=>delete r.sets[0],r=>delete r.sets[0][5],r=>r.sets[0].pop(),
    r=>r.sets[0][1]=0,r=>r.sets[0][0]=12,
    ...[-1e9-1,1e9+1,.1,'0'].map(v=>r=>r.groups[0].values[0]=v)
  ]){
    const x=structuredClone(r)
    change(x)
    assert.throws(()=>run(x,0))
  }
})

test('entropy winner and lowest tied slot',()=>{
  const r=ref('000','001','102','103')
  check(run(r,0),'next',1,2)
  check(run(ref('000','011','021','022'),1),'next',2,1)
})

test('threshold and conservative stopping',()=>{
  const r=ref('','1111')
  check(run(r,8),'next',9,8)
  check(run(r,9),'matched',10,null,'A')
  check(run(ref('1111','2222'),4),'unknown',5)
  check(run(ref('','110000000001'),10),'next',11,11)
  check(run(ref('','110000000001'),11),'matched',12,null,'A')
})

test('full ranking, arbitrary order and immutable inputs',()=>{
  const r=ref('22','11','02'+'0'.repeat(9)+'0','11')
  const o=obs(12).reverse()
  const before=structuredClone([r,o])
  const p=plan(r,0,10,o)
  assert.deepEqual([r,o],before)
  check(p,'matched',13,null,'C')
  assert.deepEqual(p.rows,[
    {name:'C',exact:11,error:2,upper:11},
    {name:'B',exact:10,error:2,upper:10},
    {name:'D',exact:10,error:2,upper:10},
    {name:'A',exact:10,error:4,upper:10}
  ])
  check(run(ref('22','11','11'),12),'matched',13,null,'B')
})
