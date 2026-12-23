import http.client
import ipaddress
import json
import math
import re
import time


_HOST = str(ipaddress.IPv4Address(2130706433))
_MAX_BODY = 1_048_576
_TIMEOUT = 10.0
_MAX_SAFE_INTEGER = (1 << 53) - 1
_JSON_TYPE = re.compile(
    r'application/json(?:[ \t]*;[ \t]*charset[ \t]*=[ \t]*(?:utf-8|"utf-8"))?',
    re.ASCII | re.IGNORECASE,
)


class CollectionError(RuntimeError):
    pass


def _require(condition):
    if not condition:
        raise ValueError()


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result)
        result[key] = value
    return result


def _finite_float(literal):
    value = float(literal)
    _require(math.isfinite(value))
    return value


def _reject_constant(_literal):
    raise ValueError()


def _stage(summary, stage, reason):
    summary.update(stage=stage, reason=reason)


def _count(body, summary):
    _stage(summary, "json", "malformed_json")
    result = json.loads(
        body.decode("utf-8"),
        object_pairs_hook=_unique_object,
        parse_float=_finite_float,
        parse_constant=_reject_constant,
    )
    _stage(summary, "response", "invalid_response")
    _require(isinstance(result, dict) and "error" not in result)

    _stage(summary, "usage", "invalid_usage")
    usage = result.get("usage")
    _require(isinstance(usage, dict) and "error" not in usage)
    count = usage.get("prompt_tokens")
    _require(type(count) is int and 0 <= count <= _MAX_SAFE_INTEGER)

    _stage(summary, "choice", "invalid_choice")
    choices = result.get("choices")
    _require(isinstance(choices, list) and len(choices) == 1)
    choice = choices[0]
    _require(isinstance(choice, dict) and "error" not in choice)
    _require(choice.get("finish_reason") in ("stop", "length"))
    message = choice.get("message")
    _require(isinstance(message, dict) and "error" not in message)
    _require(message.get("role") == "assistant")

    _stage(summary, "content", "invalid_content")
    _require(isinstance(message.get("content"), str))
    return count


def _body_length(headers):
    types = headers.get_all("Content-Type", [])
    _require(len(types) == 1 and _JSON_TYPE.fullmatch(types[0].strip(" \t")))
    encodings = headers.get_all("Content-Encoding", [])
    _require(not encodings or (
        len(encodings) == 1 and encodings[0].strip(" \t").lower() == "identity"
    ))
    _require(not headers.get_all("Transfer-Encoding"))
    lengths = headers.get_all("Content-Length", [])
    _require(len(lengths) == 1)
    literal = lengths[0].strip(" \t")
    _require(literal.isascii() and literal.isdecimal())
    length = int(literal)
    _require(0 < length <= _MAX_BODY)
    return length


def _remaining(deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError()
    return remaining


def _request(port, payload, summary):
    _stage(summary, "connect", "transport_error")
    deadline = time.monotonic() + _TIMEOUT
    connection = http.client.HTTPConnection(_HOST, port, timeout=_remaining(deadline))
    try:
        connection.timeout = _remaining(deadline)
        connection.connect()
        _remaining(deadline)
        sock = connection.sock

        _stage(summary, "send", "transport_error")
        sock.settimeout(_remaining(deadline))
        connection.request(
            "POST",
            "/v1/chat/completions",
            body=payload,
            headers={"Content-Type": "application/json", "Connection": "close"},
        )
        summary["sent"] += 1
        _remaining(deadline)

        _stage(summary, "headers", "transport_error")
        sock.settimeout(_remaining(deadline))
        with connection.getresponse() as response:
            _remaining(deadline)
            _stage(summary, "status", "rejected_status")
            _require(response.status == 200)
            _stage(summary, "headers", "invalid_headers")
            expected = _body_length(response.headers)

            _stage(summary, "body", "transport_error")
            body = bytearray()
            while len(body) < expected:
                sock.settimeout(_remaining(deadline))
                block = response.read1(min(65536, expected - len(body)))
                _remaining(deadline)
                if not block:
                    _stage(summary, "body", "truncated")
                    raise ValueError()
                body.extend(block)
            _require(len(body) == expected)
            _remaining(deadline)
            summary["received"] += 1
    except TimeoutError:
        summary["reason"] = "timeout"
        raise
    finally:
        connection.close()
    return _count(body, summary)


def _prepare(port, reference, scheduled):
    _require(type(port) is int and 1 <= port <= 65535)
    _require(type(scheduled) is list and len(scheduled) == 3)
    aliases = tuple(scheduled)
    _require(all(
        type(alias) is str and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", alias)
        for alias in aliases
    ))
    _require(len(set(aliases)) == 3)
    _require(type(reference) is dict)
    prefix, suffix = reference["prefix"], reference["suffix"]
    _require(type(prefix) is str and type(suffix) is str)
    probes = reference["probes"]
    indices = reference["sets"][0]
    _require(isinstance(probes, (list, tuple)))
    _require(isinstance(indices, (list, tuple)) and len(indices) == 12)
    _require(all(type(i) is int and 0 <= i < len(probes) for i in indices))
    _require(len(set(indices)) == len(indices))
    literals = [probes[i] for i in indices]
    _require(all(type(literal) is str and literal for literal in literals))
    _require(len(set(literals)) == len(literals))

    payloads = [
        json.dumps(
            {
                "model": "default_model",
                "messages": [{"role": "user", "content": prefix + literal + suffix}],
                "temperature": 0,
                "max_tokens": 1,
                "stream": False,
            },
            separators=(",", ":"),
        ).encode("ascii")
        for literal in ["", *literals]
    ]
    return aliases, payloads


def collect(port, reference, scheduled, *, audit=None):
    summary = {
        "scheduled": 0,
        "attempted": 0,
        "sent": 0,
        "received": 0,
        "validated": 0,
        "failed": 0,
        "unattempted": 0,
        "stage": "input",
        "reason": "invalid_input",
        "ordinal": 0,
    }
    results = []
    succeeded = False
    try:
        aliases, payloads = _prepare(port, reference, scheduled)
        summary["scheduled"] = len(aliases) * len(payloads)
        for alias in aliases:
            counts = []
            for payload in payloads:
                summary["attempted"] += 1
                summary["ordinal"] = summary["attempted"]
                count = _request(port, payload, summary)
                summary["validated"] += 1
                counts.append(count)
            results.append({"alias": alias, "counts": counts, "requests": len(counts)})
        _stage(summary, "complete", "ok")
        succeeded = True
    except Exception:
        summary["failed"] = summary["attempted"] - summary["validated"]

    summary["unattempted"] = summary["scheduled"] - summary["attempted"]
    if audit is not None:
        try:
            audit(summary.copy())
        except Exception:
            succeeded = False
    if succeeded:
        return results
    raise CollectionError("Collection failed")
