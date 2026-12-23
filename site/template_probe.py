"""Build local count evidence from paired chat prompts without retaining rendered text."""

import getpass
import http.client
import ipaddress
import json
import os
import sys
import time
import warnings
from urllib.parse import urlsplit

LIMIT = 1024 * 1024
PROBES = ("user", "system", "multi", "prefill", "tools")


def _validate_variant(variant):
    if isinstance(variant, bool) or not isinstance(variant, int) or variant not in (0, 1):
        raise ValueError("variant must be 0 or 1")


def fixture(kind, variant=0):
    _validate_variant(variant)
    if kind not in PROBES:
        raise ValueError("unknown probe kind")

    if variant == 0:
        user, system, question, answer, prefill = " Ué ", "\tSé", "Qé\n", " Aé", "Pé "
    else:
        user, system, question, answer, prefill = "\tU雪\n", " S雪", "Q雪 ", "\nA雪", "P雪\t"

    messages = []
    if kind == "system":
        messages.append({"role": "system", "content": system})
    elif kind == "multi":
        messages.extend([
            {"role": "user", "content": question},
            {"role": "assistant", "content": answer},
        ])
    messages.append({"role": "user", "content": user})
    if kind == "prefill":
        messages.append({"role": "assistant", "content": prefill})

    tools = None
    if kind == "tools":
        tools = [{
            "type": "function",
            "function": {
                "name": "noop",
                "description": "Return null without taking any action.",
                "parameters": {"type": "object", "properties": {}},
            },
        }]

    return {
        "messages": messages,
        "tools": tools,
        "add_generation_prompt": kind != "prefill",
        "continue_final_message": kind == "prefill",
    }


def endpoint():
    raw = os.environ["BASE_URL"]
    if (not raw.isascii() or any(ord(ch) <= 32 or ord(ch) == 127 for ch in raw)
            or any(ch in raw for ch in "?#\\") or not raw.endswith("/v1")):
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


def measure(target, model, key, probe):
    connection, host, port, path = target
    payload = {
        "model": model,
        "messages": probe["messages"],
        "max_tokens": 1,
        "temperature": 0,
        "stream": False,
    }
    if probe["tools"] is not None:
        payload["tools"] = probe["tools"]
    if probe["continue_final_message"]:
        payload["add_generation_prompt"] = probe["add_generation_prompt"]
        payload["continue_final_message"] = True

    body = json.dumps(payload).encode("ascii")
    conn = connection(host, port, timeout=30)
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


def main():
    flags = sys.argv[1:]
    if any(flag not in ("--tools", "--prefill") for flag in flags):
        raise ValueError()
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

    results = []
    first_request = True
    for variant in (0, 1):
        counts = dict.fromkeys((*PROBES, "repeat"))
        original = fixture("user", variant)
        for kind in counts:
            if kind in ("prefill", "tools") and "--" + kind not in flags:
                continue
            probe = original if kind in ("user", "repeat") else fixture(kind, variant)
            if not first_request:
                time.sleep(3.5)
            counts[kind] = measure(target, model, key, probe)
            first_request = False
        results.append(counts)
    print("TEMPLATE v1 " + json.dumps(results, separators=(",", ":")))


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt):
        sys.exit("Identification failed.")
