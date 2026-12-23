export function generate(ref,index){
 const id=ref.version+'-'+index
 const prompts=['',...ref.sets[index].map(i=>ref.probes[i])].map(s=>ref.prefix+s+ref.suffix)
 const python=`import json, os, time, urllib.request, urllib.error, getpass
BASE_URL = os.getenv("BASE_URL", "https://example.com/v1")
API_KEY = os.getenv("API_KEY") or getpass.getpass("API key: ")
MODEL = os.getenv("MODEL", "model-id")

out = ["IDENTIFY v1 set=${id}"]
for i, prompt in enumerate(${JSON.stringify(prompts)}):
    if i: time.sleep(3.5)
    data = dict(model=MODEL, messages=[dict(role="user",content=prompt)],
                max_tokens=1, temperature=0, stream=False)
    req = urllib.request.Request(BASE_URL.rstrip("/")+"/chat/completions",
        json.dumps(data).encode(), {"Content-Type":"application/json","Authorization":"Bearer "+API_KEY})
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=120) as response:
                n = (json.load(response).get("usage") or {}).get("prompt_tokens")
            if type(n) is not int: raise SystemExit("Missing usage.prompt_tokens")
            break
        except urllib.error.HTTPError as e:
            if e.code != 429 or attempt: raise SystemExit("HTTP "+str(e.code))
            time.sleep(5)
    out.append(("p%02d" % i if i else "base")+"="+str(n))
print(" ".join(out))`
 const inputs=prompts.map(s=>JSON.stringify(s)).join('\n')
 const bash=`#!/bin/bash
set -eu
BASE_URL=\${BASE_URL:-https://example.com/v1}
API_KEY=\${API_KEY:-}
MODEL=\${MODEL:-model-id}
if [ -z "$API_KEY" ]; then read -rs -p "API key: " API_KEY; echo >&2; fi
out='IDENTIFY v1 set=${id}'
i=0
while IFS= read -r prompt; do
  if [ "$i" -gt 0 ]; then sleep 3.5; fi
  if command -v python3 >/dev/null; then
    body=$(python3 -c 'import json,sys; print(json.dumps(dict(model=sys.argv[1],messages=[dict(role="user",content=json.loads(sys.argv[2]))],max_tokens=1,temperature=0,stream=False)))' "$MODEL" "$prompt")
  else
    body=$(jq -cn --arg m "$MODEL" --argjson p "$prompt" '{model:$m,messages:[{role:"user",content:$p}],max_tokens:1,temperature:0,stream:false}')
  fi
  for attempt in 1 2; do
    reply=$(printf 'Authorization: Bearer %s\\n' "$API_KEY" | curl -sS --max-time 120 -H @- -H 'Content-Type: application/json' -d "$body" -w '\\n%{http_code}' "\${BASE_URL%/}/chat/completions")
    status=\${reply##*$'\\n'}
    if [ "$status" = 429 ] && [ "$attempt" = 1 ]; then sleep 5; continue; fi
    [ "$status" = 200 ] || { echo "HTTP $status" >&2; exit 1; }
    break
  done
  json=\${reply%$'\\n'*}
  if command -v python3 >/dev/null; then
    n=$(printf %s "$json" | python3 -c 'import json,sys; print((json.load(sys.stdin).get("usage") or {}).get("prompt_tokens"))')
  else
    n=$(printf %s "$json" | jq -r .usage.prompt_tokens)
  fi
  case "$n" in ''|*[!0-9]*) echo "Missing usage.prompt_tokens" >&2; exit 1;; esac
  label=$(printf 'p%02d' "$i")
  if [ "$i" = 0 ]; then label=base; fi
  out="$out $label=$n"
  i=$((i+1))
done <<'END_PROMPTS'
${inputs}
END_PROMPTS
printf '%s\\n' "$out"`
 return {bash,python,prompts}
}
