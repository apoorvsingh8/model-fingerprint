import requests,json
client=requests.Session()
client.headers.update({'Accept':'application/json, text/event-stream'})
def call(method,params):
    r=client.post('https://huggingface.co/mcp',json=dict(jsonrpc='2.0',method=method,id=1,params=params),timeout=30)
    if 'mcp-session-id' in r.headers:client.headers['mcp-session-id']=r.headers['mcp-session-id']
    if not r.ok:raise ValueError(r.status_code,r.text[:120])
    return json.loads(r.text.split('data: ')[-1])['result']
call('initialize',dict(protocolVersion='2025-06-18',capabilities={},clientInfo=dict(name='tokenizer-reference',version='1')))
tools=call('tools/list',{})['tools']
print([t['name'] for t in tools])
ids=[r['repo'] for r in json.load(open('data/sources.json'))]
for i in range(0,len(ids),10):
    r=call('tools/call',dict(name='hub_repo_details',arguments=dict(repo_ids=ids[i:i+10],repo_type='model')))
    assert not r.get('isError')
    json.dump(r,open('build/cache/hub%d.json'%i,'w'))
    print(i,r['content'][0]['text'][:80],flush=True)
