import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import {parse,rank} from '../site/matcher.mjs'
const html=fs.readFileSync('site/docs/index.html','utf8')
const ref=JSON.parse(fs.readFileSync('data/reference.json'))
test('guide anchors and directory match this release',()=>{
 for(const [,anchor] of html.matchAll(/href="#([^"]+)"/g))assert.ok(html.includes('id="'+anchor+'"'))
 const sources=JSON.parse(fs.readFileSync('data/sources.json'))
 assert.deepEqual(sources.map(s=>s.repo).sort(),ref.groups.flatMap(g=>g.models.map(m=>m.repo)).sort())
 assert.equal(ref.groups.length,27)
 assert.equal(sources.length,42)
})
test('guide examples stay reproducible',()=>{
 const {index,counts}=parse(html.match(/id="sample"><code>([^<]+)/)[1],ref)
 const result=rank(ref,index,counts)
 assert.deepEqual(result.rows.slice(0,2).map(r=>[r.name,r.score,r.error]),[['Qwen4',12,0],['Qwen 3.5 / 3.6',9,8]])
 assert.deepEqual(rank(ref,index,counts.map(n=>n+30)),result)
 assert.equal(rank(ref,index,counts.map((n,i)=>i===0?n+1:n)).verdict,'No good match')
 counts[6]=102
 const changed=rank(ref,index,counts)
 assert.equal(changed.verdict,'Likely')
 assert.deepEqual(changed.rows.slice(0,2).map(r=>r.score),[11,10])
})
