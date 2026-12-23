import math
import re


_FIELDS = {"schema", "requests", "length_stops", "b", "p"}
_HEX_BYTES = re.compile(r"[0-9a-f]+")


def _decode(signal):
    if type(signal) is not dict or signal.keys() != _FIELDS:
        raise ValueError("invalid signal fields")
    if type(signal["schema"]) is not str or signal["schema"] != "identify.signals.v1":
        raise ValueError("invalid schema")
    if type(signal["requests"]) is not int or signal["requests"] != 76:
        raise ValueError("invalid request count")
    stops = signal["length_stops"]
    if type(stops) is not int or not 0 <= stops <= 12:
        raise ValueError("invalid length stop count")

    behavior = signal["b"]
    if type(behavior) is not list or len(behavior) != 12:
        raise ValueError("expected 12 behavior values")
    if any(type(bit) is not int or bit not in (0, 1) for bit in behavior):
        raise ValueError("invalid behavior value")

    prompts = signal["p"]
    if type(prompts) is not list or len(prompts) != 64:
        raise ValueError("expected 64 prompts")
    decoded = []
    for row in prompts:
        if type(row) is not list or not 1 <= len(row) <= 5:
            raise ValueError("invalid prompt row")
        entries = []
        seen = set()
        for pair in row:
            if type(pair) is not list or len(pair) != 2:
                raise ValueError("invalid token pair")
            token, logprob = pair
            if (
                type(token) is not str
                or not 2 <= len(token) <= 8192
                or len(token) % 2
                or not _HEX_BYTES.fullmatch(token)
            ):
                raise ValueError("invalid hex token")
            if type(logprob) is not float or not math.isfinite(logprob) or logprob > 0:
                raise ValueError("invalid log probability")
            raw = bytes.fromhex(token)
            if raw in seen:
                raise ValueError("repeated token in prompt")
            seen.add(raw)
            entries.append((raw, logprob))
        if math.fsum(math.exp(value) for _, value in entries) > 1 + 1e-10:
            raise ValueError("excess probability mass")
        decoded.append(entries)

    return {"p": decoded, "b": behavior.copy()}


def _combined(result):
    return [(p + b) / 2 for p, b in zip(result["p"], result["b"])]


def _winner(scores):
    if scores[0] < scores[1]:
        return "A"
    if scores[1] < scores[0]:
        return "B"
    return None


def compare(target, left, right, *, compatible, distances):
    if compatible is not True:
        raise ValueError("comparison requires compatibility")

    signals = [_decode(signal) for signal in (target, left, right)]
    result = {
        "schema": "identify.signal-comparison.v1",
        "used": 0,
        "probability": None,
        "behavior": None,
        "combined": None,
        "nearest": None,
        "votes": 0,
    }
    full = distances(signals[0], signals[1:], compatible=True)
    if full is None:
        return result

    combined = _combined(full)
    result.update(
        used=full["used"],
        probability=list(full["p"]),
        behavior=list(full["b"]),
        combined=combined,
    )
    winner = _winner(combined)
    if winner is None:
        return result

    votes = 0
    for start in range(0, 64, 8):
        blocks = [{**s, "p": s["p"][start:start + 8]} for s in signals]
        block = distances(blocks[0], blocks[1:], compatible=True)
        if block is not None and _winner(_combined(block)) == winner:
            votes += 1

    result["votes"] = votes
    if votes >= 6:
        result["nearest"] = winner
    return result
