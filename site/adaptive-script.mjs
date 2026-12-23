import {plan} from './adaptive.mjs'

export function generateAdaptive(ref, index) {
  plan(ref, index, 0, []);
  if (!Number.isSafeInteger(index) || index < 0 || index >= ref.sets.length) {
    throw new RangeError("Invalid set index");
  }
  const slots = ref.sets[index];
  if (!Array.isArray(slots) || slots.length !== 12 || new Set(slots).size !== 12 ||
      !slots.every(i => Number.isSafeInteger(i) && i >= 0 && i < ref.probes.length &&
        typeof ref.probes[i] === "string")) {
    throw new TypeError("Invalid probe set");
  }
  const version = String(ref.version);
  if (!/^[A-Za-z0-9._-]+$/.test(version) ||
      typeof ref.prefix !== "string" || typeof ref.suffix !== "string") {
    throw new TypeError("Invalid reference");
  }
  const prompts = ["", ...slots.map(i => ref.probes[i])]
    .map(literal => ref.prefix + literal + ref.suffix);
  const groups = ref.groups.map(({ values }) => {
    const row = slots.map(i => values[i]);
    if (!row.every(Number.isSafeInteger)) throw new TypeError("Invalid delta");
    return row;
  });
  const bytes = new TextEncoder().encode(JSON.stringify([`${version}-${index}`, prompts, groups]));
  const data = btoa(Array.from(bytes, n => String.fromCharCode(n)).join(''));

  return `import base64
import getpass
import http.client
import ipaddress
import json
import os
import sys
import time
import warnings
from urllib.parse import urlsplit

SET_ID, PROMPTS, GROUPS = json.loads(base64.b64decode("${data}"))
LIMIT = 1024 * 1024


def endpoint():
    raw = os.environ["BASE_URL"]
    if (not raw.isascii() or any(ord(ch) <= 32 or ord(ch) == 127 for ch in raw)
            or any(ch in raw for ch in "?#\\\\") or not raw.endswith("/v1")):
        raise ValueError()
    url = urlsplit(raw)
    host = url.hostname
    if not host or "@" in url.netloc or "%" in url.netloc or not url.path.endswith("/v1"):
        raise ValueError()
    port = url.port
    if port == 0:
        raise ValueError()
    authority = url.netloc
    if authority.startswith("["):
        closing = authority.index("]")
        ipaddress.IPv6Address(authority[1:closing])
        tail = authority[closing + 1:]
        if tail and not (tail.startswith(":") and tail[1:].isdigit()):
            raise ValueError()
    elif "[" in authority or "]" in authority or authority.endswith(":"):
        raise ValueError()
    if url.scheme == "https":
        connection = http.client.HTTPSConnection
    elif url.scheme == "http" and ipaddress.ip_address(host).is_loopback:
        connection = http.client.HTTPConnection
    else:
        raise ValueError()
    return connection, host, port, url.path + "/chat/completions"


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError()
        result[key] = value
    return result


def invalid_constant(_):
    raise ValueError()


def measure(target, model, key, prompt):
    kind, host, port, path = target
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 1,
        "temperature": 0,
        "stream": False,
    }).encode("ascii")
    conn = kind(host, port, timeout=30)
    try:
        conn.request("POST", path, body=body, headers={
            "Authorization": "Bearer " + key,
            "Content-Type": "application/json",
        })
        with conn.getresponse() as response:
            if response.status != 200:
                raise ValueError()
            expected = response.length
            if expected is not None and expected > LIMIT:
                raise ValueError()
            raw = response.read(LIMIT + 1)
            if len(raw) > LIMIT or (expected is not None and len(raw) != expected):
                raise ValueError()
    finally:
        conn.close()
    obj = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_fields,
                     parse_constant=invalid_constant)
    if not isinstance(obj, dict) or "error" in obj:
        raise ValueError()
    if not isinstance(obj.get("usage"), dict) or "error" in obj["usage"]:
        raise ValueError()
    count = obj["usage"]["prompt_tokens"]
    if type(count) is not int or not 0 <= count <= 10**9:
        raise ValueError()
    return count


def entropy_product(slot, viable):
    frequencies = {}
    for i in viable:
        delta = GROUPS[i][slot]
        frequencies[delta] = frequencies.get(delta, 0) + 1
    product = 1
    for n in frequencies.values():
        product *= n ** n
    return product


def identify(target, model, key):
    base = measure(target, model, key, PROMPTS[0])
    fields = ["IDENTIFY", "v2", "set=" + SET_ID, f"base={base}"]
    unused = list(range(12))
    exact = [0] * len(GROUPS)
    error = [0] * len(GROUPS)
    while GROUPS:
        remaining = len(unused)
        leader = min(range(len(GROUPS)), key=lambda i: (-exact[i], error[i], i))
        best = exact[leader]
        if best + remaining < 9 or remaining == 0:
            break
        if best >= 9 and all(best > hits + remaining
                             for i, hits in enumerate(exact) if i != leader):
            break
        viable = [i for i, hits in enumerate(exact)
                  if hits + remaining >= max(9, best)]
        slot = min(unused, key=lambda s: (entropy_product(s, viable), s))
        time.sleep(3.5)
        count = measure(target, model, key, PROMPTS[slot + 1])
        fields.append(f"p{slot + 1:02d}={count}")
        unused.remove(slot)
        delta = count - base
        for i, row in enumerate(GROUPS):
            distance = abs(row[slot] - delta)
            exact[i] += distance == 0
            error[i] += distance
    return " ".join(fields)


def main():
    target = endpoint()
    model = os.environ["MODEL"]
    if not model.strip():
        raise ValueError()
    key = os.environ.get("API_KEY")
    if not key:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            key = getpass.getpass("API key: ")
    if not key or any(not 33 <= ord(ch) <= 126 for ch in key):
        raise ValueError()
    print(identify(target, model, key))


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt):
        sys.exit("Identification failed.")
`;
}
