"""Diagnostic timing accounting only, zero weight in model identification."""

_FIELDS = {"start_ns", "first_ns", "end_ns", "tokens", "warmup"}
_MAX_INT = (1 << 63) - 1


def _uint(value, limit):
    return type(value) is int and 0 <= value <= limit


def _summary(values):
    n = len(values)
    if n == 0:
        return {"n": 0, "p50": None, "p95": None}

    values.sort()

    def percentile(percent):
        index, remainder = divmod((n - 1) * percent, 100)
        lower = values[index]
        if remainder == 0:
            return lower
        return lower + (values[index + 1] - lower) * (remainder / 100)

    return {"n": n, "p50": percentile(50), "p95": percentile(95)}


def summarize_timing(samples):
    if not isinstance(samples, list) or not 1 <= len(samples) <= 256:
        raise ValueError("invalid samples")

    latency_ms = []
    ttft_ms = []
    tokens_per_second = []
    warmups = empty = 0
    previous_end = 0

    for sample in samples:
        if not isinstance(sample, dict) or sample.keys() != _FIELDS:
            raise ValueError("invalid samples")

        start = sample["start_ns"]
        first = sample["first_ns"]
        end = sample["end_ns"]
        tokens = sample["tokens"]
        warmup = sample["warmup"]

        if not (
            _uint(start, _MAX_INT)
            and _uint(end, _MAX_INT)
            and _uint(tokens, 4096)
            and type(warmup) is bool
            and previous_end <= start <= end
        ):
            raise ValueError("invalid samples")
        if (first is None) != (tokens == 0):
            raise ValueError("invalid samples")
        if first is not None and not (_uint(first, _MAX_INT) and start <= first <= end):
            raise ValueError("invalid samples")

        previous_end = end
        if warmup:
            warmups += 1
            continue

        latency_ms.append((end - start) / 1_000_000)
        if first is None:
            empty += 1
            continue

        ttft_ms.append((first - start) / 1_000_000)
        if tokens >= 2 and end > first:
            tokens_per_second.append((tokens - 1) * 1_000_000_000 / (end - first))

    return {
        "latency_ms": _summary(latency_ms),
        "ttft_ms": _summary(ttft_ms),
        "tokens_per_second": _summary(tokens_per_second),
        "warmups": warmups,
        "empty": empty,
    }
