import math


_WEIGHTS = {
    "probability": (1.0,),
    "behavior": (0.0,),
    "combined": (0.0, 0.25, 0.5, 0.75, 1.0),
}
_SCALES = (1, 4, 16, 64, 256, 1024)


def _fields(value, expected):
    if type(value) is not dict or value.keys() != expected:
        raise ValueError("invalid fields")


def _unit_number(value):
    return type(value) in (int, float) and 0 <= value <= 1


def _pair(value):
    if type(value) is not list or len(value) != 2 or not all(
        _unit_number(x) for x in value
    ):
        raise ValueError("expected two distances in [0, 1]")


def _rank(p, b, w):
    d0 = w * p[0] + (1 - w) * b[0]
    d1 = w * p[1] + (1 - w) * b[1]
    return int(d1 < d0), min(d0, d1), abs(d0 - d1)


def _confidence(gap, scale):
    return 1.0 / (1.0 + math.exp(-scale * gap))


def fit(rows, mode):
    if type(mode) is not str or mode not in _WEIGHTS:
        raise ValueError("invalid mode")
    if type(rows) is not list or not rows:
        raise ValueError("expected a nonempty training list")

    classes = set()
    for row in rows:
        _fields(row, {"p", "b", "truth", "split"})
        if type(row["split"]) is not str or row["split"] != "train":
            raise ValueError("expected train split")
        _pair(row["p"])
        _pair(row["b"])
        truth = row["truth"]
        if truth is not None and (type(truth) is not int or truth not in (0, 1)):
            raise ValueError("invalid truth")
        classes.add(truth)
    if classes != {0, 1, None}:
        raise ValueError("training requires both known classes and unknowns")

    best = None
    for weight in _WEIGHTS[mode]:
        known = []
        for row in rows:
            if row["truth"] is not None:
                top, _, gap = _rank(row["p"], row["b"], weight)
                known.append((gap, top == row["truth"]))
        for scale in _SCALES:
            loss = math.fsum(
                (_confidence(gap, scale) - correct) ** 2 for gap, correct in known
            ) / len(known)
            candidate = (loss, scale, weight)
            if best is None or candidate < best:
                best = candidate

    _, scale, weight = best
    known_count = len(known)
    unknown_count = len(rows) - known_count
    changes = {}
    for row in rows:
        top, distance, gap = _rank(row["p"], row["b"], weight)
        changes.setdefault(distance, 0)
        if gap:
            if row["truth"] is None:
                changes[distance] -= known_count
            elif row["truth"] == top:
                changes[distance] += unknown_count

    # Compare integer score changes relative to abstaining on every row.
    threshold = -1
    score = best_score = 0
    for distance in sorted(changes):
        score += changes[distance]
        if score > best_score:
            best_score = score
            threshold = distance
    return {"w": weight, "s": scale, "threshold": threshold}


def predict(model, p, b):
    _fields(model, {"w", "s", "threshold"})
    weight, scale, threshold = model["w"], model["s"], model["threshold"]
    if type(weight) not in (int, float) or weight not in _WEIGHTS["combined"]:
        raise ValueError("invalid weight")
    if type(scale) not in (int, float) or scale not in _SCALES:
        raise ValueError("invalid scale")
    if type(threshold) not in (int, float) or not (
        threshold == -1 or _unit_number(threshold)
    ):
        raise ValueError("invalid threshold")
    _pair(p)
    _pair(b)
    top, distance, gap = _rank(p, b, weight)
    return {
        "top": top,
        "confidence": _confidence(gap, scale),
        "accepted": gap > 0 and distance <= threshold,
    }
