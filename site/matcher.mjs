export function parse(input,ref,current){
  const text=input.trim()
  let id=current, counts
  if(text.startsWith('IDENTIFY')){
    const parts=text.split(/\s+/)
    if(parts.length!==16||parts[1]!=='v1'||!parts[2].startsWith('set=')) throw Error('Paste the complete IDENTIFY v1 line.')
    id=parts[2].slice(4)
    counts=parts.slice(3).map((s,i)=>{
      const label=i?'p'+String(i).padStart(2,'0'):'base'
      if(!s.startsWith(label+'=')||!/^\d+$/.test(s.slice(label.length+1))) throw Error('Check the count for '+label+'.')
      return Number(s.split('=')[1])
    })
  }else{
    try{
      let rows
      try{rows=JSON.parse(text)}catch{rows=JSON.parse('['+text.replace(/}\s*{/g,'},{')+']')}
      counts=rows.map(r=>r.usage?.prompt_tokens)
    }catch{throw Error('Paste an IDENTIFY line or 13 JSON responses in request order.')}
  }
  if(counts.length!==13||!counts.every(n=>Number.isSafeInteger(n)&&n>=0)) throw Error('Each of the 13 responses needs usage.prompt_tokens.')
  const index=ref.sets.findIndex((_,i)=>id===ref.version+'-'+i)
  if(index<0) throw Error('Unknown set. For JSON, generate the matching set first or select its ID.')
  return {index,counts}
}
export function rank(ref,index,counts){
  const measured=counts.slice(1).map(n=>n-counts[0])
  const rows=ref.groups.map(g=>{
    const expected=ref.sets[index].map(i=>g.values[i])
    const errors=expected.map((n,i)=>Math.abs(n-measured[i]))
    return {...g,expected,score:errors.filter(x=>!x).length,error:errors.reduce((a,b)=>a+b,0)}
  }).sort((a,b)=>b.score-a.score||a.error-b.error)
  const top=rows[0].score
  return {measured,rows,verdict:top>=11&&top-rows[1].score>=3?'Strong match':top>=9?'Likely':'No good match'}
}
