from probes import pool,prefix,suffix,rng
from pathlib import Path
import itertools,json,hashlib
names=['Qwen4','Meta Muse Glimmer / Spark · Llama 4','Qwen 2.5 / 3','Qwen 3.5 / 3.6','Llama 2 / Phi 3','Llama 3 / Nemotron 70B','Llama 4','Mistral 7B / Large / Mixtral','Mistral NeMo / Nemotron 3','Mistral Small 3.1','Mixtral','Gemma 2','Gemma 3','Gemma 4','Phi 4 / OLMo 2','DeepSeek V2','DeepSeek V3 / R1 / V4','GLM 4 / 4.5','Yi 1.5','Granite 3.3','Falcon','InternLM 2.5','Nemotron 3','Kimi K2','MiniMax M2','OpenAI gpt-oss','SmolLM2','StarCoder2','Pythia','Command R / A']
raw=json.loads(Path('build/cache/groups.json').read_text())
assert len(raw)==len(names)
groups=[]
for g,name in zip(raw,names):
    g['name']=name
    g['values']=g['values'][:-5] # exclude all reserved markers
    for a in groups:
        if a['values']==g['values']:
            a['models']+=g['models']
            break
    else: groups.append(g)
pairs=list(itertools.combinations(range(len(groups)),2))
cols=list(zip(*(g['values'] for g in groups)))
diff={i:{k for k,(a,b) in enumerate(pairs) if col[a]!=col[b]} for i,col in enumerate(cols)}
freq=[sum(k in d for d in diff.values()) for k in range(len(pairs))]
for k,n in enumerate(freq):
    if n<5:print([groups[i]['name'] for i in pairs[k]],n)
assert min(freq)>=3
order=sorted(diff,key=lambda i:sum(1/freq[k]**3 for k in diff[i]),reverse=True)
keep=[]
for i in order:
    if diff[i] and all(cols[i]!=cols[j] for j in keep):keep.append(i)
    if len(keep)==120:break
sets=[]
for _ in range(500):
    needed=[3]*len(pairs)
    chosen=[]
    for step in range(12):
        def score(i):
            return sum((1+10000000/freq[k]**3) for k in diff[i] if needed[k]>0)*rng.uniform(.78,1.22)+rng.random()
        i=max((i for i in keep if i not in chosen),key=score)
        chosen.append(i)
        for k in diff[i]:needed[k]-=1
    if max(needed)<=0 and sorted(chosen) not in sets:sets.append(sorted(chosen))
    if len(sets)==50:break
print(len(sets),max(needed));assert len(sets)==50
for g in groups:g['values']=[g['values'][i] for i in keep]
ref=dict(prefix=prefix,suffix=suffix,groups=groups,probes=[pool[i] for i in keep],sets=[[keep.index(i) for i in s] for s in sets])
ref['version']=hashlib.sha256(json.dumps(ref).encode()).hexdigest()[:10]
Path('data/reference.json').write_text(json.dumps(ref,ensure_ascii=False,separators=(',',':')))
print(ref['version'],len(groups),'groups',sum(len(g['models']) for g in groups),'models',len(keep),'probes',len(sets),'sets')
