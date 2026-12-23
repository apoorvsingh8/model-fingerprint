import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import {execFileSync} from 'node:child_process'
import {rank,parse} from '../site/matcher.mjs'
import {generate} from '../site/scripts.mjs'
const ref=JSON.parse(fs.readFileSync('data/reference.json'))
test('50 distinct sets, all groups recover with a 3+ lead',()=>{
 assert.equal(new Set(ref.sets.map(JSON.stringify)).size,50)
 for(const [i,set] of ref.sets.entries()){
  assert.equal(new Set(set).size,12)
  for(const g of ref.groups){
   const result=rank(ref,i,[100,...set.map(j=>100+g.values[j])])
   assert.equal(result.rows[0].name,g.name)
   assert.equal(result.verdict,'Strong match')
   assert.equal(result.rows[0].score,12)
  }
 }
})
test('thresholds and absolute error tie break',()=>{
 const run=(a,b)=>rank({sets:[ref.sets[0]],groups:[a,b].map(n=>({values:ref.probes.map((_,i)=>ref.sets[0].indexOf(i)<Math.floor(n)?0:Math.round(10*(n%1))+1)}))},0,Array(13).fill(0))
 assert.equal(run(11,8).verdict,'Strong match')
 assert.equal(run(11,9).verdict,'Likely')
 assert.equal(run(9,9).verdict,'Likely')
 assert.equal(run(8,0).verdict,'No good match')
 assert.equal(run(9.5,9).rows[0].error,3)
})
test('line after reload, JSON arrays and consecutive responses, invalid counts',()=>{
 const id=ref.version+'-0'
 const line='IDENTIFY v1 set='+id+' base=3'+ref.sets[0].map((_,i)=>' p'+String(i+1).padStart(2,'0')+'=3').join('')
 const rows=Array(13).fill({usage:{prompt_tokens:3}})
 for(const input of [JSON.stringify(rows),rows.map(r=>JSON.stringify(r)).join('\n')])assert.deepEqual(parse(input,ref,id),parse(line,ref))
 for(const bad of ['','[]',line+' p13=0',line.replace('base=3','base=-1'),line.replace(id,'old-1')])assert.throws(()=>parse(bad,ref))
})
test('Bash and Python scripts parse',()=>{
 const {bash,python}=generate(ref,0)
 execFileSync('/bin/bash',['-n'],{input:bash})
 execFileSync('python3',['-c','import ast,sys;ast.parse(sys.stdin.read())'],{input:python})
})
