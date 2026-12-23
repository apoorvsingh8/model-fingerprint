import argparse
import http.client
import ipaddress
import json
import math
import os
import sys
import time
from importlib import resources
from urllib.parse import urlsplit

from .fixtures import PROBES, fixture


RESPONSE_LIMIT = 1 << 20
TIMEOUT = 15
MIN_INTERVAL = 3.5
MAX_ATTEMPTS = 3
MAX_BACKOFF = 8.0


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError
        result[key] = value
    return result


def reject_constant(_):
    raise ValueError


def parse_json(raw):
    return json.loads(
        raw.decode("utf-8"),
        object_pairs_hook=unique_object,
        parse_constant=reject_constant,
    )


def reference():
    path = resources.files("identify").joinpath("data", "reference.json")
    if not path.is_file():
        from pathlib import Path
        path = Path(__file__).resolve().parents[2] / "data/reference.json"
    return parse_json(path.read_bytes())


def prompts(set_index, reference):
    prefix = reference["prefix"]
    suffix = reference["suffix"]
    probes = reference["probes"]
    sets = reference["sets"]
    if not isinstance(prefix, str) or not isinstance(suffix, str):
        raise ValueError
    if not isinstance(probes, list) or not all(isinstance(p, str) for p in probes):
        raise ValueError
    if not isinstance(sets, list) or len(sets) != 50:
        raise ValueError
    for indices in sets:
        if not isinstance(indices, list) or len(indices) != 12:
            raise ValueError
        if any(type(i) is not int or not 0 <= i < len(probes) for i in indices):
            raise ValueError
    return [prefix + suffix] + [prefix + probes[i] + suffix for i in sets[set_index]]


class Endpoint:
    def __init__(self):
        raw = os.environ["OPENAI_BASE_URL"]
        if any(ord(c) <= 32 or ord(c) == 127 for c in raw):
            raise ValueError
        if any(c in raw for c in "\\?#"):
            raise ValueError
        url = urlsplit(raw)
        if not raw.isascii() or url.netloc.endswith(":") or not url.hostname or "@" in url.netloc or not url.path.endswith("/v1"):
            raise ValueError
        host = url.hostname
        if url.scheme == "https":
            self.connection = http.client.HTTPSConnection
        elif url.scheme == "http":
            if host == "localhost":
                # Pin the socket destination independently of local name resolution.
                host = str(ipaddress.IPv4Address((127 << 24) + 1))
            elif not ipaddress.ip_address(host).is_loopback:
                raise ValueError
            self.connection = http.client.HTTPConnection
        else:
            raise ValueError
        self.host = host
        self.port = url.port
        if self.port == 0:
            raise ValueError
        self.path = url.path + "/chat/completions"
        self.model = os.environ["OPENAI_MODEL"]
        if not self.model.strip():
            raise ValueError
        self.headers = {"Content-Type": "application/json", "Accept": "application/json"}
        key = os.environ.get("OPENAI_API_KEY")
        if key:
            if any(not 33 <= ord(c) <= 126 for c in key):
                raise ValueError
            self.headers["Authorization"] = "Bearer " + key
        self.next_request = 0.0

    def prompt_count(self, content):
        return self._measure({"messages": [{"role": "user", "content": content}]})

    def template_count(self, probe):
        fields = {"messages": probe["messages"]}
        if probe["tools"] is not None:
            fields["tools"] = probe["tools"]
        if probe["continue_final_message"]:
            fields.update(add_generation_prompt=False, continue_final_message=True)
        return self._measure(fields)

    def _measure(self, fields):
        payload = json.dumps({
            "model": self.model,
            **fields,
            "max_tokens": 1,
            "stream": False,
            "temperature": 0,
        }).encode("ascii")
        for attempt in range(MAX_ATTEMPTS):
            wait = self.next_request - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self.next_request = time.monotonic() + MIN_INTERVAL
            conn = self.connection(self.host, self.port, timeout=TIMEOUT)
            try:
                conn.request("POST", self.path, body=payload, headers=self.headers)
                response = conn.getresponse()
                if response.status == 200:
                    raw = response.read(RESPONSE_LIMIT + 1)
                    if len(raw) > RESPONSE_LIMIT:
                        raise ValueError
                    count = parse_json(raw)["usage"]["prompt_tokens"]
                    if type(count) is not int or not 0 <= count <= 1_000_000_000:
                        raise ValueError
                    return count
                if response.status not in (429, 503) or attempt + 1 == MAX_ATTEMPTS:
                    raise ValueError
                delay = MIN_INTERVAL * 2 ** attempt
                retry_after = response.getheader("Retry-After")
                if retry_after is not None:
                    try:
                        seconds = float(retry_after)
                    except ValueError:
                        raise ValueError from None
                    if not math.isfinite(seconds) or not 0 <= seconds <= MAX_BACKOFF:
                        raise ValueError
                    delay = max(delay, seconds)
                self.next_request = max(self.next_request, time.monotonic() + delay)
            finally:
                conn.close()
        raise ValueError


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError


def collect(index, adaptive=False, templates=False, tools=False, prefill=False):
    if type(index) is not int or not 0 <= index < 50 or ((tools or prefill) and not templates):
        raise ValueError
    ref = reference()
    contents = prompts(index, ref)
    endpoint = Endpoint()
    if adaptive:
        from .planner import collect as plan
        counts = plan(ref, index, lambda i: endpoint.prompt_count(contents[0 if i is None else i + 1]))
    else:
        counts = [endpoint.prompt_count(content) for content in contents]
    result = {"version": 1, "reference": ref["version"], "set": index, "counts": counts}
    if adaptive:
        result["adaptive"] = True
    if templates:
        result["templates"] = []
        for variant in (0, 1):
            counts = dict.fromkeys((*PROBES, "repeat"))
            for kind in counts:
                if (kind == "tools" and not tools) or (kind == "prefill" and not prefill):
                    continue
                probe = fixture("user" if kind == "repeat" else kind, variant)
                counts[kind] = endpoint.template_count(probe)
            result["templates"].append(counts)
    return result


def run(argv):
    parser = Parser(prog="identify run", allow_abbrev=False,
                    description="Test only authorized endpoints. Set OPENAI_BASE_URL ending in /v1, "
                                "OPENAI_MODEL and optionally OPENAI_API_KEY in your environment.")
    parser.add_argument("--set", default="4", help="zero-based probe set (0–49)")
    parser.add_argument("--adaptive", action="store_true", help="stop when the decision is settled")
    parser.add_argument("--templates", action="store_true", help="include paired chat templates")
    parser.add_argument("--tools", action="store_true", help="include tool definitions with --templates")
    parser.add_argument("--prefill", action="store_true", help="include assistant continuation with --templates")
    args = parser.parse_args(argv)
    if not args.set.isascii() or not args.set.isdecimal():
        raise ValueError
    result = collect(int(args.set), args.adaptive, args.templates, args.tools, args.prefill)
    print(json.dumps(result, separators=(",", ":")))
    return 0


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        if args in (["--help"], ["-h"]):
            print("Usage: identify run [options] | compare A.json B.json | drift baseline.json | report results.json\nOnly run and drift contact your configured endpoint. Use identify run --help for options.\nhttps://github.com/apoorvsingh8/model-fingerprint")
            return 0
        if args[:1] == ["run"]:
            return run(args[1:])
        if args and args[0] in ("compare", "drift", "report"):
            from .reports import main as report_main
            return report_main(args)
        raise ValueError
    except (Exception, KeyboardInterrupt):
        print("identify failed", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
