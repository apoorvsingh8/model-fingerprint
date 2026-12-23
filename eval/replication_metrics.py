from .reliability import summarize


def metrics(rows):
    try:
        rows = list(rows)
    except TypeError as exc:
        raise ValueError("rows must be an iterable of three dicts") from exc

    if len(rows) != 3:
        raise ValueError("expected exactly three rows")

    seen = set()
    valid = []
    known_correct = known_with_evidence = accepted_correct = accepted_n = 0
    unknown_rejected = True

    for row in rows:
        if type(row) is not dict or row.keys() != {"truth", "prediction"}:
            raise ValueError("each row must contain exactly truth and prediction")

        truth = row["truth"]
        if truth is not None and (type(truth) is not int or truth not in (0, 1)):
            raise ValueError("truth must be 0, 1, or None")
        if truth in seen:
            raise ValueError("each truth must occur exactly once")
        seen.add(truth)

        prediction = row["prediction"]
        if prediction is None:
            continue
        if type(prediction) is not dict or prediction.keys() != {
            "top", "accepted", "confidence"
        }:
            raise ValueError("prediction must contain exactly top, accepted, and confidence")

        top = prediction["top"]
        accepted = prediction["accepted"]
        confidence = prediction["confidence"]
        if type(top) is not int or top not in (0, 1):
            raise ValueError("top must be the integer 0 or 1")
        if type(accepted) is not bool:
            raise ValueError("accepted must be a bool")
        if type(confidence) not in (float, int) or not 0 <= confidence <= 1:
            raise ValueError("confidence must be a finite number in [0, 1]")

        valid.append({"truth": truth, "top": top, "confidence": confidence, "accepted": accepted})
        accepted_n += accepted
        if truth is None:
            unknown_rejected = not accepted
        else:
            known_with_evidence += 1
            if top == truth:
                known_correct += 1
                accepted_correct += accepted

    return {
        "top1": known_correct / 2,
        "top3": known_with_evidence / 2,
        "accuracy": accepted_correct / 2,
        "coverage": accepted_n / 3,
        "accepted_accuracy": accepted_correct / accepted_n if accepted_n else None,
        "unknown_rejected": unknown_rejected,
        "valid_n": len(valid),
        "reliability5": summarize(valid, 5) if valid else None,
        "reliability10": summarize(valid, 10) if valid else None,
    }
