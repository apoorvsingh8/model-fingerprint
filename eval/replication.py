from eval.calibrate import predict

from eval.calibrate import fit
from eval.study import score, train


_WEIGHTS = {"probability": 1, "behavior": 0, "combined": 0.5}
_FEATURE_KEYS = {"p", "b", "used"}


def fit_fixed(rows):
    try:
        models = train(rows)
        modified_rows = [
            {
                **row,
                "p": [(p + b) / 2 for p, b in zip(row["p"], row["b"], strict=True)],
            }
            for row in rows
        ]
        combined = fit(modified_rows, "probability")
        return {
            "probability": models["probability"],
            "behavior": models["behavior"],
            "combined": {**combined, "w": 0.5},
        }
    except (TypeError, KeyError, IndexError, AttributeError, ArithmeticError) as exc:
        raise ValueError("invalid training rows or fit") from exc


def _validate_models(models):
    if not isinstance(models, dict) or models.keys() != _WEIGHTS.keys():
        raise ValueError("expected probability, behavior and combined models")
    for mode, expected in _WEIGHTS.items():
        model = models[mode]
        if not isinstance(model, dict):
            raise ValueError(f"invalid {mode} model")
        predict(model, [0, 1], [0, 1])
        weight = model.get("w")
        if type(weight) not in (float, int) or weight != expected:
            raise ValueError(f"invalid {mode} weight")


def _validate_feature(feature, minimum, maximum):
    if not isinstance(feature, dict) or feature.keys() != _FEATURE_KEYS:
        raise ValueError("expected feature keys p, b and used")
    used = feature["used"]
    if type(used) is not int or not minimum <= used <= maximum:
        raise ValueError("invalid usable prompt count")
    for channel in ("p", "b"):
        pair = feature[channel]
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ValueError(f"expected two {channel} distances")
        for value in pair:
            if type(value) not in (int, float) or not 0 <= value <= 1:
                raise ValueError(f"invalid {channel} distance")


def assess(models, feature, blocks):
    _validate_models(models)
    if not isinstance(blocks, list) or len(blocks) not in (4, 8):
        raise ValueError("expected four or eight blocks")

    if feature is not None:
        _validate_feature(feature, 4 * len(blocks), 8 * len(blocks))

    total_used = 0
    for block in blocks:
        if block is None:
            continue
        _validate_feature(block, 4, 8)
        if feature is None or tuple(block["b"]) != tuple(feature["b"]):
            raise ValueError("block requires matching full behavior distances")
        total_used += block["used"]

    votes = dict.fromkeys(_WEIGHTS, 0)
    if feature is None:
        predictions = dict.fromkeys(_WEIGHTS)
        predictions["tokenizer"] = {"top": 0, "accepted": True, "confidence": 0.5}
        return {"predictions": predictions, "votes": votes}

    if total_used > feature["used"]:
        raise ValueError("block counts exceed full usable prompt count")

    try:
        predictions = score(models, feature)
    except (TypeError, KeyError, IndexError, AttributeError, ArithmeticError) as exc:
        raise ValueError("invalid scoring input") from exc

    predictions = {mode: dict(result) for mode, result in predictions.items()}
    for mode, weight in _WEIGHTS.items():
        result = predictions[mode]
        full = [weight * p + (1 - weight) * b for p, b in zip(feature["p"], feature["b"])]
        if full[0] == full[1]:
            continue
        for block in blocks:
            if block is None:
                continue
            left, right = (
                weight * p + (1 - weight) * b
                for p, b in zip(block["p"], block["b"])
            )
            if left != right and int(right < left) == result["top"]:
                votes[mode] += 1
        result["accepted"] = result["accepted"] and 4 * votes[mode] >= 3 * len(blocks)

    return {"predictions": predictions, "votes": votes}
