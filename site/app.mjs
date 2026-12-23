import {parse,rank} from './matcher.mjs'
import {generate} from './scripts.mjs'
const $=id=>document.getElementById(id)
const element=(tag,text)=>Object.assign(document.createElement(tag),{textContent:text})
const options=$('sets')
let ref, scripts, lang='bash', line=''
document.documentElement.dataset.theme='dark'
const media=matchMedia('(prefers-color-scheme: light)')
function theme(){document.documentElement.dataset.theme=media.matches?'light':'dark'}
theme()
media.addEventListener('change',theme)
function clear(){
 $('error').textContent=''
 $('results').hidden=$('line').hidden=true
}
function show(index){
 $("pending").hidden=index>=0
 options.selectedIndex=index+1
 $('run').hidden=index<0
 if(index<0)return
 scripts=generate(ref,index)
 $('script').textContent=scripts[lang]
 $('manual').textContent=scripts.prompts.map(s=>JSON.stringify(s)).join('\n')
}
function choose(i){
 clear()
 show(i)
 $('run').scrollIntoView({block:'nearest'})
}
function copy(id,get){
 const button=$(id)
 button.onclick=async()=>{
  const label=button.textContent
  try{
   await navigator.clipboard.writeText(get())
   button.textContent='Copied'
   setTimeout(()=>button.textContent=label,1400)
  }catch{$('error').textContent='Clipboard unavailable. Select the text and copy manually.'}
 }
}
copy('copy',()=>scripts[lang])
copy('line',()=>line)
for(const name of ['python','bash'])$(name).onclick=()=>{
 $(lang).setAttribute('aria-pressed','false')
 lang=name
 $(lang).setAttribute('aria-pressed','true')
 $('script').textContent=scripts[lang]
}
$('input').oninput=clear
$('match').onclick=()=>{
 clear()
 try{
  const {index,counts}=parse($('input').value,ref,options.value)
  show(index)
  const {verdict,rows,measured}=rank(ref,index,counts)
  line='IDENTIFY v1 set='+options.value+' '+counts.map((n,i)=>(i?'p'+String(i).padStart(2,'0'):'base')+'='+n).join(' ')
  const panel=$('results')
  const title=element('h2',verdict+(rows[0].score>=9?' · '+rows.filter(g=>g.score===rows[0].score&&g.error===rows[0].error).map(g=>g.name).join(' or '):''))
  title.className=verdict==='Strong match'?'good':verdict==='Likely'?'warn':'bad'
  panel.replaceChildren(title,element('p',rows[0].score<9?'The tokenizer may be missing or the endpoint may change its prompts.':'Models in one group share these counts. Compare context limits, knowledge cutoff, speed and style for more clues.'))
  for(const [i,g] of rows.slice(0,5).entries()){
   const d=element('details','')
   const summary=element('summary',(i+1)+'. '+g.name+' ')
   summary.append(element('span',g.score+'/12 exact · error '+g.error))
   const table=element('table','')
   const header=table.insertRow()
   for(const label of ['Probe','Expected Δ','Measured Δ'])header.append(element('th',label))
   measured.forEach((n,j)=>{
    const tr=table.insertRow()
    for(const v of [j+1,g.expected[j],n])tr.insertCell().textContent=v
    tr.lastChild.className=n===g.expected[j]?'good':'warn'
   })
   d.append(summary,element('p',g.models.map(m=>m.repo).join(' · ')),table)
   panel.append(d)
  }
  panel.hidden=$('line').hidden=false
  panel.focus()
  panel.scrollIntoView({block:'nearest'})
 }catch(e){$('error').textContent=e.message}
}
try{
 const response=await fetch('./reference.json')
 if(!response.ok)throw Error()
 ref=await response.json()
 $('stats').textContent=ref.groups.length+' groups · '+ref.groups.flatMap(g=>g.models).length+' models'
 ref.groups.forEach(g=>{
  $('families').append(element('strong',g.name),element('p',g.models.map(m=>m.repo+' ('+m.vocab.toLocaleString()+')').join(' · ')))
 })
 ref.sets.forEach((_,i)=>options.add(new Option(ref.version+'-'+i,ref.version+'-'+i)))
 options.onchange=()=>choose(options.selectedIndex-1)
 $('generate').onclick=()=>{
  let i
  do{i=Math.floor(Math.random()*ref.sets.length)}while(i===options.selectedIndex-1)
  choose(i)
 }
 $('match').disabled=$('generate').disabled=false
}catch{$('error').textContent='Reference data unavailable. Reload to try again.'}
