"""Evaluate frozen models on a prevalidated three-target study."""

from math import isfinite


_MODES = ("probability", "behavior", "combined", "tokenizer")
_MODEL_MODES = _MODES[:3]


def _fields(value, names):
    if type(value) is not dict or value.keys() != set(names):
        raise ValueError(f"expected a dict with fields {', '.join(names)}")


def _number(value):
    return type(value) is int or (type(value) is float and isfinite(value))


def _validate(data):
    _fields(data, ("models", "targets"))
    models = data["models"]
    _fields(models, _MODEL_MODES)
    for model in models.values():
        _fields(model, ("w", "s", "threshold"))
        from eval.calibrate import predict
        predict(model, [0, 1], [0, 1])

    targets = data["targets"]
    if type(targets) is not list or len(targets) != 3:
        raise ValueError("expected a list of three targets")

    labels = set()
    for target in targets:
        _fields(target, ("truth", "feature"))
        truth = target["truth"]
        if truth is not None and (type(truth) is not int or truth not in (0, 1)):
            raise ValueError("truth must be 0, 1, or None")
        labels.add(truth)

        feature = target["feature"]
        if feature is None:
            continue
        _fields(feature, ("p", "b", "used"))
        if type(feature["used"]) is not int or not 32 <= feature["used"] <= 64:
            raise ValueError("used must be an integer from 32 through 64")
        for name in ("p", "b"):
            distances = feature[name]
            if type(distances) is not list or len(distances) != 2:
                raise ValueError(f"{name} must be a list of two distances")
            if any(not _number(d) or d < 0 for d in distances):
                raise ValueError(f"{name} must contain finite nonnegative distances")

    if labels != {0, 1, None}:
        raise ValueError("each truth value must occur once")


def _validate_prediction(prediction):
    _fields(prediction, ("top", "confidence", "accepted"))
    if type(prediction["top"]) is not int or prediction["top"] not in (0, 1):
        raise ValueError("top must be 0 or 1")
    confidence = prediction["confidence"]
    if not _number(confidence) or not 0 <= confidence <= 1:
        raise ValueError("confidence must be a probability")
    if type(prediction["accepted"]) is not bool:
        raise ValueError("accepted must be a bool")


def evaluate(data):
    from eval.study import score as infer
    from eval.reliability import summarize

    _validate(data)
    predictions = {mode: [] for mode in _MODES}
    for target in data["targets"]:
        feature = target["feature"]
        if feature is None:
            for mode in _MODEL_MODES:
                predictions[mode].append(None)
            predictions["tokenizer"].append(
                {"top": 0, "confidence": 0.5, "accepted": True}
            )
        else:
            scores = infer(data["models"], feature)
            _fields(scores, _MODES)
            for mode in _MODES:
                _validate_prediction(scores[mode])
                predictions[mode].append(scores[mode].copy())

    result = {}
    for mode, items in predictions.items():
        rows = [
            {**item, "truth": target["truth"]}
            for item, target in zip(items, data["targets"], strict=True)
            if item is not None
        ]
        known = [row for row in rows if row["truth"] is not None]
        correct = [row for row in known if row["top"] == row["truth"]]
        result[mode] = {
            "predictions": items,
            "valid_n": len(rows),
            "top1": len(correct) / 2,
            "top3": len(known) / 2,
            "accuracy": sum(row["accepted"] for row in correct) / 2,
            "coverage": sum(row["accepted"] for row in rows) / 3,
            "unknown_rejected": not any(
                row["accepted"] for row in rows if row["truth"] is None
            ),
            "reliability5": summarize(rows, 5) if rows else None,
            "reliability10": summarize(rows, 10) if rows else None,
        }
    return result
