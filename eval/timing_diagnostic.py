from fractions import Fraction
from statistics import median


def _metrics(sample):
    fields = ("start_ns", "first_ns", "end_ns", "tokens", "warmup")
    if not isinstance(sample, dict) or set(sample) != set(fields):
        raise ValueError("sample must contain all timing fields")
    if sample["warmup"] is not False:
        raise ValueError("expected a non-warmup sample")

    start, first, end, tokens = (sample[key] for key in fields[:4])
    for value in (start, end, tokens):
        if type(value) is not int or not 0 <= value < 2**63:
            raise ValueError("start_ns, end_ns and tokens must be nonnegative integers")
    if tokens > 4096 or (first is None) != (tokens == 0):
        raise ValueError("inconsistent token count")
    if end < start:
        raise ValueError("end_ns precedes start_ns")

    ttft = throughput = None
    if first is None:
        if tokens != 0:
            raise ValueError("first_ns is required when tokens is positive")
    else:
        if type(first) is not int or not start <= first <= end:
            raise ValueError("first_ns must be an integer between start_ns and end_ns")
        ttft = Fraction(first - start, 1_000_000)
        if tokens >= 2 and end > first:
            throughput = Fraction((tokens - 1) * 1_000_000_000, end - first)

    return ttft, Fraction(end - start, 1_000_000), throughput


def _median_value(values):
    if not values:
        return None
    return float(median(values))


def diagnose(rounds):
    if not isinstance(rounds, list) or len(rounds) != 3:
        raise ValueError("expected three rounds")

    data = []
    for models in rounds:
        if not isinstance(models, list) or len(models) != 2:
            raise ValueError("expected two models per round")
        parsed = []
        for samples in models:
            if not isinstance(samples, list) or len(samples) != 8:
                raise ValueError("expected eight samples per model")
            parsed.append([_metrics(sample) for sample in samples])
        data.append(parsed)

    result = {}
    for metric, name in enumerate(("ttft_ms", "latency_ms", "tokens_per_second")):
        correct = abstained = stable = 0
        shifts = []
        gaps = []
        for prompt in range(8):
            pairs = [
                (a[prompt][metric], b[prompt][metric]) for a, b in data
            ]
            anchors = pairs[0]
            if None not in anchors:
                gaps.append(abs(anchors[0] - anchors[1]))
                if all(a is not None and b is not None for a, b in pairs):
                    if all(a < b for a, b in pairs) or all(a > b for a, b in pairs):
                        stable += 1

            for targets in pairs[1:]:
                for model, value in enumerate(targets):
                    if value is not None and anchors[model] is not None:
                        shifts.append(abs(value - anchors[model]))
                    if value is None or None in anchors:
                        abstained += 1
                        continue
                    own = abs(value - anchors[model])
                    other = abs(value - anchors[1 - model])
                    if own == other:
                        abstained += 1
                    elif own < other:
                        correct += 1

        result[name] = {
            "correct": correct,
            "abstained": abstained,
            "stable": stable,
            "shift": _median_value(shifts),
            "gap": _median_value(gaps),
        }
    return result
