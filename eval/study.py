import math
import re

from eval.calibrate import fit, predict
from eval.matched import distances


_MODES = ("probability", "behavior", "combined")
_HEX = re.compile(r"(?:[0-9a-f]{2})+")


def _fields(value, names):
    if type(value) is not dict or value.keys() != set(names):
        raise ValueError(f"expected fields {', '.join(names)}")


def _list(value, sizes):
    if type(value) is not list or len(value) not in sizes:
        raise ValueError("unexpected list type or length")


def _bundle(value):
    _fields(value, ("p", "b", "requests", "length_stops"))
    prompts = value["p"]
    _list(prompts, (32, 64))
    bits = value["b"]
    _list(bits, (12,))
    if any(type(bit) is not int or bit not in (0, 1) for bit in bits):
        raise ValueError("invalid behavior bit")
    if type(value["requests"]) is not int or value["requests"] != len(prompts) + 12:
        raise ValueError("invalid request count")
    if type(value["length_stops"]) is not int or not 0 <= value["length_stops"] <= 12:
        raise ValueError("invalid length stop count")

    decoded = []
    for prompt in prompts:
        _list(prompt, range(6))
        tokens = {}
        for pair in prompt:
            _list(pair, (2,))
            token, logprob = pair
            if type(token) is not str or len(token) > 8192 or not _HEX.fullmatch(token):
                raise ValueError("invalid hex token")
            if type(logprob) is not float or not math.isfinite(logprob) or logprob > 0:
                raise ValueError("invalid log probability")
            raw = bytes.fromhex(token)
            if raw in tokens:
                raise ValueError("duplicate token")
            tokens[raw] = logprob
        if math.fsum(math.exp(lp) for lp in tokens.values()) > 1 + 1e-10:
            raise ValueError("excess probability mass")
        decoded.append(list(tokens.items()))
    return {"p": decoded, "b": bits.copy()}


def _vectors(value):
    for name in ("p", "b"):
        vector = value[name]
        _list(vector, (2,))
        for distance in vector:
            if type(distance) not in (float, int) or not 0 <= distance <= 1:
                raise ValueError("invalid distance")
            try:
                finite = math.isfinite(distance)
            except OverflowError:
                finite = False
            if not finite:
                raise ValueError("nonfinite distance")


def _feature(value, minimum, maximum):
    _fields(value, ("p", "b", "used"))
    _vectors(value)
    if type(value["used"]) is not int or not minimum <= value["used"] <= maximum:
        raise ValueError("invalid used count")


def features(target, refs):
    _list(refs, (2,))
    bundles = [_bundle(item) for item in (target, *refs)]
    count = len(bundles[0]["p"])
    if any(len(bundle["p"]) != count for bundle in bundles):
        raise ValueError("inconsistent prompt counts")
    keep = [i for i in range(count) if all(bundle["p"][i] for bundle in bundles)]
    if not keep:
        return None
    for bundle in bundles:
        bundle["p"] = [bundle["p"][i] for i in keep]
    result = distances(bundles[0], bundles[1:], compatible=True)
    if result is None:
        return None
    _feature(result, 0, len(keep))
    return result if result["used"] * 2 >= count else None


def train(rows):
    _list(rows, (3,))
    classes = set()
    for row in rows:
        _fields(row, ("p", "b", "truth", "split"))
        _vectors(row)
        if type(row["split"]) is not str or row["split"] != "train":
            raise ValueError("expected training split")
        truth = row["truth"]
        if truth is not None and (type(truth) is not int or truth not in (0, 1)):
            raise ValueError("invalid training class")
        classes.add(truth)
    if len(classes) != 3:
        raise ValueError("expected one row per class")
    return {mode: fit(rows, mode) for mode in _MODES}


def score(models, feature):
    _fields(models, _MODES)
    _feature(feature, 16, 64)
    result = {
        mode: predict(models[mode], feature["p"], feature["b"]) for mode in _MODES
    }
    result["tokenizer"] = {"top": 0, "confidence": 0.5, "accepted": True}
    return result
