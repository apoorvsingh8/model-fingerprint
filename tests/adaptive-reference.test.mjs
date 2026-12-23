import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {plan} from '../site/adaptive.mjs'

const ref=JSON.parse(readFileSync(new URL('../data/reference.json',import.meta.url)))
const {groups,sets}=ref,base=500000000

function check(i,g,alter=-1){
  const set=sets[i],obs=[],seen=new Set()
  for(;;){
    const p=plan(ref,i,base,obs)
    assert.equal(p.requests,obs.length+1)
    assert.ok(p.requests<=13)
    const left=12-obs.length
    const rows=groups.map(({name,values})=>{
      let exact=0,error=0
      for(const {slot,count} of obs){
        const d=Math.abs(count-base-values[set[slot]])
        exact+=+(d===0)
        error+=d
      }
      return {name,exact,error,upper:exact+left}
    }).sort((a,b)=>b.exact-a.exact||a.error-b.error)
    assert.deepEqual(p.rows,rows)
    const [a,b]=rows
    if(!left||a.upper<9||(a.exact>=9&&a.exact>b.upper)){
      assert.equal(p.status,'matched')
      assert.equal(p.group,g.name)
      assert.equal(p.slot,null)
      return left
    }
    assert.equal(p.status,'next')
    assert.equal(p.group,null)
    const candidates=groups.filter(g=>rows.some(r=>
      r.name===g.name&&r.upper>=Math.max(9,a.exact)))
    let best=-1,slot
    for(let s=0;s<12;s++){
      if(seen.has(s))continue
      const bins=new Map()
      for(const {values} of candidates){
        const v=values[set[s]]
        bins.set(v,(bins.get(v)||0)+1)
      }
      let h=0
      for(const n of [...bins.values()].sort((a,b)=>a-b)){
        const q=n/candidates.length
        h-=q*Math.log2(q)
      }
      if(h>best+1e-12){best=h;slot=s}
    }
    assert.equal(p.slot,slot)
    assert.ok(!seen.has(slot))
    seen.add(slot)
    obs.push({slot,count:base+g.values[set[slot]]+Number(slot===alter)})
  }
}

test('all reference vectors and single-count errors',()=>{
  assert.equal(sets.length,50)
  assert.equal(groups.length,27)
  let saved=0
  for(const [i,set] of sets.entries()){
    assert.equal(set.length,12)
    for(const [j,g] of groups.entries()){
      saved+=check(i,g)
      check(i,g,(i+j)%12)
    }
  }
  assert.ok(saved>0)
  console.log('Perfect reference runs',sets.length*groups.length,'calls saved',saved)
})

test('biased counts force abstention at four misses and at completion',()=>{
  for(const [i,set] of sets.entries()){
    const obs=set.map((k,slot)=>({
      slot,count:base+Math.max(...groups.map(g=>g.values[k]))+1
    })).reverse()
    for(const n of [3,4,12]){
      const p=plan(ref,i,base,obs.slice(0,n))
      assert.equal(p.status,n===3?'next':'unknown')
      assert.equal(p.group,null)
      if(n>=4)assert.equal(p.slot,null)
      assert.equal(p.requests,n+1)
    }
  }
})

test('invalid observations and bounds',()=>{
  const o={slot:0,count:base}
  for(const obs of [Array(1),[o,o],[null],[{...o,slot:12}],
    [{...o,count:-1}],[{...o,count:1.5}],[{...o,count:1000000001}]])
    assert.throws(()=>plan(ref,0,base,obs))
  assert.throws(()=>plan(ref,50,base,[]))
  assert.throws(()=>plan(ref,0,-1,[]))
})

test('seeded mixed, noisy and unseen observations agree with exhaustive ranking',()=>{
  let seed=719
  const rand=n=>((seed=(Math.imul(seed,1664525)+1013904223)>>>0)%n)
  for(let trial=0;trial<1000;trial++){
    const index=rand(sets.length), set=sets[index], g=groups[rand(groups.length)]
    const changes=rand(13)
    const counts=set.map(k=>base+g.values[k])
    for(let i=0;i<changes;i++){
      const pos=rand(12)
      counts[pos]=i%2?base+groups[rand(groups.length)].values[set[pos]]:base+rand(50)-12
    }
    const [top]=groups.map(({name,values})=>{
      const d=set.map((k,i)=>Math.abs(counts[i]-base-values[k]))
      return {name,exact:d.filter(x=>x===0).length,error:d.reduce((a,b)=>a+b,0)}
    }).sort((a,b)=>b.exact-a.exact||a.error-b.error)
    const obs=[]
    let p
    while((p=plan(ref,index,base,obs)).status==='next'){
      assert.ok(obs.length<12)
      obs.push({slot:p.slot,count:counts[p.slot]})
    }
    assert.equal(p.group,top.exact>=9?top.name:null)
    assert.equal(p.status,top.exact>=9?'matched':'unknown')
  }
})
