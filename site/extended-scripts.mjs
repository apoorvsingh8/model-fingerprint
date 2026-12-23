import { validPanel } from "./extended.mjs";

export function generateExtended(group, route) {
  if (route !== "chat" && route !== "raw") {
    throw new TypeError("Unknown completion route");
  }

  if (!validPanel(group)) throw new TypeError("Invalid marker panel");
  const hashes = [...group.selected_marker_hashes];

  return String.raw`#!/usr/bin/env python3
import hashlib
import http.client
import ipaddress
import json
import os
import sys

HASHES = ${JSON.stringify(hashes)}
PATH = "${route === "chat" ? "/v1/chat/completions" : "/v1/completions"}"
CARRIERS = (("Repeat after me: «", "»"), ("\n", "\n"))
MAX_RESPONSE = 1 << 20
TIMEOUT = 10


class FixtureError(Exception):
    pass


def endpoint():
    host = os.environ.get("LOCAL_HOST", "")
    port = os.environ.get("LOCAL_PORT", "")
    model = os.environ.get("LOCAL_MODEL", "")
    if "%" in host or not ipaddress.ip_address(host).is_loopback:
        raise FixtureError()
    if not (1 <= len(port) <= 5 and port.isascii() and port.isdecimal()):
        raise FixtureError()
    if not 1 <= int(port) <= 65535 or not model.strip():
        raise FixtureError()
    return host, int(port), model


def read_markers():
    raw = sys.stdin.buffer.read(65537)
    if len(raw) > 65536:
        raise FixtureError()
    markers = json.loads(raw.decode("utf-8"))
    if not isinstance(markers, list) or len(markers) != len(HASHES):
        raise FixtureError()
    for marker, expected in zip(markers, HASHES):
        if not isinstance(marker, str) or not marker:
            raise FixtureError()
        if hashlib.sha256(marker.encode("utf-8")).hexdigest() != expected:
            raise FixtureError()
    return markers


def unique_fields(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise FixtureError()
    return obj


def invalid_number(_):
    raise FixtureError()


def measure(target, prompt, is_probe):
    host, port, model = target
    payload = {"model": model, "max_tokens": 1, "stream": False}
    ${route === "chat"
      ? 'payload["messages"] = [{"role": "user", "content": prompt}]'
      : 'payload["prompt"] = prompt'}

    conn = http.client.HTTPConnection(host, port, timeout=TIMEOUT)
    try:
        conn.request("POST", PATH, body=json.dumps(payload).encode("ascii"),
                     headers={"Content-Type": "application/json"})
        response = conn.getresponse()
        status = response.status
        if not (200 <= status < 300 or status in (400, 403, 422)):
            raise FixtureError()
        body = response.read(MAX_RESPONSE + 1)
        if len(body) > MAX_RESPONSE or response.length not in (None, 0):
            raise FixtureError()
    finally:
        conn.close()

    data = json.loads(body.decode("utf-8"), object_pairs_hook=unique_fields,
                      parse_constant=invalid_number)
    if not isinstance(data, dict):
        raise FixtureError()
    if status >= 400 or "error" in data:
        if "choices" in data or "usage" in data:
            raise FixtureError()
        error = data.get("error")
        if isinstance(error, dict) and error.get("code") in (
            "content_filter", "content_policy_violation"
        ):
            return "rejected" if is_probe else None
        raise FixtureError()

    choices = data.get("choices")
    if not isinstance(choices, list) or len(choices) != 1:
        return None
    choice = choices[0]
    if not isinstance(choice, dict) or choice.get("finish_reason") not in ("length", "stop"):
        return None
    if PATH == "/v1/chat/completions":
        message = choice.get("message")
        if (not isinstance(message, dict) or message.get("role") != "assistant"
                or not isinstance(message.get("content"), str)):
            return None
    elif not isinstance(choice.get("text"), str):
        return None

    usage = data.get("usage")
    count = usage.get("prompt_tokens") if isinstance(usage, dict) else None
    return count if type(count) is int and 0 <= count <= 2**53 - 1 else None


def main():
    target = endpoint()
    markers = read_markers()
    rows = []
    for digest, marker in zip(HASHES, markers):
        carriers = []
        control = marker[:1] + " " + marker[1:]
        for prefix, suffix in CARRIERS:
            samples = []
            for _ in range(2):
                samples.append({
                    "base": measure(target, prefix + suffix, False),
                    "control": measure(target, prefix + control + suffix, False),
                    "probe": measure(target, prefix + marker + suffix, True),
                })
            carriers.append(samples)
        rows.append({"hash": digest, "carriers": carriers})
    print(json.dumps(rows, separators=(",", ":")))


if __name__ == "__main__":
    try:
        main()
    except (FixtureError, OSError, ValueError, RecursionError, http.client.HTTPException):
        sys.exit(1)
`;
}
