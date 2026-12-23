from probes import *
import ast,base64,hashlib,itertools,json,subprocess,sys
from pathlib import Path
from tokenizers import Tokenizer
from download import fetch
if not Path('data/sources.json').exists(): subprocess.run([sys.executable,'build/download.py'],check=True)
sources=json.loads(Path('data/sources.json').read_text())
def load(row):
    d=Path('build/cache',row['repo'])
    for f,h in row['files'].items():
        (d/f).parent.mkdir(parents=True,exist_ok=True)
        raw=fetch('https://huggingface.co/'+row['repo']+'/resolve/'+row['revision']+'/'+f,d/f)
        assert hashlib.sha256(raw).hexdigest()==h
    path=next((d/f for f in row['files'] if f.endswith('tokenizer.json')),None)
    if path:
        obj=json.loads(path.read_bytes())
        digest=json.dumps([obj.get(k) for k in ('normalizer','pre_tokenizer','model','added_tokens')],sort_keys=True).encode()
        row['structure']=hashlib.sha256(digest).hexdigest()
        t=Tokenizer.from_file(str(path))
        t.no_padding()
        t.no_truncation()
        return t.get_vocab_size(),lambda s:len(t.encode(s,add_special_tokens=False).ids)
    # Chat rendering assets do not change the tokenizer's structural identity.
    encoder_files = {k: v for k, v in row['files'].items() if not k.endswith('.jinja')}
    row['structure']=hashlib.sha256(json.dumps(encoder_files,sort_keys=True).encode()).hexdigest()
    if row['repo'].startswith('internlm'):
        import sentencepiece
        t=sentencepiece.SentencePieceProcessor(model_file=str(d/'tokenizer.model'))
        return len(t),lambda s:len(t.encode(s))
    import tiktoken
    tree=ast.parse(next(d.glob('*.py')).read_text())
    node=next(n.value for n in ast.walk(tree) if isinstance(n,ast.Assign) and getattr(n.targets[0],'id','')=='pat_str')
    pattern='|'.join(ast.literal_eval(node.args[0])) if isinstance(node,ast.Call) else ast.literal_eval(node)
    ranks={base64.b64decode(k):int(v) for k,v in (line.split() for line in next(d.glob('*.model')).read_bytes().splitlines())}
    t=tiktoken.Encoding(name='local',pat_str=pattern,mergeable_ranks=ranks,special_tokens={})
    return len(ranks),lambda s:len(t.encode_ordinary(s))
groups=[]
for row in sources:
    print(row['repo'],flush=True)
    size,count=load(row)
    base=count(prefix+suffix)
    values=[count(prefix+s+suffix)-base for s in pool]
    member=dict(repo=row['repo'],vocab=size)
    for g in groups:
        if g['values']==values:
            g['models'].append(member)
            break
    else: groups.append(dict(name=row['repo'].split('/')[-1],models=[member],values=values))
Path('build/cache/groups.json').write_text(json.dumps(groups))
Path('data/sources.json').write_text(json.dumps(sources,indent=2))
import select_sets
