from math import fsum, isfinite


def summarize(rows, bins=5):
    if type(bins) is not int or not 1 <= bins <= 20:
        raise ValueError("bins must be an integer from 1 to 20")
    if type(rows) is not list or not rows:
        raise ValueError("rows must be a nonempty list")

    required = {"truth", "top", "confidence", "accepted"}
    confidences = [[] for _ in range(bins)]
    bin_correct = [0] * bins
    squared_errors = []
    known = accepted = accepted_correct = accepted_unknown = 0

    for row in rows:
        if type(row) is not dict or row.keys() != required:
            raise ValueError("each row must have exactly the required keys")

        truth = row["truth"]
        top = row["top"]
        confidence = row["confidence"]
        if truth is not None and (type(truth) is not int or truth not in (0, 1)):
            raise ValueError("truth must be 0, 1, or None")
        if type(top) is not int or top not in (0, 1):
            raise ValueError("top must be 0 or 1")
        if (type(confidence) not in (int, float)
                or not 0 <= confidence <= 1 or not isfinite(confidence)):
            raise ValueError("confidence must be a finite number in [0, 1]")
        if type(row["accepted"]) is not bool:
            raise ValueError("accepted must be a bool")

        correct = truth == top
        known += truth is not None
        if row["accepted"]:
            accepted += 1
            accepted_correct += correct
            accepted_unknown += truth is None

        index = min(bins - 1, int(confidence * bins))
        confidences[index].append(confidence)
        bin_correct[index] += correct
        squared_errors.append((confidence - correct) ** 2)

    n = len(rows)
    unknown = n - known
    curve = []
    calibration_errors = []
    for values, correct_count in zip(confidences, bin_correct):
        count = len(values)
        mean_confidence = fsum(values) / count if count else None
        accuracy = correct_count / count if count else None
        curve.append({"n": count, "confidence": mean_confidence, "accuracy": accuracy})
        if count:
            calibration_errors.append(count * abs(mean_confidence - accuracy))

    return {
        "n": n,
        "known": known,
        "unknown": unknown,
        "accuracy": accepted_correct / known if known else None,
        "coverage": accepted / n,
        "accepted_accuracy": accepted_correct / accepted if accepted else None,
        "unknown_false_acceptance": accepted_unknown / unknown if unknown else None,
        "brier": fsum(squared_errors) / n,
        "ece": fsum(calibration_errors) / n,
        "curve": curve,
    }
