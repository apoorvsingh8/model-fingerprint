import {parse,rank} from '../matcher.js'
const $=id=>document.getElementById(id)
const light=matchMedia('(prefers-color-scheme: light)')
const narrow=matchMedia('(max-width: 850px)')
function adapt(){
 document.documentElement.dataset.theme=light.matches?'light':'dark'
 $('toc').open=!narrow.matches
}
adapt()
for(const query of [light,narrow])query.addEventListener('change',adapt)
const links=[...document.querySelectorAll('aside a')]
function highlight(){
 const active=links.filter(a=>$(a.hash.slice(1)).getBoundingClientRect().top<=105).pop()||links[0]
 for(const a of links)if(a===active)a.setAttribute('aria-current','location')
 else a.removeAttribute('aria-current')
}
addEventListener('scroll',highlight,{passive:true})
highlight()
$('toc').addEventListener('click',event=>{
 if(narrow.matches && event.target.closest('a'))$('toc').open=false
})
$('copy').onclick=async()=>{
 try{
  await navigator.clipboard.writeText($('sample').textContent)
  $('notice').textContent='Copied'
 }catch{$('notice').textContent='Select the line and copy manually.'}
}
function el(tag,text){
 const node=document.createElement(tag)
 node.textContent=text
 return node
}
function directory(ref){
 const q=$('filter').value.toLowerCase().trim()
 const groups=ref.groups.filter(g=>[g.name,...g.models.map(m=>m.repo)].some(s=>s.toLowerCase().includes(q)))
 $('total').textContent=groups.length+' groups · '+groups.flatMap(g=>g.models).length+' models in matching groups · '+ref.version
 $('directory').replaceChildren()
 for(const g of groups){
  const d=el('details','')
  d.open=!!q
  const summary=el('summary',g.name+' ')
  summary.append(el('span',g.models.length+' model'+(g.models.length===1?'':'s')))
  d.append(summary)
  for(const m of g.models)d.append(el('p',m.repo+' · '+m.vocab.toLocaleString('en-US')+' tokens'))
  $('directory').append(d)
 }
 if(!groups.length)$('directory').append(el('p','No entries found. Try a shorter name or clear the search.'))
}
function demo(ref){
 const {index,counts}=parse($('sample').textContent,ref)
 const mode=$('scenario').selectedIndex
 const [a,b]=['Qwen4','Qwen 3.5 / 3.6'].map(name=>ref.groups.find(g=>g.name===name))
 const probes=ref.sets[index]
 if(mode===1)counts[6]=counts[0]+b.values[probes[5]]
 if(mode===2)counts[0]++
 if(mode===3)counts.forEach((n,i)=>counts[i]=n+30)
 const {rows,measured,verdict}=rank(ref,index,counts)
 $('verdict').textContent=verdict+' · '+rows[0].score+'/12 exact'
 $('explain').textContent=[
  'Qwen4 leads 12 to 9. Probes 6, 11 and 12 account for the entire gap.',
  'Qwen4 still leads, 11 to 10. One changed count costs it a point and gives the other group a point. The lead falls below three.',
  'One incorrect baseline shifts all twelve differences. Even the highest-ranked group is a poor fit.',
  'The baseline and all probe counts rise together. The differences and the three-point lead stay the same.'
 ][mode]
 $('deltas').replaceChildren()
 probes.forEach((j,i)=>{
  const row=el('tr','')
  if(a.values[j]!==b.values[j])row.className='distinct'
  const label=el('td',String(i+1)+'. ')
  label.append(el('bdi',ref.probes[j]))
  row.append(label,el('td',measured[i]),el('td',a.values[j]),el('td',b.values[j]))
  $('deltas').append(row)
 })
}

const referenceArticles='article#example, article#coverage'
let reference
let loading=false
let observer

function inViewport(node){
 const box=node.getBoundingClientRect()
 return box.bottom>0 && box.top<innerHeight && box.right>0 && box.left<innerWidth
}

async function loadReference(){
 if(reference || loading)return
 loading=true
 try{
  const response=await fetch('../reference.json',{mode:'same-origin',credentials:'omit',redirect:'error'})
  if(!response.ok)throw new Error('Reference unavailable')
  const ref=await response.json()
  // The directory can grow by several screens while a keyboard user tabs past it.
  const focused=document.activeElement
  const keepVisible=focused?.matches(':focus-visible') && inViewport(focused)
  directory(ref)
  demo(ref)
  if(keepVisible && document.activeElement===focused && !inViewport(focused)){
   focused.scrollIntoView({block:'nearest',inline:'nearest'})
  }
  reference=ref
  observer?.disconnect()
 }catch{
  $('verdict').textContent='Sample unavailable. Reload the guide and check the reference version.'
  $('total').textContent='Directory unavailable. Type in the filter to retry.'
 }finally{
  loading=false
 }
}

$('filter').oninput=()=>{
 if(reference)directory(reference)
}
$('scenario').onchange=()=>{
 if(reference)demo(reference)
}
for(const article of document.querySelectorAll(referenceArticles)){
 for(const event of ['focusin','input','change']){
  article.addEventListener(event,loadReference)
 }
}
if(typeof IntersectionObserver==='function'){
 observer=new IntersectionObserver(entries=>{
  if(entries.some(entry=>entry.isIntersecting))loadReference()
 })
 for(const article of document.querySelectorAll(referenceArticles))observer.observe(article)
}

function checkHash(){
 let id
 try{
  id=decodeURIComponent(location.hash.slice(1))
 }catch{return}
 if(id && $(id)?.closest(referenceArticles))loadReference()
}
addEventListener('hashchange',checkHash)
checkHash()
if(document.activeElement?.closest(referenceArticles))loadReference()
