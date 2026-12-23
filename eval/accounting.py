import re


_MAX_SAFE = (1 << 53) - 1
_HASH = re.compile(r"[0-9a-f]{64}")
_ROUTES = ("chat", "raw")


def _require(condition):
    if not condition:
        raise ValueError("Invalid record")


def _safe_count(value):
    return type(value) is int and 0 <= value <= _MAX_SAFE


def _route_totals():
    return {
        "invalid_baseline": 0,
        "invalid_control": 0,
        "invalid_probe": 0,
        "explicit_rejections": 0,
        "quarantined_runs": 0,
    }


def _record_sample(sample, totals):
    _require(isinstance(sample, dict))
    for field, counter in (
        ("base", "invalid_baseline"),
        ("control", "invalid_control"),
        ("probe", "invalid_probe"),
    ):
        _require(field in sample)
        value = sample[field]
        if value is None:
            totals[counter] += 1
        elif field == "probe" and type(value) is str and value == "rejected":
            totals["explicit_rejections"] += 1
        else:
            _require(_safe_count(value))


def _record_route(route, totals):
    _require(isinstance(route, dict))
    parity = route.get("parity")
    observations = route.get("observations")
    _require(type(parity) is bool)
    _require(isinstance(observations, list) and 1 <= len(observations) <= 8)

    hashes = []
    requests = 0
    for observation in observations:
        _require(isinstance(observation, dict))
        digest = observation.get("hash")
        _require(type(digest) is str and _HASH.fullmatch(digest))
        _require(digest not in hashes)
        hashes.append(digest)

        carriers = observation.get("carriers")
        _require(isinstance(carriers, list) and len(carriers) == 2)
        for pair in carriers:
            _require(isinstance(pair, list) and len(pair) == 2)
            for sample in pair:
                _record_sample(sample, totals)
                requests += 3

    if not parity:
        totals["quarantined_runs"] += 1
    return hashes, requests


def summarize(rows, scheduled):
    _require(type(scheduled) is int and scheduled > 0)
    _require(isinstance(rows, list) and len(rows) <= scheduled)
    result = {
        "scheduled_runs": scheduled,
        "completed_runs": len(rows),
        "missing_runs": scheduled - len(rows),
        "ordinary_requests": 0,
        "chat_requests": 0,
        "raw_requests": 0,
        "recorded_requests": 0,
        "chat": _route_totals(),
        "raw": _route_totals(),
    }
    aliases = set()
    for row in rows:
        _require(isinstance(row, dict))
        alias = row.get("alias")
        _require(type(alias) is str and alias.strip() and alias not in aliases)
        aliases.add(alias)

        counts = row.get("counts")
        _require(isinstance(counts, list) and len(counts) == 13)
        _require(all(_safe_count(count) for count in counts))
        ordinary = len(counts)  # Each entry is a token count from one request.
        recorded = row.get("requests")
        _require(type(recorded) is int and recorded >= 0)

        routes = row.get("routes")
        _require(isinstance(routes, dict))
        route_requests = 0
        if routes:
            _require(set(routes) == set(_ROUTES))
            expected_hashes = None
            for name in _ROUTES:
                hashes, requests = _record_route(routes[name], result[name])
                if expected_hashes is None:
                    expected_hashes = hashes
                else:
                    _require(hashes == expected_hashes)
                result[name + "_requests"] += requests
                route_requests += requests

        _require(recorded == ordinary + route_requests)
        result["ordinary_requests"] += ordinary
        result["recorded_requests"] += recorded

    return result
