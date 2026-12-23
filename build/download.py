import json, hashlib, subprocess, concurrent.futures
from pathlib import Path
def fetch(url,path):
    if not path.exists():
        subprocess.run(['curl','-fsSL','--retry','2','--max-time','80',url,'-o',str(path)+'.tmp'],check=True)
        Path(str(path)+'.tmp').replace(path)
    return path.read_bytes()
def download(repo):
    d=Path('build/cache',repo)
    d.mkdir(parents=True,exist_ok=True)
    try:
        m=json.loads(fetch('https://huggingface.co/api/models/'+repo,d/'meta'))
        sha=m['sha']
        files={}
        for f in ['tokenizer.json','tokenizer_config.json','tokenizer.model','tiktoken.model','tokenizer-compat/tokenizer.json','tokenization_kimi.py','tokenization_chatglm.py','chat_template.jinja','tokenizer-compat/chat_template.jinja']:
            if f=='tokenizer.model' and 'tokenizer.json' in files: continue
            if any(s['rfilename']==f for s in m['siblings']):
                (d/f).parent.mkdir(exist_ok=True)
                raw=fetch('https://huggingface.co/'+repo+'/resolve/'+sha+'/'+f,d/f)
                files[f]=hashlib.sha256(raw).hexdigest()
        print(repo,list(files),flush=True)
        if files:return dict(repo=repo,revision=sha,files=files)
    except Exception as e: print(repo,str(e)[:110],flush=True)
if __name__=='__main__':
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        rows=list(filter(None,pool.map(download,Path('build/models.txt').read_text().split())))
    Path('data/sources.json').write_text(json.dumps(rows,indent=2))
